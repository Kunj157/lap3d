"""Calculate the path of the drone from the gate corners in the pictures and the IMU.

The filter knows the map of the gates, the camera and the noise of the sensors. It knows nothing from the
motion capture: the start comes from the gates in the first pictures, while the drone stands still.

The state is position, velocity, rotation (body to hall), gyro bias and accelerometer bias. The IMU moves it
from picture to picture, and each corner corrects it. After the flight, a second pass goes back from the end
to the start, so that each moment also uses the pictures that come later.
"""

from dataclasses import dataclass, field
from itertools import pairwise

import numpy as np
from scipy.spatial.transform import Rotation

from lap3d.vision.camera import Camera
from lap3d.vision.corners import FROM_BEHIND, Corners

GRAVITY = np.array([0.0, 0.0, -9.81])  # m/s²
SURE_PIXEL = 5.0  # px. A corner that is farther off than this pulls less
FLOOR_REACH = 1.0  # m. The drone stands on the floor at the start, at a height of about zero


class PoseError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    """Noise of the sensors. Found on flight 18p."""

    gyro_noise: float = 0.02  # rad/s per sqrt(Hz)
    load_noise: float = 0.3  # m/s² per sqrt(Hz)
    gyro_drift: float = 0.002  # rad/s² per sqrt(Hz)
    load_drift: float = 0.05  # m/s³ per sqrt(Hz)
    pixel: float = 6.0  # px, one corner
    reach: float = 3.0  # a corner farther than this many standard deviations is not this corner
    far: float = 60.0  # px, no gate is matched at a larger distance


@dataclass(frozen=True)
class Motion:
    """The IMU of one flight, on the clock of the motion capture."""

    time: np.ndarray  # [n] s
    gyro: np.ndarray  # [n, 3] rad/s, body axes
    load: np.ndarray  # [n, 3] m/s², body axes, with gravity


@dataclass(frozen=True)
class Path3:
    """The calculated path, one row for each picture."""

    time: np.ndarray  # [p] s
    position: np.ndarray  # [p, 3] m, hall axes
    velocity: np.ndarray  # [p, 3] m/s, hall axes
    rotation: np.ndarray  # [p, 3, 3] body to hall
    spread: np.ndarray  # [p] m, one standard deviation of the position that the filter expects
    used: np.ndarray  # [p] number of corners that were used
    live: "Path3 | None" = field(
        default=None, repr=False
    )  # the same, only with the pictures up to each moment


def solve_plane(rays: np.ndarray, points: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """Return camera position and camera axes in the hall from four corners of one gate. None: no solution.

    The corners lie in a plane, so the rays and the points in the plane are linked by a 3x3 matrix.
    """
    centre = points.mean(axis=0)
    x = points[1] - points[0]
    x = x / np.linalg.norm(x)
    z = np.cross(x, points[3] - points[0])
    z = z / np.linalg.norm(z)
    y = np.cross(z, x)
    flat = np.column_stack([(points - centre) @ x, (points - centre) @ y, np.ones(4)])
    rows = []
    for ray, p in zip(rays, flat, strict=True):
        # ray x (H p) = 0
        a, b, c = ray
        cross = np.array([[0, -c, b], [c, 0, -a], [-b, a, 0]])
        rows.append(np.kron(cross, p))
    h = np.linalg.svd(np.vstack(rows))[2][-1].reshape(3, 3)
    size = (np.linalg.norm(h[:, 0]) + np.linalg.norm(h[:, 1])) / 2
    if size < 1e-9:
        return None
    h = h / size
    if (rays * (flat @ h.T)).sum() < 0:  # the gate must be in front of the camera
        h = -h
    u, _, v = np.linalg.svd(np.column_stack([h[:, 0], h[:, 1], np.cross(h[:, 0], h[:, 1])]))
    turn = u @ np.diag([1, 1, np.linalg.det(u @ v)]) @ v  # plane axes to camera axes
    plane = np.column_stack([x, y, z])  # plane axes to hall axes
    camera_axes = plane @ turn.T
    return centre - camera_axes @ h[:, 2], camera_axes


def fit_pose(
    camera: Camera, points: np.ndarray, pixels: np.ndarray, position: np.ndarray, rotation: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Return the drone pose where the hall points [n, 3] come closest to their pixels [n, 2], near a first guess."""
    push = 1e-3

    def cost_of(p: np.ndarray, r: np.ndarray) -> tuple[float, np.ndarray]:
        error = np.nan_to_num(pixels - camera.see(points, p, r), nan=1e3)
        size = np.linalg.norm(error, axis=1)
        return float(np.minimum(size**2, 2 * SURE_PIXEL * size - SURE_PIXEL**2).sum()), error

    cost, error = cost_of(position, rotation)
    for _ in range(30):
        a = np.nan_to_num(_slopes(camera, points, position, rotation)[:, :, [0, 1, 2, 6, 7, 8]])
        weight = SURE_PIXEL / np.maximum(
            np.linalg.norm(error, axis=1), SURE_PIXEL
        )  # a wrong corner pulls less
        normal = np.einsum("nki,n,nkj->ij", a, weight, a)
        pull = np.einsum("nki,n,nk->i", a, weight, error)
        step = np.linalg.solve(normal + push * np.diag(np.diag(normal) + 1e-6), pull)
        trial = position + step[:3], rotation @ Rotation.from_rotvec(step[3:]).as_matrix()
        new_cost, new_error = cost_of(*trial)
        if new_cost < cost:
            small = cost - new_cost < 1e-6 * cost
            (position, rotation), cost, error, push = trial, new_cost, new_error, push / 5
            if small:
                break
        else:
            push *= 10
            if push > 1e6:
                break
    return position, rotation


def see_gates(camera: Camera, gates: np.ndarray, position: np.ndarray, rotation: np.ndarray) -> np.ndarray:
    """Return the pixels of all gates for one drone pose, [7, 4, 2], in the order that the camera sees."""
    eye = position + rotation @ camera.position
    order = corner_order(gates, eye)
    points = np.take_along_axis(gates, order[..., None], axis=1)
    return camera.see(points.reshape(-1, 3), position, rotation).reshape(-1, 4, 2)


def corner_order(gates: np.ndarray, eye: np.ndarray) -> np.ndarray:
    """Return for each gate the map corners in the order top left, top right, bottom right, bottom left."""
    normal = np.cross(gates[:, 1] - gates[:, 0], gates[:, 3] - gates[:, 0])
    behind = ((eye - gates.mean(axis=1)) * normal).sum(axis=1) > 0
    return np.where(behind[:, None], FROM_BEHIND, np.arange(4))


def match(expected: np.ndarray, pixels: np.ndarray, seen: np.ndarray, far: float) -> list[tuple[int, int]]:
    """Return the pairs (gate in the picture, gate of the map), the closest first. Each one is used once."""
    if len(pixels) == 0:
        return []
    distance = np.linalg.norm(pixels[:, None] - expected[None], axis=3)  # [m, 7, 4]
    distance = np.where(seen[:, None], distance, 0.0)
    count = np.maximum(seen.sum(axis=1), 1)[:, None]
    mean = np.where(seen.any(axis=1)[:, None], distance.sum(axis=2) / count, np.inf)
    mean = np.where(np.isfinite(mean), mean, np.inf)
    pairs = []
    while np.isfinite(mean).any():
        m, g = np.unravel_index(np.argmin(mean), mean.shape)
        if mean[m, g] > far:
            break
        pairs.append((int(m), int(g)))
        mean[m, :] = np.inf
        mean[:, g] = np.inf
    return pairs


def find_start(
    camera: Camera, gates: np.ndarray, corners: Corners, motion: Motion, pictures: int = 20
) -> tuple[np.ndarray, np.ndarray]:
    """Return position and rotation at the start. The drone stands still, so the load shows where up is.

    Each gate in the first pictures could be each gate of the map. The pose that explains the most corners wins.
    """
    first = corners.picture_time[0] - camera.delay
    still = (motion.time >= motion.time[0]) & (motion.time < max(first, motion.time[0]) + 0.15)
    up = motion.load[still].mean(axis=0)
    up /= np.linalg.norm(up)
    found = []
    for k in range(min(pictures, len(corners.picture_time))):
        pixels, seen = corners.of(k)
        for m in np.flatnonzero(seen.all(axis=1)):
            rays = camera.rays(pixels[m])
            for gate in gates:
                for order in (np.arange(4), FROM_BEHIND):
                    solution = solve_plane(rays, gate[order])
                    if solution is None:
                        continue
                    eye, axes = solution
                    rotation = _put_upright(axes @ camera.rotation.T, up)
                    position = eye - rotation @ camera.position
                    if abs(position[2]) > FLOOR_REACH:
                        continue
                    found.append(
                        (_explains(camera, gates, position, rotation, pixels, seen), k, position, rotation)
                    )
    if not found:
        raise PoseError("no whole gate in the first pictures shows a start on the floor")
    found.sort(key=lambda x: -x[0])
    best = max(
        (
            _settle(camera, gates, corners.of(k), position, rotation)
            for _, k, position, rotation in found[:10]
        ),
        key=lambda x: x[0],
    )
    return best[1], best[2]


def _settle(camera, gates, picture, position, rotation) -> tuple[float, np.ndarray, np.ndarray]:
    """Move the start until all gates of the picture fit best. Only the position and the heading change."""
    pixels, seen = picture
    for _ in range(10):
        expected = see_gates(camera, gates, position, rotation)
        order = corner_order(gates, position + rotation @ camera.position)
        rows, errors = [], []
        for m, g in match(expected, pixels, seen, 150.0):
            slopes = _slopes(camera, gates[g][order[g]][seen[m]], position, rotation)
            heading = slopes[:, :, 6:9] @ rotation.T[:, 2]
            rows.append(np.concatenate([slopes[:, :, :3], heading[:, :, None]], axis=2).reshape(-1, 4))
            errors.append((pixels[m] - expected[g])[seen[m]].ravel())
        if not rows:
            break
        a, e = np.vstack(rows), np.concatenate(errors)
        weight = 1 / np.maximum(np.abs(e), 5.0)  # a wrong corner pulls less
        step = np.linalg.solve((a.T * weight) @ a + np.eye(4) * 1e-3, (a.T * weight) @ e)
        position = position + step[:3]
        rotation = Rotation.from_rotvec([0, 0, step[3]]).as_matrix() @ rotation
    return _explains(camera, gates, position, rotation, pixels, seen), position, rotation


def _put_upright(rotation: np.ndarray, up: np.ndarray) -> np.ndarray:
    """Turn the rotation by the smallest angle so that `up`, in body axes, points up in the hall."""
    now = rotation @ up
    axis = np.cross(now, [0.0, 0.0, 1.0])
    size = np.linalg.norm(axis)
    if size < 1e-9:
        return rotation
    return Rotation.from_rotvec(axis / size * np.arctan2(size, now[2])).as_matrix() @ rotation


def _explains(camera, gates, position, rotation, pixels, seen, width: float = 25.0) -> float:
    """Return how many corners the pose explains. A corner that is `width` px away counts about a third."""
    expected = see_gates(camera, gates, position, rotation)
    total = 0.0
    for m, g in match(expected, pixels, seen, 150.0):
        d = np.linalg.norm(pixels[m] - expected[g], axis=1)[seen[m]]
        total += np.exp(-((d / width) ** 2)).sum()
    return total


def track(
    camera: Camera,
    gates: np.ndarray,
    corners: Corners,
    motion: Motion,
    settings: Settings | None = None,
    start: tuple[np.ndarray, np.ndarray] | None = None,
) -> Path3:
    """Return the path of a flight. `gates` are the map corners, [7, 4, 3]."""
    s = settings or Settings()
    p, r = start or find_start(camera, gates, corners, motion)
    v, gyro_bias, load_bias = np.zeros(3), np.zeros(3), np.zeros(3)
    cov = np.diag(np.repeat([0.3, 0.05, 0.05, 0.05, 0.5], 3) ** 2)
    moments = corners.picture_time - camera.delay
    n = len(moments)
    before, after, steps = [], [], []
    used = np.zeros(n, dtype=int)
    now = float(moments[0])
    for k, moment in enumerate(moments):
        move = np.eye(15)
        for dt, gyro, load in _imu_steps(motion, now, float(moment)):
            w, a = gyro - gyro_bias, load - load_bias
            force = r @ a + GRAVITY
            f = np.eye(15)
            f[0:3, 3:6] = np.eye(3) * dt
            f[3:6, 6:9] = -r @ _cross(a) * dt
            f[3:6, 12:15] = -r * dt
            f[6:9, 6:9] = Rotation.from_rotvec(-w * dt).as_matrix()
            f[6:9, 9:12] = -np.eye(3) * dt
            p = p + v * dt + 0.5 * force * dt * dt
            v = v + force * dt
            r = r @ Rotation.from_rotvec(w * dt).as_matrix()
            noise = np.repeat([0.0, s.load_noise, s.gyro_noise, s.gyro_drift, s.load_drift], 3) ** 2 * dt
            cov = f @ cov @ f.T + np.diag(noise)
            move = f @ move
        now = float(moment)
        before.append((p, v, r, gyro_bias, load_bias, cov))
        steps.append(move)
        h, error = _corner_errors(camera, gates, corners, k, p, r, cov, s)
        if len(error):
            used[k] = len(error) // 2
            gain = np.linalg.solve(h @ cov @ h.T + np.eye(len(error)) * s.pixel**2, h @ cov).T
            d = gain @ error
            p, v, r, gyro_bias, load_bias = _shift((p, v, r, gyro_bias, load_bias), d)
            keep = np.eye(15) - gain @ h
            cov = keep @ cov @ keep.T + gain @ gain.T * s.pixel**2
            cov = (cov + cov.T) / 2
        after.append((p, v, r, gyro_bias, load_bias, cov))
    live = _path(moments, after, used, None)
    return _path(moments, _smooth(before, after, steps), used, live)


def _imu_steps(motion: Motion, start: float, end: float):
    """Yield (dt, gyro, load) from start to end. Each IMU row counts from halfway before to halfway after it."""
    if end <= start:
        return
    a = np.searchsorted(motion.time, start, side="right")
    b = np.searchsorted(motion.time, end, side="left")
    edges = np.concatenate([[start], motion.time[a:b], [end]])
    for t0, t1 in pairwise(edges):
        if t1 > t0:
            middle = (t0 + t1) / 2
            i = int(np.clip(np.searchsorted(motion.time, middle), 1, len(motion.time) - 1))
            w = np.clip((middle - motion.time[i - 1]) / (motion.time[i] - motion.time[i - 1]), 0, 1)
            yield (
                t1 - t0,
                motion.gyro[i - 1] * (1 - w) + motion.gyro[i] * w,
                motion.load[i - 1] * (1 - w) + motion.load[i] * w,
            )


def _corner_errors(camera, gates, corners, k, p, r, cov, s: Settings) -> tuple[np.ndarray, np.ndarray]:
    """Return the matrix from state to pixels and the pixel errors of all corners that fit."""
    pixels, seen = corners.of(k)
    rows, errors = [], []
    if len(pixels) == 0:
        return np.zeros((0, 15)), np.zeros(0)
    expected = see_gates(camera, gates, p, r)
    order = corner_order(gates, p + r @ camera.position)
    for m, g in match(expected, pixels, seen, s.far):
        points = gates[g][order[g]][seen[m]]
        h = _slopes(camera, points, p, r)  # [c, 2, 15]
        error = pixels[m][seen[m]] - expected[g][seen[m]]
        for hc, ec in zip(h, error, strict=True):
            expect = hc @ cov @ hc.T + np.eye(2) * s.pixel**2
            if np.isfinite(ec).all() and ec @ np.linalg.solve(expect, ec) < s.reach**2:
                rows.append(hc)
                errors.append(ec)
    if not rows:
        return np.zeros((0, 15)), np.zeros(0)
    return np.vstack(rows), np.concatenate(errors)


def _slopes(
    camera: Camera, points: np.ndarray, p: np.ndarray, r: np.ndarray, step: float = 1e-5
) -> np.ndarray:
    """Return how the pixels of hall points change with the state, [c, 2, 15]."""
    body = (points - p) @ r
    eye = (body - camera.position) @ camera.rotation
    to_pixel = np.stack(
        [(camera.project(eye + d) - camera.project(eye - d)) / (2 * step) for d in np.eye(3) * step], axis=2
    )  # [c, 2, 3]
    to_eye = camera.rotation.T
    h = np.zeros((len(points), 2, 15))
    h[:, :, 0:3] = to_pixel @ (-to_eye @ r.T)
    for c, b in enumerate(body):
        h[c, :, 6:9] = to_pixel[c] @ to_eye @ _cross(b)
    return h


def _smooth(before: list, after: list, steps: list) -> list:
    """Go back from the end to the start, so that each moment also uses the later pictures."""
    result = [after[-1]]
    for k in range(len(after) - 2, -1, -1):
        cov = after[k][5]
        ahead = before[k + 1]
        gain = np.linalg.solve(ahead[5] + np.eye(15) * 1e-12, steps[k + 1] @ cov).T
        d = gain @ _difference(result[-1], ahead)
        smooth_cov = cov + gain @ (result[-1][5] - ahead[5]) @ gain.T
        result.append((*_shift(after[k][:5], d), (smooth_cov + smooth_cov.T) / 2))
    return result[::-1]


def _shift(state: tuple, d: np.ndarray) -> tuple:
    p, v, r, gyro_bias, load_bias = state
    turn = Rotation.from_rotvec(d[6:9]).as_matrix()
    return p + d[0:3], v + d[3:6], r @ turn, gyro_bias + d[9:12], load_bias + d[12:15]


def _difference(a: tuple, b: tuple) -> np.ndarray:
    turn = Rotation.from_matrix(b[2].T @ a[2]).as_rotvec()
    return np.concatenate([a[0] - b[0], a[1] - b[1], turn, a[3] - b[3], a[4] - b[4]])


def _path(moments: np.ndarray, states: list, used: np.ndarray, live: Path3 | None) -> Path3:
    return Path3(
        time=moments,
        position=np.array([x[0] for x in states]),
        velocity=np.array([x[1] for x in states]),
        rotation=np.array([x[2] for x in states]),
        spread=np.array([np.sqrt(max(np.trace(x[5][:3, :3]), 0.0)) for x in states]),
        used=used,
        live=live,
    )


def _cross(v: np.ndarray) -> np.ndarray:
    return np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
