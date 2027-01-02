"""Calculate a flight from the camera and the IMU only, cut it into laps, and compare it with the motion capture.

    uv run python -m lap3d.vision.fly 18p            with the corners of the model
    uv run python -m lap3d.vision.fly 18p --labels   with the corner labels of the dataset

The motion capture gives the map of the gates and the truth for the comparison. The calculated path does not use it.
"""

import argparse
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from lap3d.flight import Flight, read_flight
from lap3d.laps import Lap, find_laps
from lap3d.pilot import LOAD_DELAY, STICK_DELAY
from lap3d.source import DATA, fetch, fetch_corners
from lap3d.track import Gate, find_gates
from lap3d.vision.calibrate import poses_at
from lap3d.vision.camera import RACE_CAMERA
from lap3d.vision.corners import Corners, read, read_labels
from lap3d.vision.pictures import LABELS, fetch_archive
from lap3d.vision.pose import Motion, Path3, corner_order, fit_pose, match, see_gates, solve_plane, track


@dataclass(frozen=True)
class Seen:
    """One flight as the camera saw it."""

    flight: Flight  # position, velocity and rotation come from the camera and the IMU
    laps: list[Lap]
    path: Path3


def read_motion(imu: Path, clock: float) -> Motion:
    """Read the raw IMU table. The gyro and the accelerometer are late by different times."""
    row = np.loadtxt(imu, delimiter=",", skiprows=1)
    time = row[:, 0] * 1e-6 - clock
    at = time - STICK_DELAY
    load = np.column_stack([np.interp(at, time - LOAD_DELAY, row[:, k]) for k in (1, 2, 3)])
    return Motion(at, row[:, 4:7], load)


def read_corners(flight: Flight, labels: bool, folder: Path = DATA) -> Corners:
    """Return the corners of a flight on its own clock."""
    corners = (
        read_labels(fetch_archive(flight.name, LABELS, folder))
        if labels
        else read(fetch_corners(flight.name, folder))
    )
    return replace(corners, picture_time=corners.picture_time - flight.clock)


def fly(flight: Flight, gates: list[Gate], corners: Corners, motion: Motion) -> Seen:
    """Return the flight that the camera saw. From `flight`, only the name and the fields of the recorder are kept."""
    path = track(RACE_CAMERA, np.array([gate.corners for gate in gates]), corners, motion)
    seen = replace(
        flight,
        time=path.time,
        position=path.position,
        velocity=path.velocity,
        rotation=path.rotation,
        repaired=np.zeros(len(path.time), bool),
    )
    return Seen(seen, find_laps(seen, gates), path)


def single_poses(flight: Flight, gates: list[Gate], corners: Corners, every: int = 5) -> np.ndarray:
    """Return the position error of single pictures without the IMU and without other pictures, in m.

    The largest whole gate gives a first pose, and all gates of the picture refine it. Which gate of the map
    is which comes from the true pose, so this is only the error of the corners and of the camera.
    """
    table = np.array([gate.corners for gate in gates])
    position, rotation = poses_at(flight, corners.picture_time - RACE_CAMERA.delay)
    errors = []
    for k in range(0, len(position), every):
        pixels, seen = corners.of(k)
        expected = see_gates(RACE_CAMERA, table, position[k], rotation[k])
        order = corner_order(table, position[k] + rotation[k] @ RACE_CAMERA.position)
        pairs = match(expected, pixels, seen, 60.0)
        whole = [(np.ptp(pixels[m], axis=0).prod(), m, g) for m, g in pairs if seen[m].all()]
        if not whole:
            continue
        _, m, g = max(whole)
        solution = solve_plane(RACE_CAMERA.rays(pixels[m]), table[g][order[g]])
        if solution is None:
            continue
        turn = solution[1] @ RACE_CAMERA.rotation.T
        points = np.concatenate([table[g][order[g]][seen[m]] for m, g in pairs])
        places = np.concatenate([pixels[m][seen[m]] for m, g in pairs])
        found, _ = fit_pose(RACE_CAMERA, points, places, solution[0] - turn @ RACE_CAMERA.position, turn)
        errors.append(np.linalg.norm(found - position[k]))
    return np.array(errors)


def path_errors(flight: Flight, path: Path3) -> tuple[np.ndarray, np.ndarray]:
    """Return the distance in m and the angle in degrees to the motion capture, for each picture."""
    inside = (path.time >= flight.time[0]) & (path.time <= flight.time[-1])
    position, rotation = poses_at(flight, path.time[inside])
    turn = Rotation.from_matrix(path.rotation[inside]).inv() * Rotation.from_matrix(rotation)
    return np.linalg.norm(path.position[inside] - position, axis=1), np.degrees(turn.magnitude())


def pair_laps(real: list[Lap], seen: list[Lap]) -> list[tuple[Lap, Lap | None]]:
    """Return for each real lap the seen lap that starts at the same moment, or None."""
    pairs = []
    for lap in real:
        near = min(seen, key=lambda other: abs(other.start - lap.start), default=None)
        pairs.append((lap, near if near and abs(near.start - lap.start) < 0.25 else None))
    return pairs


def camera_lines(real: list[Lap], seen: Seen) -> list[tuple[int, Lap, Lap]]:
    """Return (index, line, own lap) for each real lap that the camera saw.

    The line is the camera path between the gate times of the real lap, so both can be compared at the same moments.
    The own lap has the gate times that the camera path itself gives.
    """
    return [
        (k, replace(own, number=lap.number, gate_times=lap.gate_times), own)
        for k, (lap, own) in enumerate(pair_laps(real, seen.laps))
        if own is not None
    ]


def compare(flight: Flight, gates: list[Gate], corners: Corners, seen: Seen) -> str:
    def both(name: str, values: np.ndarray, unit: str, digits: int = 1) -> str:
        if not len(values):
            return f"  {name}: none"
        return (
            f"  {name}: {np.median(values):.{digits}f} {unit} (median), "
            f"{np.percentile(values, 90):.{digits}f} {unit} for 90 %, largest {values.max():.{digits}f}"
        )

    far, turn = path_errors(flight, seen.path)
    live, _ = path_errors(flight, seen.path.live)
    pairs = [(a, b) for a, b in pair_laps(find_laps(flight, gates), seen.laps)]
    found = [(a, b) for a, b in pairs if b is not None]
    lines = [
        f"{flight.name}: {len(seen.path.time)} pictures, {seen.path.used.mean():.1f} corners used in each",
        both(
            "position from one picture alone (told which gate is which)",
            100 * single_poses(flight, gates, corners),
            "cm",
        ),
        both("position in flight (filter with the pictures so far)", 100 * live, "cm"),
        both("position after the flight (all pictures)", 100 * far, "cm"),
        both("tilt", turn, "degrees"),
        f"  laps: {len(found)} of {len(pairs)} found, {len(seen.laps) - len(found)} wrong ones",
    ]
    if found:
        laps = np.abs([1000 * (a.time - b.time) for a, b in found])
        parts = np.abs(1000 * np.concatenate([a.part_times - b.part_times for a, b in found]))
        lines += [both("lap time", laps, "ms", 0), both("time from gate to gate", parts, "ms", 0)]
    return "\n".join(lines)


def see_flight(
    name: str, labels: bool = False, folder: Path = DATA
) -> tuple[Flight, list[Gate], Corners, Seen]:
    flight = read_flight(fetch(name))
    gates = find_gates(flight)
    corners = read_corners(flight, labels, folder)
    motion = read_motion(fetch(name, "imu"), flight.clock)
    return flight, gates, corners, fly(flight, gates, corners, motion)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("flights", nargs="+")
    parser.add_argument("--labels", action="store_true")
    parser.add_argument("--folder", type=Path, default=DATA, help="where corners-<flight>.npz is")
    args = parser.parse_args(argv)
    for name in args.flights:
        print(compare(*see_flight(name, args.labels, args.folder)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
