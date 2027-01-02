from dataclasses import replace

import numpy as np
import pytest
from made_up import HALF, flight, lap_route, route
from made_up_faults import STRAIGHT, fly, usual

from lap3d.laps import find_laps
from lap3d.pilot import (
    GRAVITY,
    LOAD_DELAY,
    STICK_DELAY,
    Control,
    PilotError,
    edge_distance,
    measure_lap,
    measure_parts,
    read_control,
    sticks_at,
)
from lap3d.track import find_gates

CLOCK = 1000.0  # s on the recorder


def write(path, names, time, columns):
    rows = np.column_stack([np.round((CLOCK + time) * 1e6), columns])
    path.write_text(names + "\n" + "\n".join(",".join(f"{v:.6f}" for v in row) for row in rows) + "\n")
    return path


def tables(tmp_path, acceleration=(0.0, 0.0, GRAVITY)):
    """Write a stick table with a roll jump at 1 s and an IMU table, both on the clock of the recorder."""
    t = np.arange(0, 2, 0.01)
    roll = np.where(t >= 1, 2012, 1500)
    still = np.full(len(t), 1500)
    sticks = np.column_stack([roll, still, np.full(len(t), 1244), np.full(len(t), 988)] + [still] * 4)
    channels = write(tmp_path / "c.csv", "timestamp,roll,pitch,thrust,yaw,aux1,aux2,aux3,aux4", t, sticks)
    t = np.arange(0, 2, 0.002)
    motion = np.column_stack([np.tile(acceleration, (len(t), 1)), np.zeros((len(t), 3))])
    imu = write(tmp_path / "i.csv", "timestamp,accel_x,accel_y,accel_z,gyro_x,gyro_y,gyro_z", t, motion)
    return replace(flight(lap_route()), clock=CLOCK), channels, imu


def test_the_sticks_get_their_units_and_the_clock_of_the_motion_capture(tmp_path):
    control = read_control(*tables(tmp_path))
    before, after = sticks_at(control, np.array([1 - STICK_DELAY - 0.011, 1 - STICK_DELAY + 0.001]))
    np.testing.assert_allclose(before, [0, 0, -1, 0.25])
    np.testing.assert_allclose(after, [1, 0, -1, 0.25])


def test_hovering_is_one_g(tmp_path):
    control = read_control(*tables(tmp_path))
    np.testing.assert_allclose(control.load, 1, atol=1e-6)
    assert control.load_time[0] == pytest.approx(-LOAD_DELAY, abs=1e-5)


def test_a_table_with_other_columns_is_refused(tmp_path):
    f, channels, imu = tables(tmp_path)
    with pytest.raises(PilotError, match="the columns are"):
        read_control(f, imu, channels)


def test_the_distance_to_the_edge():
    gate = find_gates(flight(lap_route()))[0]
    left = np.cross([0, 0, 1], gate.normal)
    assert edge_distance(gate.centre, gate) == pytest.approx(HALF)
    assert edge_distance(gate.centre + 0.3 * left, gate) == pytest.approx(HALF - 0.3)
    assert edge_distance(gate.centre - 0.5 * left + [0, 0, 0.6], gate) == pytest.approx(HALF - 0.6)
    assert edge_distance(gate.centre + 1.0 * left, gate) == pytest.approx(HALF - 1.0)


def test_the_measures_of_a_lap():
    gates = [0, 1, 2, 3, 4, 5, 6, 0]
    f = flight(route(gates, (1 + np.arange(8) * 0.5).tolist(), offsets={3: 0.4}))
    found = find_gates(f)
    lap = find_laps(f, found)[0]
    t = np.arange(0, 6, 0.01)
    # The roll stick goes from -1 to 1 in each 0.5 s: 2 full travels per second. The load has its peak in the lap.
    roll = 2 * np.abs((t / 0.5) % 2 - 1) - 1
    sticks = np.column_stack([roll, 0 * t, 0 * t, np.full(len(t), 0.4)])
    m = measure_lap(lap, found, Control(t, sticks, t, 1 + 4 * (np.abs(t - 2) < 0.02) + 9 * (t > 5)))
    assert m.margin_gate == 4
    assert m.margin == pytest.approx(HALF - 0.4, abs=0.01)
    assert m.stick_travel == pytest.approx(2, rel=0.01)
    assert m.throttle == pytest.approx(0.4)
    assert m.max_load == pytest.approx(5)


def test_the_measures_of_the_parts():
    style = usual()
    lap, control = fly(style)
    parts = measure_parts(lap, control)
    assert sum(p.way for p in parts) == pytest.approx(lap.length, rel=1e-3)
    assert sum(p.time for p in parts) == pytest.approx(lap.time)
    turn, straight = parts[1], parts[0]
    assert turn.entry_speed == pytest.approx(11, abs=0.2)
    assert turn.lowest_speed == pytest.approx(5, abs=0.1)
    assert turn.largest_angle > 170
    # Straight on for 1.5 m, then 30 degrees of a circle with a radius of 1 m.
    assert turn.turn_way == pytest.approx(1.5 + np.pi / 6, abs=0.05)
    assert (
        lap.gate_times[1] < lap.start + turn.turn_moment < lap.start + turn.lowest_moment < lap.gate_times[2]
    )
    assert straight.way == pytest.approx(STRAIGHT, abs=0.1)
    assert np.isnan(straight.turn_way)
    assert straight.throttle == pytest.approx(0.55)
