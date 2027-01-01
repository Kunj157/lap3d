from dataclasses import replace

import numpy as np
import pytest
from made_up import RATE, flight, lap_route
from scipy.spatial.transform import Rotation

from lap3d.compare import (
    _accumulate,
    _arc_share,
    _matched_shares,
    place_on_track,
    resample,
    time_difference,
)
from lap3d.laps import Lap, find_laps
from lap3d.track import find_gates

PARTS = [0.5, 0.45, 1.05, 0.5, 0.35, 0.48, 0.9]  # s, the parts of the reference lap
SLOW = [0.5, 0.45, 1.25, 0.5, 0.35, 0.48, 0.9]  # the same lap, 0.2 s slower in part 3
RADIUS = 4.0  # m, the circle of the smooth flight
SPEED = 2.0  # m/s, the smooth flight


def yaw(angles):
    """Return the rotations about z for the angles in rad, one for each row."""
    return Rotation.from_euler("z", angles[:, None])


def lap_of(knots):
    """Return the one lap of a flight through the knots."""
    f = flight(knots)
    (lap,) = find_laps(f, find_gates(f))
    return lap


def placed(lap, reference):
    """Return the samples of the lap, with the place measured against the reference lap."""
    samples = resample(lap.flight, lap, RATE)
    ref = resample(reference.flight, reference, RATE)
    return replace(samples, place=place_on_track(samples, lap, ref, reference, RATE))


def sample_times(samples):
    return np.arange(len(samples.place)) / RATE


def circle_lap(parts=PARTS, radius=RADIUS, speed=SPEED):
    """Return a lap of a flight that flies a circle at a constant speed, with exact position and rotation.

    The return value has the lap, the angular speed in rad/s and the radius in m.
    """
    lap = lap_of(lap_route(parts=parts))
    t = lap.flight.time
    w = speed / radius
    position = np.column_stack([radius * np.cos(w * t), radius * np.sin(w * t), np.full_like(t, 1.5)])
    velocity = np.column_stack([-radius * w * np.sin(w * t), radius * w * np.cos(w * t), np.zeros_like(t)])
    rotation = yaw(w * t + np.pi / 2).as_matrix()
    smooth = replace(lap.flight, position=position, velocity=velocity, rotation=rotation)
    return Lap(smooth, lap.number, lap.gate_times, lap.length, lap.top_speed), w, radius


def test_resample_gives_one_sample_every_step_and_ends_within_one_step():
    lap = lap_of(lap_route(parts=PARTS))
    samples = resample(lap.flight, lap, RATE)
    last = (len(samples.position) - 1) / RATE
    assert lap.time <= last < lap.time + 1 / RATE
    assert samples.place.size == 0
    assert len(samples.rotation) == len(samples.position) == len(samples.speed)


def test_resample_follows_the_position_the_rotation_and_the_speed():
    lap, w, radius = circle_lap()
    samples = resample(lap.flight, lap, RATE)
    t = lap.start + np.arange(len(samples.position)) / RATE
    np.testing.assert_allclose(samples.position[:, 0], radius * np.cos(w * t), atol=1e-6)
    np.testing.assert_allclose(samples.position[:, 1], radius * np.sin(w * t), atol=1e-6)
    np.testing.assert_allclose(samples.speed, SPEED, atol=1e-6)
    expected = yaw(w * t + np.pi / 2).as_quat(scalar_first=True)
    np.testing.assert_allclose(np.abs(np.sum(samples.rotation * expected, axis=1)), 1.0, atol=1e-6)


def test_the_rotation_never_jumps_between_samples():
    lap, _, _ = circle_lap()
    quats = resample(lap.flight, lap, RATE).rotation
    assert np.all(np.sum(quats[1:] * quats[:-1], axis=1) > 0.999)


def test_the_hermite_position_is_closer_than_the_linear_one_across_a_gap():
    lap, w, radius = circle_lap(radius=2.0, speed=10.0)
    f = lap.flight
    keep = np.r_[0, np.arange(1, len(f.time), 5)]  # one row of five is kept, a gap of 0.033 s
    gapped = replace(
        f, time=f.time[keep], position=f.position[keep], velocity=f.velocity[keep], rotation=f.rotation[keep]
    )
    samples = resample(gapped, Lap(gapped, 1, lap.gate_times, lap.length, lap.top_speed), RATE)
    t = lap.start + np.arange(len(samples.position)) / RATE
    exact = np.column_stack([radius * np.cos(w * t), radius * np.sin(w * t)])
    linear = np.column_stack([np.interp(t, gapped.time, gapped.position[:, a]) for a in (0, 1)])
    assert np.abs(samples.position[:, :2] - exact).max() < 1e-3
    assert np.abs(linear - exact).max() > 5e-3


def test_the_place_of_a_lap_against_itself_is_the_share_of_the_way():
    lap = lap_of(lap_route(parts=PARTS))
    samples = placed(lap, lap)
    assert np.all(np.diff(samples.place) > 0)
    times = sample_times(samples)
    mid = (lap.gate_times[2] + lap.gate_times[3]) / 2 - lap.start
    assert np.interp(mid, times, samples.place) == pytest.approx(2.5, abs=0.01)


def test_the_place_never_falls_and_ends_at_7():
    reference = lap_of(lap_route(parts=PARTS))
    samples = placed(lap_of(lap_route(parts=SLOW)), reference)
    assert np.all(np.diff(samples.place) > 0)
    assert samples.place[0] == 0
    assert samples.place[-1] == 7


def test_a_way_shifted_by_03_m_gives_the_right_place():
    reference = lap_of(lap_route(parts=PARTS))
    shifted = [(t, p + np.array([0.0, 0.0, 0.3])) for t, p in lap_route(parts=PARTS)]
    lap = lap_of(shifted)
    samples = placed(lap, reference)
    times = sample_times(samples)
    for k in range(7):
        mid = (lap.gate_times[k] + lap.gate_times[k + 1]) / 2 - lap.start
        assert np.interp(mid, times, samples.place) == pytest.approx(k + 0.5, abs=0.02)


def test_the_time_difference_is_zero_before_a_slow_part_then_grows_then_stays():
    reference = lap_of(lap_route(parts=PARTS))
    a = placed(reference, reference)
    slow = lap_of(lap_route(parts=SLOW))
    b = placed(slow, reference)
    places = np.linspace(0.0, 7.0, 701)
    diff = time_difference(b, slow, a, reference, places, RATE)
    inside = (places > 2.0) & (places < 3.0)
    assert np.abs(diff[places <= 2.0]).max() < 1e-3
    np.testing.assert_allclose(diff[inside], 0.2 * (places[inside] - 2.0), atol=2e-3)
    np.testing.assert_allclose(diff[places >= 3.0], 0.2, atol=2e-3)


def test_the_time_difference_at_a_gate_is_the_difference_of_the_gate_times():
    reference = lap_of(lap_route(parts=PARTS))
    lap = lap_of(lap_route(parts=SLOW))
    diff = time_difference(
        placed(lap, reference), lap, placed(reference, reference), reference, np.arange(7.0), RATE
    )
    expected = (lap.gate_times - lap.start)[:7] - (reference.gate_times - reference.start)[:7]
    np.testing.assert_allclose(diff, expected, atol=1e-9)


def test_the_time_difference_at_place_7_is_the_difference_of_the_lap_times_within_one_step():
    reference = lap_of(lap_route(parts=PARTS))
    lap = lap_of(lap_route(parts=SLOW))
    diff = time_difference(
        placed(lap, reference), lap, placed(reference, reference), reference, np.array([7.0]), RATE
    )
    assert diff[0] == pytest.approx(lap.time - reference.time, abs=1e-9)


def test_a_place_outside_0_to_7_is_refused():
    reference = lap_of(lap_route(parts=PARTS))
    samples = placed(reference, reference)
    with pytest.raises(ValueError, match="from 0 to 7"):
        time_difference(samples, reference, samples, reference, np.array([-0.1]), RATE)
    with pytest.raises(ValueError, match="from 0 to 7"):
        time_difference(samples, reference, samples, reference, np.array([7.1]), RATE)


def test_the_accumulated_cost_is_the_best_path_of_a_brute_force_search():
    rng = np.random.default_rng(3)
    cost = rng.random((5, 7))
    best = np.full((5, 7), np.inf)
    for i in range(5):
        for j in range(7):
            options = [best[i - a, j - b] for a, b in ((1, 1), (1, 0), (0, 1)) if i - a >= 0 and j - b >= 0]
            best[i, j] = cost[i, j] + (min(options) if options else 0.0)
    np.testing.assert_allclose(_accumulate(cost), best, rtol=1e-12)


def test_matching_a_path_to_itself_gives_its_own_share():
    rows = np.cumsum(np.random.default_rng(4).random((20, 3)), axis=0)
    share = _arc_share(rows)
    values, _ = _matched_shares(rows, rows, share)
    np.testing.assert_allclose(values, share, atol=1e-12)


def test_the_arc_share_of_a_straight_path_is_the_fraction_of_its_length():
    line = np.linspace([0.0, 0.0, 0.0], [3.0, 4.0, 0.0], 11)
    np.testing.assert_allclose(_arc_share(line), np.linspace(0.0, 1.0, 11), atol=1e-12)


def test_the_arc_share_of_a_path_that_does_not_move_is_even():
    still = np.zeros((4, 3))
    np.testing.assert_allclose(_arc_share(still), np.linspace(0.0, 1.0, 4))


def phase_lap(shape=None, wiggle=None):
    """Return a lap on the gate circle and its known place, as a function of the times of the samples.

    The drone is at the gate angle at each gate pass. Inside part k its angle runs as shape[k](x) of the
    part, where x runs from 0 to 1 over the part. Without a shape the angle is linear in time. The wiggle
    adds a radial offset in m, as a function of the part and of x, so that the way is longer.
    """
    lap = lap_of(lap_route(parts=PARTS))
    shape = shape or {}
    g = np.asarray(lap.gate_times)

    def at(times):
        k = np.clip(np.searchsorted(g, times, side="right") - 1, 0, len(g) - 2)
        x = (times - g[k]) / (g[k + 1] - g[k])
        progress = x.copy()
        for part, f in shape.items():
            progress[k == part] = f(x[k == part])
        return k, x, progress

    t = lap.flight.time
    k, x, progress = at(t)
    radius = RADIUS + (wiggle(k, x) if wiggle else 0.0)
    phi = (k + progress) * 2 * np.pi / 7
    position = np.column_stack([radius * np.cos(phi), radius * np.sin(phi), np.full_like(t, 1.5)])
    flight = replace(
        lap.flight,
        position=position,
        velocity=np.gradient(position, t, axis=0),
        rotation=yaw(phi + np.pi / 2).as_matrix(),
    )

    def truth(times):
        k, _, progress = at(times)
        return k + progress

    return Lap(flight, lap.number, g, lap.length, lap.top_speed), truth


def place_error(lap, truth, reference):
    """Return the largest difference in parts between the place and the known place, at the samples."""
    samples = placed(lap, reference)
    times = lap.start + sample_times(samples)
    inside = times < lap.time
    return np.abs(samples.place[inside] - truth(times[inside])).max()


def test_the_place_follows_a_lap_that_changes_its_speed_inside_a_part():
    reference, _ = phase_lap()
    lap, truth = phase_lap(shape={2: lambda x: x**2})
    assert place_error(lap, truth, reference) < 0.01


def test_the_place_follows_a_reference_that_changes_its_speed_inside_a_part():
    reference, _ = phase_lap(shape={2: lambda x: x**2})
    lap, truth = phase_lap()
    assert place_error(lap, truth, reference) < 0.01


def test_the_place_follows_a_lap_on_a_longer_and_shifted_way():
    reference, _ = phase_lap(shape={2: lambda x: x**2})
    lap, truth = phase_lap(wiggle=lambda k, x: np.where(k == 4, 0.3 * np.sin(np.pi * x), 0.0))
    assert place_error(lap, truth, reference) < 0.01
