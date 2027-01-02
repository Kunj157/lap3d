"""Make the lap report from the camera path and compare it with the report from the motion capture."""

from dataclasses import dataclass, replace

import numpy as np

from lap3d.causes import Cause, explain
from lap3d.compare import Samples, place_on_track, resample
from lap3d.laps import PARTS, Lap
from lap3d.pilot import Control, PartMeasures, load_at, measure_parts, sticks_at


class ReportError(Exception):
    pass


@dataclass(frozen=True)
class Report:
    laps: list[Lap]
    measures: list[list[PartMeasures]]
    causes: list[list[list[Cause]]]


def camera_report(
    laps: list[Lap],
    samples: list[Samples],
    measures: list[list[PartMeasures]],
    seen: dict[int, Lap],
    control: Control,
    best: int,
    rate: float,
) -> Report:
    """Return the report again, after the laps in `seen` (index: lap) took the place of the measured ones.

    The flight with the camera has nothing from the motion capture any more: its path comes from the camera, its sticks from the recorder, and the best lap is one of its laps.
    The other flights only help to find how many seconds go together with a lower speed.
    """
    if best not in seen:
        raise ReportError("the camera did not see the best lap, so there is nothing to compare with")
    name = laps[best].flight.name
    laps, samples, measures = list(laps), list(samples), list(measures)
    for k, lap in seen.items():
        laps[k], measures[k] = lap, measure_parts(lap, control)
        samples[k] = resample(lap.flight, lap, rate)
        times = lap.start + np.arange(len(samples[k].position)) / rate
        samples[k] = replace(samples[k], sticks=sticks_at(control, times), load=load_at(control, times))
    for k, lap in seen.items():
        samples[k] = replace(
            samples[k], place=place_on_track(samples[k], lap, samples[best], laps[best], rate)
        )
    # A lap of this flight that the camera did not see has only measured values, so it does not count.
    use = [k for k, lap in enumerate(laps) if k in seen or lap.flight.name != name]
    causes = [[[] for _ in range(PARTS)] for _ in laps]
    found = explain(
        [laps[k] for k in use], [samples[k] for k in use], [measures[k] for k in use], use.index(best), rate
    )
    for k, own in zip(use, found, strict=True):
        causes[k] = own
    return Report(laps, measures, causes)


def compare_reports(measured: Report, camera: Report, seen: list[int], best: int) -> str:
    """Return how well the lost times and the reasons of the camera laps agree with the measured ones."""
    use = [k for k in seen if k != best]

    def lost(report: Report) -> np.ndarray:
        return np.array([report.laps[k].part_times - report.laps[best].part_times for k in use])

    def reasons(report: Report) -> dict[tuple[int, int, str], float]:
        return {
            (k, part, cause.kind): cause.seconds
            for k in use
            for part, causes in enumerate(report.causes[k])
            for cause in causes
        }

    off = 1000 * np.abs(lost(measured) - lost(camera)).ravel()
    real, own = reasons(measured), reasons(camera)
    both = sorted(real.keys() & own.keys())
    shares = 1000 * np.abs([real[key] - own[key] for key in both])
    return (
        f"Report from the camera, {len(use)} laps against the best one:\n"
        f"  lost time of a part: {np.median(off):.0f} ms off (median), {np.percentile(off, 90):.0f} ms for 90 %, "
        f"largest {off.max():.0f}\n"
        f"  reasons: {len(both)} of the {len(real)} measured ones are there, and {len(own) - len(both)} others\n"
        f"  share of a reason: {np.median(shares):.0f} ms off (median), {np.percentile(shares, 90):.0f} ms for 90 %"
    )
