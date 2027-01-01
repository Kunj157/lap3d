import itertools

import numpy as np
import pytest
from made_up import HALF, centres, flight, lap_route, lefts, route

from lap3d.laps import find_laps, find_passes
from lap3d.track import find_gates

PARTS_1 = [0.5, 0.45, 1.05, 0.5, 0.35, 0.48, 0.9]  # s, the parts of the first lap
PARTS_2 = [0.55, 0.45, 1.25, 0.5, 0.4, 0.6, 1.0]  # s, the parts of the second lap


def gates_of(flight_):
    return find_gates(flight_)


def test_two_laps_give_their_gate_times_and_parts():
    f = flight(lap_route(laps=2, start=1.0, parts=PARTS_1 + PARTS_2))
    laps = find_laps(f, gates_of(f))
    assert [lap.number for lap in laps] == [1, 2]
    np.testing.assert_allclose(laps[0].gate_times, 1.0 + np.r_[0, np.cumsum(PARTS_1)], atol=1e-9)
    np.testing.assert_allclose(laps[0].part_times, PARTS_1, atol=1e-9)
    assert laps[0].start == pytest.approx(1.0, abs=1e-9)
    assert laps[0].time == pytest.approx(sum(PARTS_1), abs=1e-9)
    np.testing.assert_allclose(laps[1].part_times, PARTS_2, atol=1e-9)


def test_the_next_lap_starts_with_the_last_pass_of_the_lap():
    f = flight(lap_route(laps=2, parts=PARTS_1 + PARTS_2))
    first, second = find_laps(f, gates_of(f))
    assert second.start == pytest.approx(first.gate_times[-1], abs=1e-9)


def test_a_missed_gate_does_not_count_and_the_next_lap_starts_at_gate_1():
    # Two laps. The pilot misses gate 4 in the first one: the pass is 1 m outside the opening.
    times = (1.0 + np.r_[0, np.cumsum(PARTS_1 + PARTS_1)]).tolist()
    gates = list(range(7)) * 2 + [0]
    f = flight(route(gates, times, offsets={3: 1.0}))
    passes = find_passes(f, gates_of(f))
    first_lap_passes = [p for p in passes if p.time < times[7] + 1e-9]
    assert 4 not in [p.gate for p in first_lap_passes]
    laps = find_laps(f, gates_of(f))
    assert len(laps) == 1
    assert laps[0].number == 1
    np.testing.assert_allclose(laps[0].gate_times, times[7:], atol=1e-9)


def test_a_flight_without_a_full_lap_has_no_laps():
    gates = gates_of(flight(lap_route()))
    short = flight(lap_route()[:-2])  # the flight ends after gate 6
    assert find_laps(short, gates) == []


def test_a_pass_backwards_is_not_a_pass():
    gate = gates_of(flight(lap_route()))[2]
    backwards = flight([(0.0, gate.centre + gate.normal), (1.0, gate.centre - gate.normal)])
    assert find_passes(backwards, [gate]) == []


def test_a_pass_outside_the_opening_is_not_a_pass():
    gate = gates_of(flight(lap_route()))[2]
    aside = gate.centre + (HALF + 0.2) * lefts()[2]
    outside = flight([(0.0, aside - gate.normal), (1.0, aside + gate.normal)])
    assert find_passes(outside, [gate]) == []


def test_the_passes_come_in_the_order_of_time_and_have_a_position():
    f = flight(lap_route())
    passes = find_passes(f, gates_of(f))
    assert [p.gate for p in passes] == [1, 2, 3, 4, 5, 6, 7, 1]
    assert all(a.time < b.time for a, b in itertools.pairwise(passes))
    np.testing.assert_allclose(passes[1].position, centres()[1], atol=1e-9)


def test_the_length_and_top_speed_are_the_chords_between_the_gates():
    parts = [0.5] * 7
    f = flight(lap_route(parts=parts))
    (lap,) = find_laps(f, gates_of(f))
    c = centres()
    chords = np.linalg.norm(np.roll(c, -1, axis=0) - c, axis=1)
    assert lap.length == pytest.approx(chords.sum(), abs=1e-9)
    assert lap.top_speed == pytest.approx(chords.max() / 0.5, abs=1e-9)
