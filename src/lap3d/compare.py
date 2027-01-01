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

    Method, one part at a time. The path of a part runs from its gate pass through its rows to the next
    gate pass. The rows of the lap are matched to the path of the same part of the reference lap by dynamic
    time warping: the path with the smallest sum of squared distances that never goes back. A row is matched
    to a point on a piece of the reference path, not to a reference row, so the match follows the track
    between the rows. The place of a row is the part number plus the share of the reference path length at
    that point. The share counts the short pieces from each gate pass to the first and the last row. Where
    the rows match only an end of the reference path, they do not move along the track, so their place
    rises evenly in time between the rows that do move. A monotone cubic (PCHIP) goes through the place of
    the rows and through the gate passes, which are exact. The place never falls.
    """
    count = len(samples.position)
    gate_x = (lap.gate_times - lap.start) * rate
    parts = []
    for part in range(PARTS):
        first, last = _part_rows(lap, part, rate, count)
        path = _part_path(samples, lap, part, rate)
        ref_path = _part_path(reference_samples, reference_lap, part, rate)
        share = _arc_share(ref_path)
        values, stuck = _matched_shares(path, ref_path, share)
        raw = np.where(stuck, np.nan, part + values)[1:-1]
        x = np.arange(first, last + 1, dtype=float)
        inner = (x > gate_x[part] + ROUNDING) & (x < gate_x[part + 1] - ROUNDING)
        parts.append((np.arange(first, last + 1), x[inner], raw[inner]))
    place = np.clip(_curve(parts, gate_x, np.arange(PARTS + 1, dtype=float), count), 0, PARTS)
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


def _part_path(samples: Samples, lap: Lap, part: int, rate: float) -> np.ndarray:
    """Return the positions of a part of a lap: the gate pass at each end, and the rows between them.

    The gate passes are on the flight between two rows, so they come from the spline of the flight at the
    gate times. The path starts and ends there, so the matching of both ends is not forced onto a row.
    """
    flight = lap.flight
    spline = CubicHermiteSpline(flight.time, flight.position, flight.velocity)
    first, last = _part_rows(lap, part, rate, len(samples.position))
    start, end = lap.gate_times[part], lap.gate_times[part + 1]
    return np.vstack([spline(start)[None], samples.position[first : last + 1], spline(end)[None]])


def _arc_share(positions: np.ndarray) -> np.ndarray:
    """Return the share of the path length at each row, from 0 at the first row to 1 at the last."""
    length = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(positions, axis=0), axis=1))]
    if length[-1] == 0:
        return np.linspace(0.0, 1.0, len(positions))
    return length / length[-1]


def _matched_shares(rows: np.ndarray, path: np.ndarray, share: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return the share of the reference path that each row is matched to, averaged over its path cells.

    The second value is True for a row that is matched only to the first or the last piece. Such a row has
    no progress of its own along the track, so its place is filled in later, evenly in time.

    The reference path is a chain of pieces, piece j from point j to point j + 1. A row is matched to a
    piece at the point nearest to it on the piece, and the share of that point lies between the shares of
    the two ends.
    """
    cost, value = _cells(rows, path, share)
    total = _accumulate(cost)
    sums, counts = np.zeros(len(rows)), np.zeros(len(rows))
    cells = _best_path(total)
    for i, j in cells:
        sums[i] += value[i, j]
        counts[i] += 1
    last = len(share) - 2
    stuck = np.zeros(len(rows), dtype=bool)
    if last > 0:
        for i in range(len(rows)):
            piece = [j for row, j in cells if row == i]
            stuck[i] = all(j == last for j in piece) or all(j == 0 for j in piece)
    return sums / counts, stuck


def _cells(
    rows: np.ndarray, path: np.ndarray, share: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the cost (squared distance), the share and the unclamped position along each piece, per row."""
    start = path[:-1]
    step = np.diff(path, axis=0)
    length2 = np.sum(step * step, axis=1)
    moving = length2 > 0
    safe = np.where(moving, length2, 1.0)
    rel = rows[:, None, :] - start[None, :, :]
    along = np.where(moving, np.einsum("ijk,jk->ij", rel, step) / safe, 0.0)
    clamped = np.clip(along, 0.0, 1.0)
    nearest = start[None, :, :] + clamped[:, :, None] * step[None, :, :]
    cost = np.sum((rows[:, None, :] - nearest) ** 2, axis=2)
    value = share[:-1][None, :] + clamped * np.diff(share)[None, :]
    return cost, value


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


def _spread_flats(values: np.ndarray) -> np.ndarray:
    """Return the values with each run of equal values spread evenly between the value before and after it.

    The first and the last value stay. A flat run means that the rows do not move along the reference, so
    the place rises evenly in time between the rows that do move.
    """
    out = values.copy()
    last = len(values) - 1
    i = 1
    while i < last:
        j = i
        while j + 1 < last and abs(values[j + 1] - values[i]) < 1e-9:
            j += 1
        if j > i:
            out[i : j + 1] = np.linspace(out[i - 1], values[j + 1], j - i + 3)[1:-1]
        i = j + 1
    return out


def _curve(
    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray]], gate_x: np.ndarray, gates: np.ndarray, count: int
) -> np.ndarray:
    """Return the place of every sample, from the raw place of the rows of each part and the gate passes."""
    place = np.full(count, float(PARTS))
    for part, (rows, x, y) in enumerate(parts):
        knots_x = np.r_[gate_x[part], x, gate_x[part + 1]]
        knots_y = np.r_[gates[part], y, gates[part + 1]]
        missing = np.isnan(knots_y)
        knots_y[missing] = np.interp(knots_x[missing], knots_x[~missing], knots_y[~missing])
        knots_y = _spread_flats(np.maximum.accumulate(knots_y))
        place[rows] = PchipInterpolator(knots_x, knots_y)(rows)
    return place
