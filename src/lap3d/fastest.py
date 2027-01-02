"""Calculate the fastest lap that the effort of the pilot allows. docs/contract.md has the assumptions.

    uv run python -m lap3d.fastest           calculate the lap and print it
    uv run python -m lap3d.fastest --check   measure the limits in the data, and fly the real laps with the model
                                             (about 3 minutes)

The drone is a point with a thrust direction. The thrust, the drag, the turn rate and the turn acceleration
have limits from the recorded flights. The solver (CasADi with Ipopt) looks for the line through all gates
with the smallest lap time. It starts from a real lap, and it can only find the best line near this one.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline
from scipy.optimize import brentq
from scipy.signal import butter, savgol_filter, sosfiltfilt

from lap3d.flight import read_flight
from lap3d.laps import PARTS, Lap, find_laps
from lap3d.pilot import GRAVITY, LOAD_DELAY, Control, load_at, read_control
from lap3d.source import RACE_FLIGHTS, fetch
from lap3d.track import find_gates

DOWN = np.array([0.0, 0.0, -GRAVITY])  # m/s²
NODES = 22  # steps in each part
LOOSE = 5  # steps next to a gate pass where the drone may still be in the opening
LEAST_THRUST = 0.2  # g
BAR = 0.3  # m, width of the gate frame
SMOOTH = 0.1  # s, for the acceleration of a real lap
SLACK = 0.02  # m, the way may come this much closer to a frame between two steps of the search
TUBE = 0.15  # m, half a drone
WORKERS = 5


class FastestError(Exception):
    pass


@dataclass(frozen=True)
class Limits:
    """What the drone and the pilot do in the flights. `--check` measures these values."""

    thrust: float  # g, the largest thrust
    turn_rate: float = 13.1  # rad/s, roll and pitch. The flight controller stops there
    turn_acceleration: float = 200.0  # rad/s²
    drag: float = 0.6  # 1/s, drag acceleration for each m/s
    clearance: float = 0.3  # m from the middle of the drone to the gate frames


@dataclass(frozen=True)
class Way:
    """One lap as nodes. Each part has the same number of steps, and the steps of one part take the same time."""

    position: np.ndarray  # [n, 3] m, hall axes
    velocity: np.ndarray  # [n, 3] m/s
    up: np.ndarray  # [n, 3] unit vector of the thrust
    thrust: np.ndarray  # [n] m/s²
    part_times: np.ndarray  # [7] s

    @property
    def time(self) -> float:
        return float(self.part_times.sum())

    @property
    def times(self) -> np.ndarray:
        """The time of each node, [n] s."""
        steps = np.repeat(self.part_times / NODES, NODES)
        return np.r_[0.0, np.cumsum(steps)]


def smooth_motion(lap: Lap) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return times, position, velocity and acceleration of a lap every 5 ms, without the noise of the recorder."""
    flight, step = lap.flight, 0.005
    even = np.arange(lap.gate_times[0] - 0.3, lap.gate_times[-1] + 0.3, step)
    window = int(SMOOTH / step) | 1
    raw = CubicHermiteSpline(flight.time, flight.position, flight.velocity)(np.clip(even, 0, flight.time[-1]))
    return even, *(savgol_filter(raw, window, 4, deriv=k, delta=step, axis=0) for k in range(3))


def way_of(lap: Lap, drag: float = Limits.drag) -> Way:
    """Return a real lap as nodes, with the thrust that it needed."""
    even, position, velocity, acceleration = smooth_motion(lap)
    edges = [
        np.linspace(a, b, NODES + 1)[:-1]
        for a, b in zip(lap.gate_times[:-1], lap.gate_times[1:], strict=True)
    ]
    nodes = np.r_[np.concatenate(edges), lap.gate_times[-1]]

    def at(values: np.ndarray) -> np.ndarray:
        return np.column_stack([np.interp(nodes, even, values[:, k]) for k in range(3)])

    force = at(acceleration) - DOWN + drag * at(velocity)
    thrust = np.linalg.norm(force, axis=1)
    return Way(at(position), at(velocity), force / thrust[:, None], thrust, np.diff(lap.gate_times))


def solve(
    start: Way,
    gates: np.ndarray,
    limits: Limits,
    tube: float | None = None,
    box: np.ndarray | None = None,
    steps: int = 800,
) -> Way:
    """Return the fastest way near `start`. `gates` are the corners, [7, 4, 3], `box` the allowed room, [2, 3].

    Without `tube`, the lap is a round trip through all gates. With `tube`, the drone stays this close to the
    start way (m), and begins and ends like it. This asks: how fast does the model fly the line of the pilot?
    """
    import casadi as ca  # large, and only needed here

    o, n = ca.Opti(), PARTS * NODES
    p, v, u, w, a = (
        o.variable(3, n + 1) for _ in range(5)
    )  # position, velocity, up, turn rate, turn acceleration
    f, part = o.variable(n + 1), o.variable(PARTS)
    o.subject_to(f >= LEAST_THRUST * GRAVITY)
    o.subject_to(part >= 0.1)
    o.subject_to(ca.sumsqr(u[:, 0]) == 1)
    for k in range(n + 1):
        # The steps change the length of `up` a little, so the limit holds for the whole thrust vector.
        o.subject_to(ca.sumsqr(f[k] * u[:, k]) / (limits.thrust * GRAVITY) ** 2 <= 1)
        o.subject_to(ca.sumsqr(w[:, k] / limits.turn_rate) <= 1)
        o.subject_to(ca.sumsqr(a[:, k] / limits.turn_acceleration) <= 1)
    for k in range(n):
        h = part[k // NODES] / NODES
        a0, a1 = (f[j] * u[:, j] + ca.DM(DOWN) - limits.drag * v[:, j] for j in (k, k + 1))
        o.subject_to(v[:, k + 1] == v[:, k] + h / 2 * (a0 + a1))
        o.subject_to(p[:, k + 1] == p[:, k] + h / 2 * (v[:, k] + v[:, k + 1]) + h**2 / 12 * (a0 - a1))
        o.subject_to(
            u[:, k + 1] == u[:, k] + h / 2 * (ca.cross(w[:, k], u[:, k]) + ca.cross(w[:, k + 1], u[:, k + 1]))
        )
        o.subject_to(w[:, k + 1] == w[:, k] + h / 2 * (a[:, k] + a[:, k + 1]))
    if tube is None:
        for x in (p, v, u, w):
            o.subject_to(x[:, 0] == x[:, n])
        _pass_gates(ca, o, p, v, gates, limits.clearance)
        if box is not None:
            for i in range(3):
                o.subject_to(o.bounded(box[0, i], p[i, :], box[1, i]))
    else:
        for k in range(1, n):
            o.subject_to(ca.sumsqr(p[:, k] - start.position[k]) <= tube**2)
        for k in (0, n):
            o.subject_to(p[:, k] == start.position[k])
            o.subject_to(v[:, k] == start.velocity[k])
    # The small second part keeps the turn acceleration smooth where it does not change the time.
    o.minimize(ca.sum1(part) + 1e-8 * ca.sumsqr(a) / n)
    o.set_initial(p, start.position.T)
    o.set_initial(v, start.velocity.T)
    o.set_initial(u, start.up.T)
    o.set_initial(f, np.clip(start.thrust, LEAST_THRUST * GRAVITY, limits.thrust * GRAVITY))
    o.set_initial(part, start.part_times)
    o.solver("ipopt", {"print_time": 0}, {"print_level": 0, "sb": "yes", "max_iter": steps, "tol": 1e-5})
    try:
        s = o.solve()
    except RuntimeError as error:
        raise FastestError(f"no solution: {o.stats()['return_status']}") from error
    up = s.value(u).T
    size = np.linalg.norm(up, axis=1)
    return Way(s.value(p).T, s.value(v).T, up / size[:, None], s.value(f) * size, np.array(s.value(part)))


def gate_frame(corners: np.ndarray) -> tuple[np.ndarray, np.ndarray, float, float]:
    """Return the centre, the axes (normal, left, up as rows) and half the width and height of an opening."""
    across, high = corners[0] - corners[1], corners[0] - corners[3]
    # Opposite edges differ by up to 4 cm. The shorter one counts, so that the opening is not too large.
    width = min(np.linalg.norm(across), np.linalg.norm(corners[3] - corners[2]))
    height = min(np.linalg.norm(high), np.linalg.norm(corners[1] - corners[2]))
    left, up = across / np.linalg.norm(across), high / np.linalg.norm(high)
    return (
        corners.mean(axis=0),
        np.array([np.cross(left, up), left, up]),
        float(width / 2),
        float(height / 2),
    )


def _pass_gates(ca, o, p, v, gates: np.ndarray, clearance: float) -> None:
    """The drone goes through each opening in the right direction, and never through a frame.

    Near its own pass, the four bars of a frame keep the drone away. At all other times the whole gate is
    solid. Without this, the fastest line touches the plane of a gate and goes back through the same opening.
    """
    for i, corners in enumerate(gates):
        centre, axes, wide, high = gate_frame(corners)
        at = ca.DM(axes) @ (p - ca.repmat(ca.DM(centre), 1, p.shape[1]))
        o.subject_to(at[0, i * NODES] == 0)
        o.subject_to(ca.dot(v[:, i * NODES], ca.DM(axes[0])) >= 1)
        o.subject_to(o.bounded(-wide, at[1, i * NODES], wide))
        o.subject_to(o.bounded(-high, at[2, i * NODES], high))
        depth = clearance + BAR / 2
        for k in range(PARTS * NODES):
            x, y, z = at[0, k], at[1, k], at[2, k]
            away = min((k - i * NODES) % (PARTS * NODES), (i * NODES - k) % (PARTS * NODES))
            if away >= LOOSE:
                reach = BAR + clearance
                o.subject_to((x / depth) ** 4 + (y / (wide + reach)) ** 4 + (z / (high + reach)) ** 4 >= 1)
            else:
                w, h = wide + BAR / 2, high + BAR / 2
                for side in (-1, 1):
                    o.subject_to(x**2 + (y - side * w) ** 2 + ca.fmax(ca.fabs(z) - h, 0) ** 2 >= depth**2)
                    o.subject_to(x**2 + (z - side * h) ** 2 + ca.fmax(ca.fabs(y) - w, 0) ** 2 >= depth**2)


def closest_to_frames(way: Way, gates: np.ndarray) -> float:
    """Return the smallest distance from the way to the inner edge of a frame bar in m, between the nodes too."""
    fine = np.linspace(0, way.time, 4000)
    path = CubicHermiteSpline(way.times, way.position, way.velocity)(fine)
    least = np.inf
    for corners in gates:
        centre, axes, wide, high = gate_frame(corners)
        _, y, z = ((path - centre) @ axes.T).T
        x = (path - centre) @ axes[0]
        w, h = wide + BAR / 2, high + BAR / 2
        for side in (-1, 1):
            least = min(
                least, np.min(np.sqrt(x**2 + (y - side * w) ** 2 + np.maximum(np.abs(z) - h, 0) ** 2))
            )
            least = min(
                least, np.min(np.sqrt(x**2 + (z - side * h) ** 2 + np.maximum(np.abs(y) - w, 0) ** 2))
            )
    return float(least - BAR / 2)


def as_lap(way: Way, like: Lap, rate: float = 500.0) -> Lap:
    """Return the way as a lap, so that the rest of the package can work with it like with a real one.

    The nose points along the flight, as far as the tilt allows. The model itself has no nose.
    """
    times = np.r_[np.arange(0, way.time, 1 / rate), way.time]
    spline = CubicHermiteSpline(way.times, way.position, way.velocity)
    position, velocity = spline(times), spline(times, 1)
    up = np.column_stack([np.interp(times, way.times, way.up[:, k]) for k in range(3)])
    up /= np.linalg.norm(up, axis=1)[:, None]
    nose = velocity - (velocity * up).sum(axis=1)[:, None] * up
    nose /= np.maximum(np.linalg.norm(nose, axis=1), 1e-9)[:, None]
    flight = replace(
        like.flight,
        name="fastest",
        time=times,
        position=position,
        velocity=velocity,
        rotation=np.stack([nose, np.cross(up, nose), up], axis=2),
        repaired=np.zeros(len(times), bool),
        clock=0.0,
    )
    gate_times = np.r_[0.0, np.cumsum(way.part_times)]
    length = float(np.linalg.norm(np.diff(position, axis=0), axis=1).sum())
    return Lap(flight, 0, gate_times, length, float(np.linalg.norm(velocity, axis=1).max()))


def effort(lap: Lap, control: Control, drag: float = Limits.drag) -> float:
    """Return the thrust of a lap in g, as the root of the mean square.

    The accelerometer feels thrust and drag together: load = thrust - drag x velocity. The product of load and
    velocity is the gain of energy, which is about zero over a round trip. So the squares of load and drag add up.
    """
    flight, times = lap.flight, np.arange(lap.gate_times[0], lap.gate_times[-1], 0.002)
    speed = np.interp(times, flight.time, np.linalg.norm(flight.velocity, axis=1))
    return float(np.sqrt(np.mean(load_at(control, times) ** 2 + (drag * speed / GRAVITY) ** 2)))


def room(laps: list[Lap]) -> np.ndarray:
    """Return the box that the real laps use, [2, 3] m. The calculated lap stays inside."""
    rows = [
        lap.flight.position[(lap.flight.time >= lap.start) & (lap.flight.time <= lap.gate_times[-1])]
        for lap in laps
    ]
    return np.array([np.concatenate(rows).min(axis=0), np.concatenate(rows).max(axis=0)])


def fastest_lap(laps: list[Lap], loads: list[float], gates: dict[str, np.ndarray]) -> tuple[Lap, Limits, Way]:
    """Return the best real lap, the limits from its effort, and the fastest way with these limits."""
    best = int(np.argmin([lap.time for lap in laps]))
    lap, limits = laps[best], Limits(loads[best])
    way = solve(way_of(lap), gates[lap.flight.name], limits, box=room(laps))
    # The solid gates of the search are a little too small at the outer corners, so the real distance is checked here.
    closest = closest_to_frames(way, gates[lap.flight.name])
    if closest < limits.clearance - SLACK:
        raise FastestError(f"the way is {closest:.2f} m from a gate frame, allowed are {limits.clearance} m")
    return lap, limits, way


def measure_limits(laps: list[Lap], controls: dict[str, Control], flights: dict[str, Path]) -> str:
    """Return the limits that the data shows, to compare them with `Limits`."""
    rate, acceleration, load, speed = [], [], [], []
    for name in controls:
        row = np.loadtxt(flights[name], delimiter=",", skiprows=1)
        time = row[:, 0] * 1e-6
        even = np.arange(time[0], time[-1], 0.002)
        filtered = [
            sosfiltfilt(butter(2, 20, fs=500, output="sos"), np.interp(even, time, row[:, k]))
            for k in range(1, 7)
        ]
        ax, ay, _, gx, gy, _ = filtered
        turn = np.column_stack([np.gradient(g, 0.002) for g in (gx, gy)])
        for lap in (x for x in laps if x.flight.name == name):
            clock = even - lap.flight.clock
            use = (clock >= lap.start) & (clock <= lap.gate_times[-1])
            rate.append(np.hypot(gx, gy)[use])
            acceleration.append(np.linalg.norm(turn, axis=1)[use])
            at = np.clip(
                np.searchsorted(lap.flight.time, clock[use] - LOAD_DELAY), 0, len(lap.flight.time) - 1
            )
            body = np.einsum("nji,nj->ni", lap.flight.rotation[at], lap.flight.velocity[at])
            load.append(np.column_stack([ax[use], ay[use]]))
            speed.append(body[:, :2])
    f, v = np.concatenate(load), np.concatenate(speed)
    drag = -((f - f.mean(axis=0)) * (v - v.mean(axis=0))).sum(axis=0) / ((v - v.mean(axis=0)) ** 2).sum(
        axis=0
    )
    turns, pushes = np.concatenate(rate), np.concatenate(acceleration)
    return (
        f"Limits in the data: turn rate {np.percentile(turns, 99):.1f} rad/s (99 %), "
        f"turn acceleration {np.percentile(pushes, 95):.0f} to {np.percentile(pushes, 99):.0f} rad/s² (95 to 99 %), "
        f"drag {drag[0]:.2f} forward and {drag[1]:.2f} 1/s to the side"
    )


def _fly_real_line(job: tuple[Way, np.ndarray, float]) -> float:
    way, gates, load = job
    try:
        return solve(way, gates, Limits(load), tube=TUBE).time
    except FastestError:
        return float("nan")


def check_real_lines(laps: list[Lap], gates: dict[str, np.ndarray], loads: list[float]) -> str:
    """Fly the line of each real lap with the model. The thrust limit is the effort of the lap, nothing is fitted."""
    jobs = [(way_of(lap), gates[lap.flight.name], load) for lap, load in zip(laps, loads, strict=True)]
    with ProcessPoolExecutor(WORKERS) as pool:
        times = np.array(list(pool.map(_fly_real_line, jobs)))
    off = 100 * (times / np.array([lap.time for lap in laps]) - 1)
    known = np.abs(off[np.isfinite(off)])
    return (
        f"The model on the real line of {len(laps)} laps, with {TUBE} m of play: {len(known)} solved, "
        f"median {np.nanmedian(off):+.1f} %, 90 % below {np.percentile(known, 90):.1f} %, "
        f"largest {known.max():.1f} %, {(known <= 3).sum()} within 3 %"
    )


def point_time(lap: Lap, thrust: float, drag: float = Limits.drag) -> float:
    """Return the time of a point with this thrust limit (g) on exactly the line of a real lap.

    It begins and ends with the real speed, and it can push in each direction at once. The thrust has to carry it,
    to bend its way and to beat the drag. What is left over makes it faster or slower.
    """
    even, position, velocity, acceleration = smooth_motion(lap)
    times = np.linspace(lap.gate_times[0], lap.gate_times[-1], 1500)
    p, v, a = (
        np.column_stack([np.interp(times, even, x[:, k]) for k in range(3)])
        for x in (position, velocity, acceleration)
    )
    real = np.linalg.norm(v, axis=1)
    along = v / real[:, None]
    bend = (a - (a * along).sum(axis=1)[:, None] * along) / real[:, None] ** 2
    climb = -along @ DOWN  # the part of the gravity against the way
    carry = -DOWN - climb[:, None] * along  # and the part across it
    bb, bc, cc = (bend * bend).sum(axis=1), (bend * carry).sum(axis=1), (carry * carry).sum(axis=1)
    steps = np.linalg.norm(np.diff(p, axis=0), axis=1)
    limit = (thrust * GRAVITY) ** 2
    square = (-bc + np.sqrt(np.maximum(bc**2 - bb * (cc - limit), 0))) / np.maximum(bb, 1e-9)
    speed = np.sqrt(np.clip(square, 1, 40**2))  # here the whole thrust only bends and carries
    speed[0], speed[-1] = min(speed[0], real[0]), min(speed[-1], real[-1])
    for order, sign in ((range(len(steps)), 1), (range(len(steps) - 1, -1, -1), -1)):
        for k in order:
            now, then = (k, k + 1) if sign > 0 else (k + 1, k)
            x = speed[now]
            spare = np.sqrt(max(limit - (bb[now] * x**4 + 2 * bc[now] * x**2 + cc[now]), 0))
            gain = spare - sign * (climb[now] + drag * x)
            speed[then] = min(speed[then], np.sqrt(max(x**2 + 2 * gain * steps[k], 1)))
    return float((2 * steps / (speed[1:] + speed[:-1])).sum())


def check_point(laps: list[Lap], loads: list[float]) -> str:
    """Fly the same lines with a point. One factor between thrust limit and effort is fitted, the same for all laps."""
    real = np.array([lap.time for lap in laps])

    def off(factor: float) -> np.ndarray:
        times = [point_time(lap, factor * load) for lap, load in zip(laps, loads, strict=True)]
        return 100 * (np.array(times) / real - 1)

    factor = brentq(lambda x: np.median(off(x)), 0.9, 1.3, xtol=0.002)
    errors = np.abs(off(factor))
    return (
        f"A point on exactly the real lines of {len(laps)} laps, with a limit of {factor:.2f} x effort (fitted): "
        f"90 % below {np.percentile(errors, 90):.1f} %, "
        f"largest {errors.max():.1f} %, {(errors <= 3).sum()} within 3 %. "
        f"Without the factor: median {np.median(off(1.0)):+.1f} %"
    )


def main(arguments: list[str]) -> int:
    laps, controls, gates, tables = [], {}, {}, {}
    for name in (f for f in RACE_FLIGHTS if f.endswith("p")):
        flight = read_flight(fetch(name))
        found = find_gates(flight)
        laps += find_laps(flight, found)
        gates[name] = np.array([gate.corners for gate in found])
        tables[name] = fetch(name, "imu")
        controls[name] = read_control(flight, fetch(name, "channels"), tables[name])
    loads = [effort(lap, controls[lap.flight.name]) for lap in laps]
    if "--check" in arguments:
        print(measure_limits(laps, controls, tables), flush=True)
        later = [k for k, lap in enumerate(laps) if lap.number > 1]  # the first lap starts from the floor
        flown, efforts = [laps[k] for k in later], [loads[k] for k in later]
        print(check_point(flown, efforts), flush=True)
        print(check_real_lines(flown, gates, efforts), flush=True)
    lap, limits, way = fastest_lap(laps, loads, gates)
    near = closest_to_frames(way, gates[lap.flight.name])
    print(
        f"Fastest lap with the effort of the best lap ({limits.thrust:.2f} g): {way.time:.3f} s, real {lap.time:.3f} s"
    )
    print(
        "  parts " + "  ".join(f"{t:.3f}" for t in way.part_times) + f", {near:.2f} m from the closest frame"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
