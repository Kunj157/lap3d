"""Measure what the pilot does in a lap: sticks, load, line and speed. docs/contract.md has the definitions."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt

from lap3d.flight import Flight
from lap3d.laps import PARTS, Lap
from lap3d.track import Gate

# The recorder is behind the motion capture. Found as the shift with the best match between the gyro and
# the turn rate, and between the accelerometer and the derivative of the velocity, in flights 13p to 18p.
# For the camera line, 13p, 15p and 17p alone also prefer 0.018 s over the 0.022 s of a second method.
STICK_DELAY = 0.018  # s
LOAD_DELAY = 0.044  # s
GRAVITY = 9.81  # m/s²
LOAD_FILTER = 20.0  # Hz. The motors and the frame shake above it, the drone as a whole does not
STICK_MIDDLE, STICK_REACH = 1500.0, 512.0  # units of the table
STEP = 1 / 500  # s, for the averages in a part
TURN_ANGLE = 30.0  # degrees. A turn has started when the flight direction has changed by this much
TURN_PART_ANGLE = 90.0  # degrees. A part is a turn when the flight direction changes by more


class PilotError(Exception):
    pass


@dataclass(frozen=True)
class Control:
    """Sticks and load of one flight. The times are times in the flight, on the clock of the motion capture."""

    stick_time: np.ndarray  # [m] s
    sticks: np.ndarray  # [m, 4] roll, pitch, yaw from -1 to 1, throttle from 0 to 1
    load_time: np.ndarray  # [k] s
    load: np.ndarray  # [k] g


@dataclass(frozen=True)
class LapMeasures:
    max_load: float  # g
    throttle: float  # 0 to 1, average
    margin: float  # m, smallest distance to the edge of a gate
    margin_gate: int  # the gate of this distance
    stick_travel: float  # full travels per second, roll, pitch and yaw together


@dataclass(frozen=True)
class PartMeasures:
    """One part of a lap. Moments are times from the start of the lap."""

    time: float  # s
    way: float  # m
    entry_speed: float  # m/s at the first gate
    lowest_speed: float  # m/s
    lowest_moment: float  # s
    largest_angle: float  # degrees between the flight direction and the direction at the entry
    turn_way: float  # m from the gate to the start of the turn. NaN: no turn
    turn_moment: float  # s. NaN: no turn
    throttle: float  # 0 to 1, average


def read_control(flight: Flight, channels: Path, imu: Path) -> Control:
    """Read the raw stick and IMU tables of a flight."""
    sticks = _read(channels, "timestamp,roll,pitch,thrust,yaw")
    motion = _read(imu, "timestamp,accel_x,accel_y,accel_z")
    load_time = motion[:, 0] * 1e-6
    step = float(np.median(np.diff(load_time)))
    # The filter needs equal steps.
    even = np.arange(load_time[0], load_time[-1], step)
    vector = np.column_stack([np.interp(even, load_time, motion[:, k]) for k in (1, 2, 3)])
    low_pass = butter(2, LOAD_FILTER, fs=1 / step, output="sos")
    load = np.linalg.norm(sosfiltfilt(low_pass, vector, axis=0), axis=1) / GRAVITY
    middle = (sticks[:, [1, 2, 4]] - STICK_MIDDLE) / STICK_REACH
    throttle = (sticks[:, 3] - (STICK_MIDDLE - STICK_REACH)) / (2 * STICK_REACH)
    return Control(
        stick_time=sticks[:, 0] * 1e-6 - flight.clock - STICK_DELAY,
        sticks=np.column_stack([np.clip(middle, -1, 1), np.clip(throttle, 0, 1)]),
        load_time=even - flight.clock - LOAD_DELAY,
        load=load,
    )


def sticks_at(control: Control, times: np.ndarray) -> np.ndarray:
    """Return the sticks at these times in the flight, [n, 4]."""
    return np.column_stack([np.interp(times, control.stick_time, control.sticks[:, k]) for k in range(4)])


def load_at(control: Control, times: np.ndarray) -> np.ndarray:
    return np.interp(times, control.load_time, control.load)


def measure_lap(lap: Lap, gates: list[Gate], control: Control) -> LapMeasures:
    times = np.arange(lap.start, lap.gate_times[-1], STEP)
    inside = (control.stick_time >= lap.start) & (control.stick_time <= lap.gate_times[-1])
    travel = np.abs(np.diff(control.sticks[inside, :3], axis=0)).sum() / 2  # a full travel is from -1 to 1
    passes = [*range(PARTS), 0]
    margins = [
        edge_distance(_row(lap.flight.time, lap.flight.position, t), gates[g])
        for g, t in zip(passes, lap.gate_times, strict=True)
    ]
    closest = int(np.argmin(margins))
    return LapMeasures(
        max_load=float(load_at(control, times).max()),
        throttle=float(sticks_at(control, times)[:, 3].mean()),
        margin=float(margins[closest]),
        margin_gate=passes[closest] + 1,
        stick_travel=float(travel / lap.time),
    )


def measure_parts(lap: Lap, control: Control) -> list[PartMeasures]:
    return [_measure_part(lap, control, part) for part in range(PARTS)]


def _measure_part(lap: Lap, control: Control, part: int) -> PartMeasures:
    flight = lap.flight
    start, end = lap.gate_times[part : part + 2]
    rows = (flight.time > start) & (flight.time < end)
    times = np.r_[start, flight.time[rows], end]
    position = np.column_stack([np.interp(times, flight.time, flight.position[:, k]) for k in range(3)])
    velocity = np.column_stack([np.interp(times, flight.time, flight.velocity[:, k]) for k in range(3)])
    way = np.r_[0, np.cumsum(np.linalg.norm(np.diff(position, axis=0), axis=1))]
    speed = np.linalg.norm(velocity, axis=1)
    direction = velocity / speed[:, None]
    angle = np.degrees(np.arccos(np.clip(direction @ direction[0], -1, 1)))
    slowest = int(speed.argmin())
    turned = np.flatnonzero(angle > TURN_ANGLE)
    turn_way = turn_moment = np.nan
    if turned.size:
        k = int(turned[0])  # the angle is 0 at the gate, so k is 1 or more
        share = (TURN_ANGLE - angle[k - 1]) / (angle[k] - angle[k - 1])
        turn_way = way[k - 1] + share * (way[k] - way[k - 1])
        turn_moment = times[k - 1] + share * (times[k] - times[k - 1]) - lap.start
    grid = np.linspace(start, end, max(round((end - start) / STEP), 2))
    return PartMeasures(
        time=float(end - start),
        way=float(way[-1]),
        entry_speed=float(speed[0]),
        lowest_speed=float(speed[slowest]),
        lowest_moment=float(times[slowest] - lap.start),
        largest_angle=float(angle.max()),
        turn_way=float(turn_way),
        turn_moment=float(turn_moment),
        throttle=float(sticks_at(control, grid)[:, 3].mean()),
    )


def edge_distance(point: np.ndarray, gate: Gate) -> float:
    """Return the distance from a point in the gate plane to the nearest edge, in m. Negative: outside."""
    edges = np.roll(gate.corners, -1, axis=0) - gate.corners
    inward = np.cross(gate.normal, edges)
    inward /= np.linalg.norm(inward, axis=1)[:, None]
    inward *= np.sign(np.einsum("ij,ij->i", inward, gate.centre - gate.corners))[:, None]
    return float(np.einsum("ij,ij->i", inward, point - gate.corners).min())


def _row(time: np.ndarray, values: np.ndarray, at: float) -> np.ndarray:
    return np.array([np.interp(at, time, values[:, k]) for k in range(values.shape[1])])


def _read(path: Path, names: str) -> np.ndarray:
    with Path(path).open() as f:
        header = f.readline().strip()
        if not header.startswith(names):
            raise PilotError(f"{path}: the columns are {header}, not {names}")
        table = np.loadtxt(f, delimiter=",", ndmin=2)
    if len(table) < 2 or not np.isfinite(table).all() or not (np.diff(table[:, 0]) > 0).all():
        raise PilotError(f"{path}: the table is empty, has a bad value, or its times do not rise")
    return table
