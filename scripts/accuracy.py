"""Measure how exact the gates, the gate times and the time difference between the gates are.

uv run python scripts/accuracy.py      about 1 minute

Gates: the gates did not move between the six flights, so the distance of each corner to its median place is the error.
Gate times: each second row of a flight is taken away. The change of the gate times shows how much
the straight line between two rows matters.
Time difference: each part of each real lap is made 0.1 s slower, evenly over the part. Each of these copies goes through the same
steps as a real lap. The true time at each place is known, so the difference is the error. At the gates it is zero.
"""

from dataclasses import fields, replace

import numpy as np

from lap3d.build import RATE, best_of
from lap3d.compare import Samples, place_on_track, resample, time_at_place
from lap3d.flight import Flight, read_flight
from lap3d.laps import Lap, find_laps
from lap3d.source import RACE_FLIGHTS, fetch
from lap3d.track import find_gates

SLOWER = 0.1  # s
PLACES = np.linspace(0, 7, 1401)[1:-1]


def placed(lap: Lap, samples: Samples, best: Lap, reference: Samples) -> Samples:
    return replace(samples, place=place_on_track(samples, lap, reference, best, RATE))


def errors(lap: Lap, part: int, best: Lap, reference: Samples) -> np.ndarray:
    """Seconds between the known and the found time at each place, for a copy of the lap with one slow part."""
    start, end = lap.gate_times[part], lap.gate_times[part + 1]

    def slow(time: np.ndarray) -> np.ndarray:
        return time + SLOWER * np.clip((time - start) / (end - start), 0, 1)

    samples = placed(lap, resample(lap.flight, lap, RATE), best, reference)
    truth = slow(time_at_place(samples, lap, PLACES, RATE) + lap.start) - lap.start

    flight = replace(lap.flight, time=slow(lap.flight.time))
    copy = replace(lap, flight=flight, gate_times=slow(np.asarray(lap.gate_times)))
    samples = placed(copy, resample(flight, copy, RATE), best, reference)
    return np.abs(time_at_place(samples, copy, PLACES, RATE) - truth)


def every_second(flight: Flight, first: int) -> Flight:
    """The flight with each second row only."""
    rows = {
        field.name: value[first::2]
        for field in fields(flight)
        if isinstance(value := getattr(flight, field.name), np.ndarray) and len(value) == len(flight.time)
    }
    return replace(flight, **rows)


def main() -> None:
    laps, corners, moved = [], [], []
    for name in RACE_FLIGHTS:
        if name.endswith("p"):
            flight = read_flight(fetch(name))
            gates = find_gates(flight)
            found = find_laps(flight, gates)
            corners.append([gate.corners for gate in gates])
            for first in (0, 1):
                fewer = find_laps(every_second(flight, first), gates)
                if len(fewer) != len(found):
                    raise SystemExit(f"Flight {name} has other laps with each second row")
                moved += [np.abs(a.gate_times - b.gate_times) for a, b in zip(fewer, found, strict=True)]
            laps += found
    off = 100 * np.linalg.norm(corners - np.median(corners, axis=0), axis=-1)
    print(f"gate corners between the flights: {np.median(off):.1f} cm (median), largest {off.max():.1f} cm")
    moved = 1000 * np.concatenate(moved)
    print(
        f"gate times with each second row: {np.median(moved):.2f} ms (median), "
        f"{np.percentile(moved, 90):.1f} ms for 90 %, largest {moved.max():.1f} ms"
    )
    print("time difference between the gates:")
    best = laps[best_of(laps)]
    reference = resample(best.flight, best, RATE)
    found = 1000 * np.concatenate([errors(lap, part, best, reference) for lap in laps for part in range(7)])
    for share in (50, 99, 99.9):
        print(f"{share:>5} % of the places: below {np.percentile(found, share):.1f} ms")
    print(f"largest error: {found.max():.1f} ms")


if __name__ == "__main__":
    main()
