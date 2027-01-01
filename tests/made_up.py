"""Made-up race data with a known answer, for the tests. Nothing here is a measurement.

The 7 gates stand on a circle of 4 m radius, as the real gates stand around the hall. A flight flies
straight lines between knots: the gate passes are the knots, so their times are known exactly.
"""

from pathlib import Path

import numpy as np

from lap3d.flight import COLUMNS, Flight

RATE = 120  # rows per second, as the camera tables
RADIUS = 4.0  # m
HALF = 0.765  # m, half the opening, as the real gates
UP = np.array([0.0, 0.0, 1.0])
LAP = (0, 1, 2, 3, 4, 5, 6, 0)  # gate indices of one lap, from 0 for gate 1


def centres() -> np.ndarray:
    """Return the centres of the 7 gates, [7, 3] m. Every second gate is 0.2 m higher."""
    angle = 2 * np.pi * np.arange(7) / 7
    return np.column_stack([RADIUS * np.cos(angle), RADIUS * np.sin(angle), 1.5 + 0.2 * (np.arange(7) % 2)])


def normals() -> np.ndarray:
    """Return the normals of the 7 gates, [7, 3]. They point along the circle, counter-clockwise."""
    angle = 2 * np.pi * np.arange(7) / 7
    return np.column_stack([-np.sin(angle), np.cos(angle), np.zeros(7)])


def lefts() -> np.ndarray:
    """Return the direction to the left of the pilot in each gate, [7, 3]. It points to the inside of the circle."""
    return np.cross(UP, normals())


def markers() -> np.ndarray:
    """Return the 4 corners of each gate, [7, 4, 3], in the order top left, top right, bottom right, bottom left."""
    c, left = centres(), lefts()
    offsets = [(HALF, HALF), (-HALF, HALF), (-HALF, -HALF), (HALF, -HALF)]
    return np.stack([c + a * left + b * UP for a, b in offsets], axis=1)


def route(gates: list[int], times: list[float], offsets: dict[int, float] | None = None) -> list[tuple]:
    """Return the knots of a flight: the gate passes at the given times, the first one after time 0.

    The flight starts at time 0 on the side of the first gate that it comes from, and it ends 0.5 s after
    the last pass on the side that it goes to. So every pass is a crossing, also the first and the last.
    offsets maps a pass number to its distance to the left of the gate centre, in m. An offset larger than
    HALF puts the pass outside the opening.
    """
    if times[0] <= 0:
        raise ValueError("the first pass must come after time 0")
    c, left, normal = centres(), lefts(), normals()
    offsets = offsets or {}
    first, last = gates[0], gates[-1]
    came_from = -np.sign(
        (c[gates[1]] - c[first]) @ normal[first]
    )  # the side of the first gate before the pass
    goes_to = np.sign((c[last] - c[gates[-2]]) @ normal[last])  # the side of the last gate after the pass
    lead_in = (0.0, c[first] + came_from * normal[first])
    tail = (times[-1] + 0.5, c[last] + goes_to * normal[last])
    passes = [
        (t, c[g] + offsets.get(k, 0.0) * left[g]) for k, (g, t) in enumerate(zip(gates, times, strict=True))
    ]
    return [lead_in, *passes, tail]


def lap_route(laps: int = 1, start: float = 1.0, parts: list[float] | None = None) -> list[tuple]:
    """Return the knots of flights with this many laps. Each lap flies the 7 parts in the given times (s)."""
    gates = list(range(7)) * laps + [0]
    parts = parts or [0.5] * 7 * laps
    return route(gates, (start + np.r_[0, np.cumsum(parts)]).tolist())


def flight(knots: list[tuple], name: str = "00p", rate: float = RATE) -> Flight:
    """Return a flight through the knots, with a row at each knot and at the rate in between."""
    knot_t = np.array([t for t, _ in knots], dtype=float)
    knot_p = np.array([p for _, p in knots], dtype=float)
    grid = np.arange(knot_t[0], knot_t[-1], 1 / rate)
    time = np.unique(np.r_[grid, knot_t])
    position = np.column_stack([np.interp(time, knot_t, knot_p[:, a]) for a in range(3)])
    seg = np.clip(np.searchsorted(knot_t, time, side="right") - 1, 0, len(knot_t) - 2)
    velocity = (knot_p[seg + 1] - knot_p[seg]) / (knot_t[seg + 1] - knot_t[seg])[:, None]
    n = len(time)
    return Flight(
        name=name,
        time=time - time[0],
        position=position,
        velocity=velocity,
        rotation=np.broadcast_to(np.eye(3), (n, 3, 3)).copy(),
        gyro=np.zeros((n, 3)),
        acceleration=np.tile([0.0, 0.0, 9.8], (n, 1)),
        sticks=np.zeros((n, 4)),
        motors=np.zeros((n, 4)),
        battery=np.full(n, 24.9),
        markers=markers(),
        repaired=np.zeros(n, dtype=bool),
    )


def write_table(path: Path, columns: dict[str, np.ndarray]) -> None:
    """Write a table with every column of the real layout. Columns that are not given hold zeros."""
    names = [name for group in COLUMNS.values() for name in group]
    n = len(next(iter(columns.values())))
    values = np.column_stack([columns.get(name, np.zeros(n)) for name in names])
    lines = ["timestamp,img_filename," + ",".join(names)]
    lines += [",".join(["0", "frame.jpg", *(repr(float(x)) for x in row)]) for row in values]
    Path(path).write_text("\n".join(lines) + "\n")
