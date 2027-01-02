"""Fit the camera to the corner labels and the motion capture of the training flights.

uv run python -m lap3d.vision.calibrate     print the camera for camera.py, and its error on flight 18p
"""

import sys
from dataclasses import replace

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from lap3d.flight import Flight, read_flight
from lap3d.source import fetch
from lap3d.track import find_gates
from lap3d.vision.camera import RACE_CAMERA, Camera, from_vector, to_vector
from lap3d.vision.corners import Corners, read_labels
from lap3d.vision.pictures import LABELS, fetch_archive
from lap3d.vision.pose import corner_order, match, see_gates

TRAIN, CHECK = ("13p", "14p", "15p", "17p"), "18p"
# A first guess: a usual focal length, the camera at the middle of the drone, turned up by 50 degrees.
UP = np.radians(50.0)
GUESS = Camera(
    focal=np.array([270.0, 360.0]),
    centre=np.array([320.0, 240.0]),
    bend=np.zeros(4),
    position=np.array([0.1, 0.0, 0.05]),
    rotation=np.array([[0, np.sin(UP), np.cos(UP)], [-1, 0, 0], [0, -np.cos(UP), np.sin(UP)]]),
    delay=0.03,
)
ROUNDS = (60.0, 40.0, 20.0, 10.0, 10.0)  # px. A corner that is farther away is left out, less in each round
MOST = 1500  # gates of each flight in one round


def poses_at(flight: Flight, time: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return position and rotation of the motion capture at these times."""
    position = np.column_stack([np.interp(time, flight.time, flight.position[:, k]) for k in range(3)])
    i = np.clip(np.searchsorted(flight.time, time), 1, len(flight.time) - 1)
    w = np.clip((time - flight.time[i - 1]) / (flight.time[i] - flight.time[i - 1]), 0, 1)
    a, b = Rotation.from_matrix(flight.rotation[i - 1]), Rotation.from_matrix(flight.rotation[i])
    return position, (a * Rotation.from_rotvec(w[:, None] * (a.inv() * b).as_rotvec())).as_matrix()


def read_flight_labels(name: str) -> tuple[Flight, np.ndarray, Corners]:
    flight = read_flight(fetch(name))
    gates = np.array([gate.corners for gate in find_gates(flight)])
    labels = read_labels(fetch_archive(name, LABELS))
    return flight, gates, replace(labels, picture_time=labels.picture_time - flight.clock)


def pairs(
    camera: Camera, flight: Flight, gates: np.ndarray, corners: Corners, far: float, step: int
) -> tuple:
    """Return time, map corner and pixel of the labels that lie closer than `far` to the expected corner."""
    times, points, pixels = [], [], []
    position, rotation = poses_at(flight, corners.picture_time - camera.delay)
    for k in range(0, len(position), step):
        found, seen = corners.of(k)
        expected = see_gates(camera, gates, position[k], rotation[k])
        order = corner_order(gates, position[k] + rotation[k] @ camera.position)
        for m, g in match(expected, found, seen, far):
            use = seen[m]
            times += [corners.picture_time[k]] * int(use.sum())
            points.append(gates[g][order[g]][use])
            pixels.append(found[m][use])
    return np.array(times), np.concatenate(points), np.concatenate(pixels)


def errors(
    camera: Camera, flight: Flight, times: np.ndarray, points: np.ndarray, pixels: np.ndarray
) -> np.ndarray:
    position, rotation = poses_at(flight, times - camera.delay)
    body = np.einsum("nji,nj->ni", rotation, points - position)
    return camera.project((body - camera.position) @ camera.rotation) - pixels


def calibrate(flights: list[tuple[Flight, np.ndarray, Corners]], camera: Camera = GUESS) -> Camera:
    scale = np.r_[np.full(4, 10.0), np.full(4, 0.1), np.full(6, 0.01), 0.005]
    for far in ROUNDS:
        sets = [
            (f, *pairs(camera, f, g, c, far, step=max(1, 3 * len(c.picture_time) // MOST)))
            for f, g, c in flights
        ]

        def all_errors(vector, sets=sets):
            trial = from_vector(vector)
            return np.nan_to_num(np.concatenate([errors(trial, *s).ravel() for s in sets]), nan=100.0)

        fit = least_squares(all_errors, to_vector(camera), loss="soft_l1", f_scale=2.0, x_scale=scale)
        camera = from_vector(fit.x)
        print(
            f"  {far:.0f} px: median error {np.median(np.hypot(*all_errors(fit.x).reshape(-1, 2).T)):.2f} px",
            flush=True,
        )
    return camera


def main() -> int:
    camera = calibrate([read_flight_labels(name) for name in TRAIN])
    print(np.array2string(to_vector(camera), precision=6, separator=", ", suppress_small=True))
    flight, gates, corners = read_flight_labels(CHECK)
    for name, c in (("new", camera), ("camera.py", RACE_CAMERA)):
        off = np.linalg.norm(errors(c, flight, *pairs(c, flight, gates, corners, 60.0, 1)), axis=1)
        print(
            f"{CHECK}, {name}: {np.median(off):.1f} px median, {np.percentile(off, 90):.1f} px for 90 % of the corners"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
