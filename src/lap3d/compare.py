"""Sample a lap at a fixed rate, place it on the track and compare it with another lap.

docs/contract.md has the definitions.
"""

import math

import numpy as np
from scipy.interpolate import CubicHermiteSpline, PchipInterpolator
from scipy.spatial.transform import Rotation, Slerp

from lap3d.flight import Flight
from lap3d.laps import PARTS, Lap
from lap3d.scene import Samples

SMOOTH_SAMPLES = 9  # rows of the moving average of the raw place
PIN_PASSES = 6  # rounds of the gate correction. The error falls by about 30 times in each round.
ROUNDING = 1e-9  # samples. A gate time that is a whole number of samples must not round to the next one.


def resample(flight: Flight, lap: Lap, rate: float) -> Samples:
    """Return the lap at this rate, sample k at k / rate s after its start. The place is not set yet.

    The last sample is at or up to one step after the end of the lap. A sample after the last row of the
    flight takes the last row.
    """
    count = math.ceil(lap.time * rate - ROUNDING) + 1
    times = lap.start + np.arange(count) / rate
    inside = np.clip(times, flight.time[0], flight.time[-1])
    position = CubicHermiteSpline(flight.time, flight.position, flight.velocity)(inside)
    quaternions = _without_sign_jumps(Rotation.from_matrix(flight.rotation).as_quat(scalar_first=True))
    rotation = Slerp(flight.time, Rotation.from_quat(quaternions, scalar_first=True))(inside)
    speed = np.interp(inside, flight.time, np.linalg.norm(flight.velocity, axis=1))
    return Samples(
        position=position,
        rotation=rotation.as_quat(scalar_first=True),
        speed=speed,
        place=np.empty(0),
    )


def place_on_track(
    samples: Samples, lap: Lap, reference_samples: Samples, reference_lap: Lap, rate: float
) -> np.ndarray:
    """Return the place of each sample of the lap, from 0 at the start to 7 at the end.

    Method, one part at a time. The part is matched with the same part of the reference lap by dynamic
    time warping on the positions: the path with the smallest sum of squared distances that never goes
    back. Each row of the lap gets the mean reference row that it matches. Its raw place is the part
    number plus the share of the reference path length at that reference row. A moving average smooths the
    raw place, which keeps it rising and removes the steps of the matching. A monotone cubic (PCHIP) goes
    through the smoothed values and through the two gate passes of the part. A part uses only its own rows,
    so a slow part does not change the place before it.
    The gate passes must be exact, but the samples are joined by straight lines. So the place at each gate
    is corrected a few times: the value at the gate pass moves by the error of the straight line between the
    samples around it. The corrected values keep the order, so the place never falls.
    """
    count = len(samples.position)
    gate_x = (lap.gate_times - lap.start) * rate
    parts = []
    for part in range(PARTS):
        first, last = _part_rows(lap, part, rate, count)
        ref_first, ref_last = _part_rows(reference_lap, part, rate, len(reference_samples.position))
        rows = samples.position[first : last + 1]
        ref_rows = reference_samples.position[ref_first : ref_last + 1]
        share = _arc_share(ref_rows)
        raw = part + np.interp(_matched_rows(rows, ref_rows), np.arange(len(share)), share)
        parts.append(_part_knots(raw, np.arange(first, last + 1), gate_x[part], gate_x[part + 1]))
    gates = np.arange(PARTS + 1, dtype=float)
    for _ in range(PIN_PASSES):
        place = _curve(parts, gate_x, gates, count)
        gates[:PARTS] += np.arange(PARTS) - np.interp(gate_x[:PARTS], np.arange(count), place)
    place = np.clip(_curve(parts, gate_x, gates, count), 0, PARTS)
    place[np.arange(count) / rate >= lap.time] = PARTS
    return place


def time_at_place(samples: Samples, lap: Lap, places: np.ndarray, rate: float) -> np.ndarray:
    """Return the time in s from the start of the lap at which it first reaches each place, from 0 to 7.

    The gate times are exact anchors: place k is reached at gate k. Between two samples the time is
    linear, and a gate inside the interval splits it at the gate time. So a place that is a whole number
    gives the gate time exactly, also 7 at the end of the lap, which a sample cannot hold.
    """
    places = np.asarray(places, dtype=float)
    if places.size and (places.min() < 0 or places.max() > PARTS):
        raise ValueError(f"the places must lie from 0 to {PARTS}, not from {places.min()} to {places.max()}")
    gate_t = lap.gate_times - lap.start
    place = samples.place
    lo = np.clip(np.searchsorted(place, places, side="left"), 1, len(place) - 1)
    a = lo - 1
    p0, p1 = place[a], place[lo]
    t0 = np.where(_is_whole(p0), gate_t[np.round(p0).astype(int)], a / rate)
    t1 = np.where(_is_whole(p1), gate_t[np.round(p1).astype(int)], lo / rate)
    gate = np.floor(p0) + 1
    split = (gate < p1) & (gate <= PARTS)
    tg = gate_t[np.clip(gate, 0, PARTS).astype(int)]
    left = split & (places > gate)
    pa = np.where(left, gate, p0)
    ta = np.where(left, tg, t0)
    pb = np.where(split & ~left, gate, p1)
    tb = np.where(split & ~left, tg, t1)
    span = np.where(pb > pa, pb - pa, 1.0)
    out = ta + np.where(pb > pa, (places - pa) / span, 0.0) * (tb - ta)
    whole = _is_whole(places)
    return np.where(whole, gate_t[np.round(places).astype(int)], out)


def time_difference(
    samples: Samples, lap: Lap, other_samples: Samples, other: Lap, places: np.ndarray, rate: float
) -> np.ndarray:
    """Return the time of the lap minus the time of the other lap at each place, in s. Positive means slower.

    Both laps are timed from their start, see time_at_place.
    """
    return time_at_place(samples, lap, places, rate) - time_at_place(other_samples, other, places, rate)


def _is_whole(values: np.ndarray) -> np.ndarray:
    return values == np.round(values)


def _without_sign_jumps(quaternions: np.ndarray) -> np.ndarray:
    """Flip the sign of a quaternion when it points away from the one before, so that neighbours are close."""
    dots = np.einsum("ij,ij->i", quaternions[1:], quaternions[:-1])
    flips = np.where(dots < 0, -1.0, 1.0)
    signs = np.r_[1.0, np.cumprod(flips)]
    return quaternions * signs[:, None]


def _part_rows(lap: Lap, part: int, rate: float, count: int) -> tuple[int, int]:
    """Return the first and the last sample of a part. The samples are inside the gate times."""
    start, end = lap.gate_times[part] - lap.start, lap.gate_times[part + 1] - lap.start
    first = math.ceil(start * rate - ROUNDING)
    last = min(math.floor(end * rate + ROUNDING), count - 1)
    return first, last


def _arc_share(positions: np.ndarray) -> np.ndarray:
    """Return the share of the path length at each row, from 0 at the first row to 1 at the last."""
    length = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(positions, axis=0), axis=1))]
    if length[-1] == 0:
        return np.linspace(0.0, 1.0, len(positions))
    return length / length[-1]


def _matched_rows(rows: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Return for each row the mean index of the reference rows that it matches in the best path."""
    cost = np.sum((rows[:, None, :] - reference[None, :, :]) ** 2, axis=2)
    total = _accumulate(cost)
    sums, counts = np.zeros(len(rows)), np.zeros(len(rows))
    for i, j in _best_path(total):
        sums[i] += j
        counts[i] += 1
    return sums / counts


def _accumulate(cost: np.ndarray) -> np.ndarray:
    """Return the smallest cost of a path from the first cell to each cell, for steps (1, 1), (1, 0), (0, 1).

    A cell adds its cost once. The row recursion is solved with a running minimum, so each row is one
    vector operation.
    """
    rows, cols = cost.shape
    total = np.empty((rows, cols))
    for i in range(rows):
        above = np.full(cols, np.inf)
        if i == 0:
            above[0] = 0.0
        else:
            above[0] = total[i - 1, 0]
            above[1:] = np.minimum(total[i - 1, :-1], total[i - 1, 1:])
        running = np.cumsum(cost[i])
        before = np.r_[0.0, running[:-1]]
        total[i] = running + np.minimum.accumulate(above - before)
    return total


def _best_path(total: np.ndarray) -> list[tuple[int, int]]:
    """Return the cells of the best path from the first cell to the last one."""
    i, j = total.shape[0] - 1, total.shape[1] - 1
    path = [(i, j)]
    while i > 0 or j > 0:
        options = []
        if i > 0 and j > 0:
            options.append((total[i - 1, j - 1], i - 1, j - 1))
        if i > 0:
            options.append((total[i - 1, j], i - 1, j))
        if j > 0:
            options.append((total[i, j - 1], i, j - 1))
        _, i, j = min(options)
        path.append((i, j))
    return path


def _part_knots(
    raw: np.ndarray, rows: np.ndarray, start_x: float, end_x: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the rows of one part and the knots of its smooth place, as (rows, x, y).

    The knots are the moving average every SMOOTH_SAMPLES rows. They keep away from the two gate passes, so
    that each gate has a straight stretch of curve to correct.
    """
    smooth = _moving_average(raw, SMOOTH_SAMPLES)
    idx = np.arange(0, len(raw), SMOOTH_SAMPLES)
    keep = (rows[idx] - start_x > SMOOTH_SAMPLES / 2) & (end_x - rows[idx] > SMOOTH_SAMPLES / 2)
    idx = idx[keep]
    return rows, rows[idx].astype(float), smooth[idx]


def _curve(
    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray]], gate_x: np.ndarray, gates: np.ndarray, count: int
) -> np.ndarray:
    """Return the place of every sample, from the knots of each part and the place at each gate pass."""
    place = np.full(count, float(PARTS))
    for part, (rows, knot_x, knot_y) in enumerate(parts):
        x = np.r_[gate_x[part], knot_x, gate_x[part + 1]]
        y = np.r_[gates[part], knot_y, gates[part + 1]]
        place[rows] = PchipInterpolator(x, np.maximum.accumulate(y))(rows)
    return place


def _moving_average(values: np.ndarray, width: int) -> np.ndarray:
    """Return the moving average over an odd width. The ends repeat the first and the last value."""
    half = width // 2
    padded = np.pad(values, half, mode="edge")
    return np.convolve(padded, np.ones(width) / width, mode="valid")
