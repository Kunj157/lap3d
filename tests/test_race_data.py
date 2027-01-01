"""The golden values of the real race tables. The tests skip when data/ has no tables, as in the CI."""

import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from made_up import RATE

from lap3d import source
from lap3d.compare import place_on_track, resample, time_at_place, time_difference
from lap3d.flight import read_flight
from lap3d.laps import find_laps
from lap3d.track import find_gates

HUMAN = [f"{n}p" for n in range(13, 19)]
AUTONOMOUS = [f"{n}a" for n in range(13, 19)]
HUMAN_LAPS = [8, 8, 6, 6, 7, 8]  # full laps of 13p to 18p
TIME_TOLERANCE = 0.01  # s, the golden times are rounded to 1 ms and the laps are measured again
LENGTH_TOLERANCE = 1.0  # m


def table_path(flight: str) -> Path:
    path = source.DATA / Path(source.member(flight, "cam_ts_sync")[1]).name
    if not path.exists():
        pytest.skip(f"{path} is not there. Run: uv run python -m lap3d.source")
    return path


@pytest.fixture(scope="module")
def laps():
    found = {}
    for name in HUMAN + AUTONOMOUS:
        flight = read_flight(table_path(name))
        found[name] = (flight, find_laps(flight, find_gates(flight)))
    return found


def all_laps(laps, names):
    return [(name, lap) for name in names for lap in laps[name][1]]


def test_the_flights_have_the_golden_number_of_laps(laps):
    assert [len(laps[name][1]) for name in HUMAN] == HUMAN_LAPS
    assert [len(laps[name][1]) for name in AUTONOMOUS] == [2] * 6


def test_the_best_human_lap_is_16p_lap_4(laps):
    name, lap = min(all_laps(laps, HUMAN), key=lambda item: item[1].time)
    assert (name, lap.number) == ("16p", 4)
    assert lap.time == pytest.approx(4.154, abs=TIME_TOLERANCE)


def test_the_median_human_lap(laps):
    laps_found = [lap for _, lap in all_laps(laps, HUMAN)]
    assert np.median([lap.time for lap in laps_found]) == pytest.approx(4.679, abs=TIME_TOLERANCE)
    assert np.median([lap.length for lap in laps_found]) == pytest.approx(51.0, abs=LENGTH_TOLERANCE)


def test_the_best_parts_and_their_sum(laps):
    parts = np.array([lap.part_times for _, lap in all_laps(laps, HUMAN)])
    assert parts.min(axis=0).sum() == pytest.approx(3.885, abs=TIME_TOLERANCE)
    best_lap = laps["16p"][1][3]
    golden = [0.470, 0.448, 1.046, 0.463, 0.350, 0.478, 0.899]
    np.testing.assert_allclose(best_lap.part_times, golden, atol=TIME_TOLERANCE)


def test_the_autonomous_laps(laps):
    found = [lap for _, lap in all_laps(laps, AUTONOMOUS)]
    assert min(lap.time for lap in found) == pytest.approx(6.283, abs=TIME_TOLERANCE)
    assert np.median([lap.time for lap in found]) == pytest.approx(6.319, abs=TIME_TOLERANCE)
    assert np.median([lap.length for lap in found]) == pytest.approx(67.0, abs=LENGTH_TOLERANCE)


def test_a_table_is_read_in_well_under_a_second():
    path = table_path("16p")
    start = time.perf_counter()
    read_flight(path)
    assert time.perf_counter() - start < 1.0


def test_every_human_lap_is_placed_with_exact_gates_and_no_fall(laps):
    _, best = min(all_laps(laps, HUMAN), key=lambda item: item[1].time)
    reference = resample(best.flight, best, RATE)
    reference = replace(reference, place=place_on_track(reference, best, reference, best, RATE))
    for name, lap in all_laps(laps, HUMAN):
        samples = resample(lap.flight, lap, RATE)
        samples = replace(samples, place=place_on_track(samples, lap, reference, best, RATE))
        times = np.arange(len(samples.place)) / RATE
        inside = times < lap.time
        assert np.all(np.diff(samples.place[inside]) > 0), f"{name} lap {lap.number}: the place falls"
        at_gates = time_at_place(samples, lap, np.arange(7.0), RATE)
        np.testing.assert_allclose(at_gates, lap.gate_times[:7] - lap.start, atol=1e-12)
        grid = time_at_place(samples, lap, np.linspace(0.0, 7.0, 7001), RATE)
        assert np.all(np.diff(grid) >= 0), f"{name} lap {lap.number}: the time at a place falls"
        end_diff = time_difference(samples, lap, reference, best, np.array([7.0]), RATE)[0]
        assert end_diff == pytest.approx(lap.time - best.time, abs=1e-9)


def test_the_only_camera_spike_is_in_17p_at_20_77_s(laps):
    repaired = {name: np.flatnonzero(flight.repaired) for name, (flight, _) in laps.items()}
    assert {name: len(rows) for name, rows in repaired.items() if len(rows)} == {"17p": 1}
    (row,) = repaired["17p"]
    assert laps["17p"][0].time[row] == pytest.approx(20.77, abs=0.01)
