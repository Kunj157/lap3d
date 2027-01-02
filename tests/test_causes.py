"""The rules must find the fault that was put into a made-up lap."""

from dataclasses import replace

import numpy as np
import pytest
from made_up_faults import TURNS, fly, usual, varied, with_fault

from lap3d.causes import LOSS, explain, find_slopes, unseen_errors, way_share
from lap3d.compare import place_on_track, resample
from lap3d.pilot import measure_parts, sticks_at

RATE = 120
# Kind and size: about 2.5 times the usual spread, so that it stands out as in a real bad part.
FAULTS = {"entry": 3.0, "turn": 1.8, "late": 0.5, "way": 1.1, "throttle": 0.16}


def explain_laps(styles):
    """Return the causes and the measures of these laps. The best lap is the first one."""
    flown = [fly(s) for s in styles]
    laps = [lap for lap, _ in flown]
    samples = [resample(lap.flight, lap, RATE) for lap in laps]
    placed = [
        replace(
            s,
            place=place_on_track(s, lap, samples[0], laps[0], RATE),
            sticks=sticks_at(control, np.arange(len(s.position)) / RATE),
        )
        for s, (lap, control) in zip(samples, flown, strict=True)
    ]
    measures = [measure_parts(lap, control) for lap, control in flown]
    return explain(laps, placed, measures, 0, RATE), measures


@pytest.fixture(scope="module")
def crowd():
    """42 laps that differ a little. The slopes come from them."""
    random = np.random.default_rng(3)
    return [varied(random) for _ in range(42)]


def cases():
    return [(k, p) for k in FAULTS for p in range(7) if k not in ("turn", "late") or p in TURNS]


def test_the_rules_find_the_fault_that_was_put_in(crowd):
    styles = [usual(), *crowd, *(with_fault(usual(), kind, part, FAULTS[kind]) for kind, part in cases())]
    causes, measures = explain_laps(styles)
    missed = []
    for (kind, part), found, m in zip(cases(), causes[43:], measures[43:], strict=True):
        assert m[part].time - measures[0][part].time >= LOSS, "the fault costs time"
        first = found[part][0] if found[part] else None
        # A later turn is a longer way, and the sentence says where the turn starts.
        hit = first and (first.kind == kind or (kind == "late" and "The turn starts" in first.text))
        if not hit:
            missed.append((kind, part + 1, [(c.kind, round(c.seconds, 3)) for c in found[part]]))
        # The speed at a gate also belongs to the part before it. All other parts stay without a cause.
        touched = {part, (part - 1) % 7} if kind == "entry" else {part}
        assert not [p + 1 for p in range(7) if p not in touched and found[p]], (kind, part + 1)
    print(f"{len(cases()) - len(missed)} of {len(cases())} faults come first in the report. Others: {missed}")
    assert not missed


def test_the_best_lap_has_no_causes(crowd):
    causes, _ = explain_laps([usual(), *crowd[:12]])
    assert causes[0] == [[]] * 7


def test_a_measure_that_has_nothing_to_do_with_the_time_gets_no_slope(crowd):
    _, measures = explain_laps([usual(), *crowd])
    order = np.r_[0, 1 + np.random.default_rng(0).permutation(len(crowd))]
    mixed = [
        [replace(m, entry_speed=measures[j][p].entry_speed) for p, m in enumerate(lap)]
        for lap, j in zip(measures, order, strict=True)
    ]
    assert sum("entry" in slopes for slopes in find_slopes(measures, 0)) >= 6
    assert sum("entry" in slopes for slopes in find_slopes(mixed, 0)) <= 1


def test_a_special_best_lap_does_not_make_a_cause(crowd):
    """The best lap has far more throttle than all others, but among the others it changes nothing."""
    _, measures = explain_laps([usual(), *crowd])
    random = np.random.default_rng(1)
    mixed = [
        [replace(m, throttle=0.9 if k == 0 else random.uniform(0.4, 0.6)) for m in lap]
        for k, lap in enumerate(measures)
    ]
    # The best lap is also faster than the crowd for a reason that no measure shows.
    mixed[0] = [replace(m, time=m.time - 0.1) for m in mixed[0]]
    assert sum("throttle" in slopes for slopes in find_slopes(mixed, 0)) <= 1


def test_a_gain_comes_after_the_causes(crowd):
    style = with_fault(usual(), "turn", 1, 2.0)
    style = with_fault(style, "throttle", 1, -0.1)  # more throttle than usual
    causes, measures = explain_laps([usual(), *crowd, style])
    found = causes[-1][1]
    assert measures[-1][1].time > measures[0][1].time + LOSS
    assert [(c.kind, c.seconds > 0) for c in found] == [("turn", True), ("throttle", False)]


def test_the_way_and_the_pace_together_are_the_lost_time(crowd):
    _, measures = explain_laps([usual(), crowd[0]])
    for m, b in zip(measures[1], measures[0], strict=True):
        pace = (m.time / m.way - b.time / b.way) * (m.way + b.way) / 2
        assert way_share(m, b) + pace == pytest.approx(m.time - b.time, abs=1e-12)


def test_the_error_on_unseen_flights_does_not_use_the_flight_itself(crowd):
    """A change of the times in one flight must not change the slopes that explain this flight."""
    _, measures = explain_laps([usual(), *crowd])
    flights = [f"{k % 6}" for k in range(43)]
    before = unseen_errors(measures, flights, 0)
    slower = [
        [replace(m, time=m.time + 0.5) for m in lap] if f == "3" else lap
        for lap, f in zip(measures, flights, strict=True)
    ]
    after = unseen_errors(slower, flights, 0)
    rows = [k for k, f in enumerate(flights) if f == "3"]
    way_grows = np.array(
        [
            [
                way_share(a, b) - way_share(c, b)
                for a, c, b in zip(slower[k], measures[k], measures[0], strict=True)
            ]
            for k in rows
        ]
    )
    np.testing.assert_allclose(after[rows], before[rows] - 0.5 + way_grows, atol=1e-9)


def test_the_fault_is_in_the_report_when_everything_else_varies_too():
    first = named = total = 0
    for seed in range(2):
        random = np.random.default_rng(seed)
        crowd = [varied(random) for _ in range(42)]
        faulty = [with_fault(varied(random), kind, part, FAULTS[kind]) for kind, part in cases()]
        causes, measures = explain_laps([usual(), *crowd, *faulty])
        for (kind, part), found, m in zip(cases(), causes[43:], measures[43:], strict=True):
            if m[part].time - measures[0][part].time < LOSS:
                continue  # the rest of the lap won the time back
            losses = [c for c in found[part] if c.seconds > 0]
            hits = [c.kind == kind or (kind == "late" and "The turn starts" in c.text) for c in losses]
            total += 1
            first += hits[:1] == [True]
            named += any(hits)
    print(f"{named} of {total} faults are in the report, {first} of them come first")
    assert named / total > 0.85
