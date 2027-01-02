"""Share the lost time of each part among its causes. docs/contract.md has the rules."""

from dataclasses import dataclass

import numpy as np

from lap3d.compare import time_at_place
from lap3d.laps import PARTS, Lap
from lap3d.pilot import TURN_PART_ANGLE, PartMeasures
from lap3d.scene import Samples

LOSS = 0.02  # s. A smaller loss gets no explanation
SMALLEST = 0.01  # s. A smaller share is not a cause
SHARE = 0.25  # of the lost time. A cause explains at least this much
SURE = 2.5  # A slope counts when it is this many standard errors away from zero
AT_MOST = 2  # causes for each part
LATER = 0.2  # m. A turn that starts this much later is named with the longer way
PLACES = 101  # points in a part where two laps are compared

# The measures that explain the pace. Each one is better when it is higher. The lowest speed is a measure
# of its own only in a turn. In the other parts it is the speed at one of the gates.
MEASURES = {"entry": "entry_speed", "turn": "lowest_speed", "throttle": "throttle"}


@dataclass(frozen=True)
class Cause:
    kind: str  # way, entry, turn or throttle
    text: str
    time: float  # s from the start of the lap, the moment to look at
    seconds: float  # s of the lost time. Negative: the lap won time here


def way_share(part: PartMeasures, best: PartMeasures) -> float:
    """Return the seconds of the time difference that the longer way takes. The rest is the slower pace."""
    return (part.way - best.way) * (part.time / part.way + best.time / best.way) / 2


def turn_parts(measures: list[list[PartMeasures]]) -> list[bool]:
    return [
        bool(np.median([lap[part].largest_angle for lap in measures]) > TURN_PART_ANGLE)
        for part in range(PARTS)
    ]


def find_slopes(measures: list[list[PartMeasures]], best: int) -> list[dict[str, float]]:
    """Return for each part how many seconds one unit of each measure takes, over all laps together.

    Least squares with a constant. The target is the lost time without the share of the way. The constant
    takes what the best lap does better than all others in a way that no measure shows. Without it, a measure
    where the best lap is special would look like a cause, also when it has nothing to do with the time. A
    measure that is not sure, or that points the wrong way, leaves the model, the weakest one first.
    """
    slopes = []
    for part, is_turn in enumerate(turn_parts(measures)):
        b = measures[best][part]
        others = [lap[part] for k, lap in enumerate(measures) if k != best]
        pace = np.array([m.time - b.time - way_share(m, b) for m in others])
        pace -= pace.mean()
        table = {
            kind: np.array([_difference(m, b, kind) for m in others])
            for kind in MEASURES
            if kind != "turn" or is_turn
        }
        kinds = [kind for kind, values in table.items() if np.ptp(values) > 0]
        kept: dict[str, float] = {}
        while kinds and len(others) > len(kinds) + 1:
            x = np.column_stack([table[kind] - table[kind].mean() for kind in kinds])
            inverse = np.linalg.pinv(x.T @ x)
            slope = inverse @ x.T @ pace
            variance = ((pace - x @ slope) ** 2).sum() / (len(x) - len(kinds) - 1)
            sureness = slope / np.sqrt(np.maximum(variance * np.diag(inverse), 1e-24))
            weakest = int(np.argmax(sureness))  # a good slope is far below zero
            if sureness[weakest] <= -SURE:
                kept = dict(zip(kinds, map(float, slope), strict=True))
                break
            kinds.pop(weakest)
        slopes.append(kept)
    return slopes


def shares(part: PartMeasures, best: PartMeasures, slopes: dict[str, float]) -> dict[str, float]:
    """Return the seconds of each cause. Negative: the lap gained time there."""
    return {"way": way_share(part, best)} | {
        kind: slope * _difference(part, best, kind) for kind, slope in slopes.items()
    }


def unseen_errors(measures: list[list[PartMeasures]], flights: list[str], best: int) -> np.ndarray:
    """Return how far the sum of the shares is from the lost time, in s, [laps, 7].

    The slopes for a lap come from the other flights only, so the model never saw the lap that it explains.
    The best lap is the reference and stays in.
    """
    errors = np.zeros((len(measures), PARTS))
    for name in dict.fromkeys(flights):
        seen = [k for k, f in enumerate(flights) if f != name or k == best]
        slopes = find_slopes([measures[k] for k in seen], seen.index(best))
        for k in (k for k, f in enumerate(flights) if f == name):
            for part in range(PARTS):
                m, b = measures[k][part], measures[best][part]
                errors[k, part] = sum(shares(m, b, slopes[part]).values()) - (m.time - b.time)
    return errors


def explain(
    laps: list[Lap], samples: list[Samples], measures: list[list[PartMeasures]], best: int, rate: float
) -> list[list[list[Cause]]]:
    """Return the causes for each lap and each part, the largest first, and after them the largest gain."""
    slopes, turns = find_slopes(measures, best), turn_parts(measures)
    reference = (laps[best], samples[best], measures[best])
    return [
        [_explain_part(own, reference, part, turns[part], slopes[part], rate) for part in range(PARTS)]
        for own in zip(laps, samples, measures, strict=True)
    ]


def _explain_part(
    own: tuple, reference: tuple, part: int, is_turn: bool, slopes: dict[str, float], rate: float
) -> list[Cause]:
    lap, samples, m = own[0], own[1], own[2][part]
    best_lap, best_samples, b = reference[0], reference[1], reference[2][part]
    lost = m.time - b.time
    if lost < LOSS:
        return []
    seconds = shares(m, b, slopes)
    enough = max(SMALLEST, SHARE * lost)
    order = sorted(seconds, key=lambda kind: -seconds[kind])
    named = [kind for kind in order if seconds[kind] >= enough][:AT_MOST]
    # Without the largest gain, a cause could look larger than the whole loss.
    if seconds[order[-1]] <= -enough:
        named.append(order[-1])
    if not named:
        return []
    gate = part + 1
    texts = {
        "way": f"{m.way:.1f} m flown, {b.way:.1f} m in the best lap",
        "entry": f"{m.entry_speed:.1f} m/s at gate {gate}, {b.entry_speed:.1f} m/s in the best lap",
        "turn": f"Lowest speed {m.lowest_speed:.1f} m/s, {b.lowest_speed:.1f} m/s in the best lap",
        "throttle": f"{100 * m.throttle:.0f} % throttle on average, {100 * b.throttle:.0f} % in the best lap",
    }
    if is_turn and m.way > b.way and m.turn_way - b.turn_way >= LATER:
        texts["way"] += f". The turn starts {m.turn_way:.1f} m after gate {gate}, not {b.turn_way:.1f} m"
    places = np.linspace(part, part + 1, PLACES)
    at = time_at_place(samples, lap, places, rate)
    best_at = time_at_place(best_samples, best_lap, places, rate)
    apart = _along(samples.position, at, rate) - _along(best_samples.position, best_at, rate)
    less = _along(best_samples.sticks, best_at, rate) - _along(samples.sticks, at, rate)
    moments = {
        "way": at[np.linalg.norm(apart, axis=1).argmax()],  # the farthest away from the best line
        "entry": lap.gate_times[part] - lap.start,
        "turn": m.lowest_moment,
        "throttle": at[less[:, 3].argmax()],  # the most behind the throttle of the best lap
    }
    return [Cause(kind, texts[kind], float(moments[kind]), float(seconds[kind])) for kind in named]


def _difference(part: PartMeasures, best: PartMeasures, kind: str) -> float:
    return getattr(part, MEASURES[kind]) - getattr(best, MEASURES[kind])


def _along(values: np.ndarray, times: np.ndarray, rate: float) -> np.ndarray:
    """Return the samples at these times from the start of the lap."""
    grid = np.arange(len(values)) / rate
    return np.column_stack([np.interp(times, grid, values[:, k]) for k in range(values.shape[1])])
