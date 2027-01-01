"""Find the gate passes and the laps of a flight. docs/contract.md has the definitions."""

from dataclasses import dataclass

import numpy as np

from lap3d.flight import Flight
from lap3d.track import Gate, crossings

LAP_GATES = (1, 2, 3, 4, 5, 6, 7, 1)  # the gates of one lap, in order
PARTS = len(LAP_GATES) - 1


@dataclass(frozen=True, eq=False)
class Pass:
    """One pass through the opening of a gate, in the direction of the normal."""

    gate: int  # 1 to 7
    time: float  # s in the flight
    position: np.ndarray  # [3] m, hall axes


@dataclass(frozen=True, eq=False)
class Lap:
    """One lap of a flight. The gate times run from the first pass of gate 1 to the last one."""

    flight: Flight
    number: int  # from 1 in each flight
    gate_times: np.ndarray  # [8] s in the flight
    length: float  # m, along the rows between the two pass points
    top_speed: float  # m/s

    @property
    def start(self) -> float:
        return float(self.gate_times[0])

    @property
    def time(self) -> float:
        return float(self.gate_times[-1] - self.gate_times[0])

    @property
    def part_times(self) -> np.ndarray:
        """Return the time of each part, 1-2 to 7-1, in s."""
        return np.diff(self.gate_times)


def find_passes(flight: Flight, gates: list[Gate]) -> list[Pass]:
    """Return the passes of all gates in the order of time. Passes against the normal do not count."""
    passes = []
    for gate in gates:
        time, point, sign = crossings(flight, gate)
        passes += [
            Pass(gate.number, float(t), p) for t, p in zip(time[sign > 0], point[sign > 0], strict=True)
        ]
    return sorted(passes, key=lambda p: p.time)


def find_laps(flight: Flight, gates: list[Gate]) -> list[Lap]:
    """Return the laps of a flight.

    A lap with a missed gate does not count. The next lap starts at the next pass of gate 1.
    """
    passes = find_passes(flight, gates)
    laps = []
    i = 0
    while i < len(passes):
        lap = passes[i : i + PARTS + 1]
        if len(lap) == PARTS + 1 and tuple(p.gate for p in lap) == LAP_GATES:
            laps.append(_make_lap(flight, len(laps) + 1, lap))
            i += PARTS  # the last pass of this lap starts the next one
        else:
            i += 1
    return laps


def _make_lap(flight: Flight, number: int, passes: list[Pass]) -> Lap:
    """Return the lap with its length and top speed, from the rows between the first and the last pass."""
    start, end = passes[0].time, passes[-1].time
    inside = (flight.time > start) & (flight.time < end)
    path = np.vstack([passes[0].position, flight.position[inside], passes[-1].position])
    speed = np.linalg.norm(flight.velocity[inside], axis=1)
    return Lap(
        flight=flight,
        number=number,
        gate_times=np.array([p.time for p in passes]),
        length=float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum()),
        top_speed=float(speed.max()),
    )
