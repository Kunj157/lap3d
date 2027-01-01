"""Measure how exact the time difference between the gates is.

uv run python scripts/accuracy.py      about 1 minute

Each part of each real lap is made 0.1 s slower, evenly over the part. Each of these copies goes through the same
steps as a real lap. The true time at each place is known, so the difference is the error. At the gates it is zero.
"""

from dataclasses import replace

import numpy as np

from lap3d.build import RATE, best_of
from lap3d.compare import Samples, place_on_track, resample, time_at_place
from lap3d.flight import read_flight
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


def main() -> None:
    laps = []
    for name in RACE_FLIGHTS:
        if name.endswith("p"):
            flight = read_flight(fetch(name))
            laps += find_laps(flight, find_gates(flight))
    best = laps[best_of(laps)]
    reference = resample(best.flight, best, RATE)
    found = 1000 * np.concatenate([errors(lap, part, best, reference) for lap in laps for part in range(7)])
    for share in (50, 99, 99.9):
        print(f"{share:>5} % of the places: below {np.percentile(found, share):.1f} ms")
    print(f"largest error: {found.max():.1f} ms")


if __name__ == "__main__":
    main()
