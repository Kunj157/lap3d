"""Read one camera-rate table of a race flight into a Flight. docs/contract.md has the units and axes."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

import numpy as np
from scipy.spatial.transform import Rotation

GATES = 7
MARKERS = 4
# A rotation row is a spike when the rotation turns faster than this on both sides and turns back.
# The real turns stay below 800 deg/s, so 1500 deg/s is far from them. The camera faults reach 3000 deg/s.
SPIKE_RATE = np.deg2rad(1500.0)  # rad/s
SPIKE_BACK = 0.5  # the turn back is below this share of the smaller turn

# Column names of the table, by the group that the Flight field comes from. Other columns are skipped.
COLUMNS = {
    "time": ["elapsed_time"],
    "clock": ["timestamp"],
    "position": [f"drone_{a}" for a in "xyz"],
    "velocity": [f"drone_velocity_linear_{a}" for a in "xyz"],
    "rotation": [f"drone_rot[{i}]" for i in range(9)],
    "gyro": [f"gyro_{a}" for a in "xyz"],
    "acceleration": [f"accel_{a}" for a in "xyz"],
    "sticks": ["channels_roll", "channels_pitch", "channels_thrust", "channels_yaw"],
    "motors": [f"thrust[{i}]" for i in range(4)],
    "battery": ["vbat"],
    "markers": [
        f"gate{g}_marker{m}_{a}" for g in range(1, GATES + 1) for m in range(1, MARKERS + 1) for a in "xyz"
    ],
}


class FlightError(Exception):
    pass


@dataclass(frozen=True)
class Flight:
    """One flight. Arrays have one row for each camera picture."""

    name: str  # "16p"
    time: np.ndarray  # [n] s from the first row
    position: np.ndarray  # [n, 3] m, hall axes
    velocity: np.ndarray  # [n, 3] m/s, hall axes
    rotation: np.ndarray  # [n, 3, 3] body to hall
    gyro: np.ndarray  # [n, 3] rad/s, body axes
    acceleration: np.ndarray  # [n, 3] m/s², body axes, includes gravity
    sticks: np.ndarray  # [n, 4] roll, pitch, thrust, yaw, in the units of the table
    motors: np.ndarray  # [n, 4] motor thrust, in the units of the table
    battery: np.ndarray  # [n] V
    markers: np.ndarray  # [7, 4, 3] m, median position of each gate marker over the flight
    repaired: np.ndarray  # [n] bool, the rows whose rotation was a camera spike and is replaced
    clock: float = 0.0  # s, the time of the first row on the clock of the recorder, as in the raw tables


def read_flight(path: Path) -> Flight:
    """Read the columns of one table. Every column is a number, except the picture name, which is skipped."""
    path = Path(path)
    with path.open("rb") as f:
        header = f.readline().decode().rstrip("\r\n").split(",")
        rows = [line.rstrip(b"\r").split(b",") for line in f.read().split(b"\n") if line.strip()]
    names = [name for group in COLUMNS.values() for name in group]
    missing = [name for name in names if name not in header]
    if missing:
        raise FlightError(f"{path}: the column {missing[0]} is missing")
    if not rows or any(len(row) != len(header) for row in rows):
        raise FlightError(f"{path}: the table has no rows, or a row does not have one value for each column")
    index = [header.index(name) for name in names]
    is_marker = [name in COLUMNS["markers"] for name in names]
    cells = [
        [
            b"nan" if (marker and not cell.strip()) else cell
            for cell, marker in zip(row, is_marker, strict=True)
        ]
        for row in [[row[i] for i in index] for row in rows]
    ]
    try:
        values = np.array(cells, dtype=float)
    except ValueError:
        _raise_bad_cell(path, cells, names)
    _check_finite(path, values, names, is_marker)
    groups, start = {}, 0
    for group, group_names in COLUMNS.items():
        groups[group] = values[:, start : start + len(group_names)]
        start += len(group_names)
    time = groups["time"][:, 0] - groups["time"][0, 0]
    if not np.all(np.diff(time) > 0):
        raise FlightError(f"{path}: the times do not rise from row to row")
    rotation, repaired = repair_spikes(time, groups["rotation"].reshape(-1, 3, 3).transpose(0, 2, 1))
    return Flight(
        name=_name_of(path),
        time=time,
        position=groups["position"],
        velocity=groups["velocity"],
        rotation=rotation,
        repaired=repaired,
        gyro=groups["gyro"],
        acceleration=groups["acceleration"],
        sticks=groups["sticks"],
        motors=groups["motors"],
        battery=groups["battery"][:, 0],
        markers=_median_markers(path, groups["markers"]),
        clock=float(groups["clock"][0, 0]) * 1e-6,
    )


def repair_spikes(time: np.ndarray, rotation: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return the rotations with the spike rows replaced, and a mask of the replaced rows.

    A spike is one row that the camera sets wrong: the rotation turns away and back in the next row, far
    faster than the drone turns. The row gets the midpoint of its two neighbours on the sphere. The rows
    before and after are not changed. A real fast turn keeps on turning and is not a spike.
    """
    mask = np.zeros(len(time), dtype=bool)
    if len(time) < 3:
        return rotation, mask
    rot = Rotation.from_matrix(rotation)
    step = (rot[:-1].inv() * rot[1:]).magnitude()  # rad between rows
    rate = step / np.diff(time)  # rad/s
    back = (rot[:-2].inv() * rot[2:]).magnitude()  # rad from the row before to the row after
    spike = (
        (rate[:-1] > SPIKE_RATE)
        & (rate[1:] > SPIKE_RATE)
        & (back < SPIKE_BACK * np.minimum(step[:-1], step[1:]))
    )
    mask[1:-1] = spike
    if not spike.any():
        return rotation, mask
    middle = rot[:-2] * Rotation.from_rotvec(0.5 * (rot[:-2].inv() * rot[2:]).as_rotvec())
    repaired = rotation.copy()
    repaired[1:-1][spike] = middle[spike].as_matrix()
    return repaired, mask


def _check_finite(path: Path, values: np.ndarray, names: list[str], is_marker: list[bool]) -> None:
    """Raise an error for the first value of a used column that is not finite. Missing markers become NaN."""
    bad = ~np.isfinite(values) & ~np.array(is_marker)
    if bad.any():
        r, c = np.argwhere(bad)[0]
        raise FlightError(f"{path}: column {names[c]} in row {r + 1} is not a finite number: {values[r, c]}")
    values[:, is_marker] = np.where(np.isfinite(values[:, is_marker]), values[:, is_marker], np.nan)


def _median_markers(path: Path, values: np.ndarray) -> np.ndarray:
    """Return the median of each marker over the rows that have it. A marker without any row is an error."""
    cube = values.reshape(-1, GATES, MARKERS, 3)
    seen = np.isfinite(cube).all(axis=3).sum(axis=0)
    if (seen == 0).any():
        gate, marker = np.argwhere(seen == 0)[0]
        raise FlightError(f"{path}: gate {gate + 1} marker {marker + 1} has no value in any row")
    return np.nanmedian(cube, axis=0)


def _raise_bad_cell(path: Path, cells: list[list[bytes]], names: list[str]) -> NoReturn:
    """Raise an error that names the first cell that is not a number."""
    for r, row in enumerate(cells):
        for name, cell in zip(names, row, strict=True):
            try:
                float(cell)
            except ValueError:
                kind = "drone position" if name in COLUMNS["position"] else "column"
                raise FlightError(f"{path}: {kind} {name} in row {r + 1} is not a number: {cell!r}") from None
    raise AssertionError("not reached: the conversion failed without a bad cell")


def _name_of(path: Path) -> str:
    """Return the flight name of a file like flight-16p-trackRATM_cam_ts_sync.csv, or the file stem."""
    found = re.search(r"flight-(\d+[ap])-", path.name)
    return found.group(1) if found else path.stem
