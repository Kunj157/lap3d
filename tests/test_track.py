from dataclasses import replace

import numpy as np
import pytest
from made_up import HALF, centres, flight, lap_route, lefts, markers, normals, route

from lap3d.track import Gate, TrackError, crossings, find_gates, inside_opening, mean_gates, sort_corners


def test_the_gates_have_the_known_centres_normals_and_corners():
    gates = find_gates(flight(lap_route()))
    assert [g.number for g in gates] == list(range(1, 8))
    for k, gate in enumerate(gates):
        np.testing.assert_allclose(gate.centre, centres()[k], atol=1e-9)
        np.testing.assert_allclose(gate.normal, normals()[k], atol=1e-9)
        np.testing.assert_allclose(gate.corners, markers()[k], atol=1e-9)


def test_the_corners_are_where_the_pilot_sees_them():
    # Gate 1 stands at x = 4 and its normal is +y. A pilot who flies along +y sees west, -x, on the left.
    top_left, top_right, bottom_right, bottom_left = find_gates(flight(lap_route()))[0].corners
    np.testing.assert_allclose(top_left, [4 - HALF, 0, 1.5 + HALF], atol=1e-9)
    np.testing.assert_allclose(top_right, [4 + HALF, 0, 1.5 + HALF], atol=1e-9)
    np.testing.assert_allclose(bottom_right, [4 + HALF, 0, 1.5 - HALF], atol=1e-9)
    np.testing.assert_allclose(bottom_left, [4 - HALF, 0, 1.5 - HALF], atol=1e-9)


def test_the_corner_order_does_not_depend_on_the_marker_order():
    rng = np.random.default_rng(1)
    for k in range(7):
        shuffled = rng.permutation(markers()[k])
        sorted_corners = sort_corners(shuffled, centres()[k], normals()[k])
        np.testing.assert_allclose(sorted_corners, markers()[k], atol=1e-12)


def test_the_find_gates_result_does_not_depend_on_the_marker_order():
    rng = np.random.default_rng(2)
    base = flight(lap_route())
    shuffled = np.stack([rng.permutation(m) for m in base.markers])
    for a, b in zip(find_gates(base), find_gates(replace(base, markers=shuffled)), strict=True):
        np.testing.assert_allclose(a.corners, b.corners, atol=1e-12)


def test_the_normal_points_the_way_of_most_passes():
    backwards = flight(route([0, 6, 5, 4, 3, 2, 1, 0], [0.5 * (i + 1) for i in range(8)]))
    gates = find_gates(backwards)
    for k, gate in enumerate(gates):
        np.testing.assert_allclose(gate.normal, -normals()[k], atol=1e-9)
        top_left, top_right, bottom_right, bottom_left = gate.corners
        assert top_left[2] > bottom_left[2] and top_right[2] > bottom_right[2]


def test_a_gate_without_any_pass_is_refused():
    base = flight(lap_route())
    high = markers().copy()
    high[2] += [0.0, 0.0, 5.0]  # gate 3 is 5 m higher than the flight goes
    with pytest.raises(TrackError, match="No pass through gate 3"):
        find_gates(replace(base, markers=high))


def test_the_opening_is_the_inside_of_the_four_corners():
    gate = find_gates(flight(lap_route()))[0]
    left = lefts()[0]
    points = np.array(
        [gate.centre, gate.centre + 0.7 * left, gate.centre + (HALF + 0.01) * left, gate.centre + 0.8 * left]
    )
    np.testing.assert_array_equal(inside_opening(points, gate), [True, True, False, False])


def test_a_straight_pass_is_found_with_its_direction():
    gate = find_gates(flight(lap_route()))[2]
    forward = flight([(0.0, gate.centre - gate.normal), (1.0, gate.centre + gate.normal)])
    backward = flight([(0.0, gate.centre + gate.normal), (1.0, gate.centre - gate.normal)])
    times, points, sign = crossings(forward, gate)
    np.testing.assert_allclose(times, [0.5], atol=1e-9)
    np.testing.assert_allclose(points[0], gate.centre, atol=1e-9)
    assert sign.tolist() == [1]
    _, _, sign = crossings(backward, gate)
    assert sign.tolist() == [-1]


def test_a_crossing_outside_the_opening_is_not_found():
    gate = find_gates(flight(lap_route()))[2]
    aside = gate.centre + (HALF + 0.3) * lefts()[2]
    outside = flight([(0.0, aside - gate.normal), (1.0, aside + gate.normal)])
    times, _, _ = crossings(outside, gate)
    assert times.size == 0


def test_the_mean_gate_is_the_median_of_the_flights():
    base = find_gates(flight(lap_route()))
    flights = []
    for shift in (-0.01, 0.0, 0.02):
        moved = replace(flight(lap_route()), markers=markers() + np.array([0.0, shift, 0.0]))
        flights.append(find_gates(moved))
    for k, gate in enumerate(mean_gates(flights)):
        np.testing.assert_allclose(gate.centre, base[k].centre, atol=1e-9)
        np.testing.assert_allclose(gate.corners, base[k].corners, atol=1e-9)


def test_the_mean_gate_keeps_the_normal_of_the_first_flight():
    base = find_gates(flight(lap_route()))
    flipped = [Gate(g.number, g.centre, -g.normal, g.corners) for g in base]
    for k, gate in enumerate(mean_gates([base, flipped])):
        np.testing.assert_allclose(gate.normal, normals()[k], atol=1e-9)


def test_passes_that_go_both_ways_equally_often_are_refused():
    back_and_forth = [
        (0.0, np.array([4.0, -1.0, 1.5])),
        (1.0, np.array([4.0, 0.5, 1.5])),
        (2.0, np.array([4.0, -0.5, 1.5])),
    ]
    one_gate = replace(flight(back_and_forth), markers=markers()[:1])
    with pytest.raises(TrackError, match="go both ways equally"):
        find_gates(one_gate)
