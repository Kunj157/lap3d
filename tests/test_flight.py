import numpy as np
import pytest
from made_up import write_table
from scipy.spatial.transform import Rotation

from lap3d.flight import FlightError, read_flight, repair_spikes

NAME = "flight-16p-trackRATM_cam_ts_sync.csv"
ROTATION = Rotation.from_euler("zyx", [0.3, -0.2, 0.1]).as_matrix()


def known_columns():
    """Return a table of 3 rows with values that are easy to find again."""
    columns = {
        "elapsed_time": [5.0, 5.01, 5.03],
        "drone_x": [1.0, 1.1, 1.2],
        "drone_y": [-2.0, -2.1, -2.2],
        "drone_z": [0.5, 0.6, 0.7],
        "drone_velocity_linear_x": [0.1, 0.2, 0.3],
        "gyro_y": [0.4, 0.5, 0.6],
        "accel_z": [9.8, 9.9, 10.0],
        "channels_roll": [1500, 1501, 1502],
        "thrust[3]": [1400, 1410, 1420],
        "vbat": [24.9, 24.8, 24.7],
        "gate6_marker2_x": [9.0, 0.5, 0.6],  # one far off row, the median is 0.6
    }
    # The table stores the rotation column by column.
    stored = np.tile(ROTATION.T.ravel(), (3, 1))
    for i in range(9):
        columns[f"drone_rot[{i}]"] = stored[:, i]
    return columns


def without_column(path, name):
    """Remove one column from the table on disk."""
    lines = path.read_text().splitlines()
    drop = lines[0].split(",").index(name)
    kept = [",".join(v for i, v in enumerate(line.split(",")) if i != drop) for line in lines]
    path.write_text("\n".join(kept) + "\n")


def set_cell(path, row, name, value):
    """Replace one value of a data row on disk. Row 1 is the first row after the header."""
    lines = path.read_text().splitlines()
    cells = lines[row].split(",")
    cells[lines[0].split(",").index(name)] = value
    lines[row] = ",".join(cells)
    path.write_text("\n".join(lines) + "\n")


def test_the_values_keep_their_units_and_axes(tmp_path):
    path = tmp_path / NAME
    columns = known_columns()
    write_table(path, columns)
    flight = read_flight(path)
    assert flight.name == "16p"
    np.testing.assert_allclose(flight.time, [0.0, 0.01, 0.03])
    np.testing.assert_allclose(flight.position[:, 0], columns["drone_x"])
    np.testing.assert_allclose(flight.position[:, 2], columns["drone_z"])
    np.testing.assert_allclose(flight.velocity[:, 0], columns["drone_velocity_linear_x"])
    np.testing.assert_allclose(flight.gyro[:, 1], columns["gyro_y"])
    np.testing.assert_allclose(flight.acceleration[:, 2], columns["accel_z"])
    np.testing.assert_allclose(flight.sticks[:, 0], columns["channels_roll"])
    np.testing.assert_allclose(flight.motors[:, 3], columns["thrust[3]"])
    np.testing.assert_allclose(flight.battery, columns["vbat"])
    assert flight.position.shape == (3, 3)
    assert flight.rotation.shape == (3, 3, 3)
    assert flight.markers.shape == (7, 4, 3)


def test_the_rotation_is_the_matrix_and_not_its_transpose(tmp_path):
    path = tmp_path / NAME
    write_table(path, known_columns())
    flight = read_flight(path)
    np.testing.assert_allclose(flight.rotation[0], ROTATION, atol=1e-12)
    np.testing.assert_allclose(flight.rotation[2], ROTATION, atol=1e-12)


def test_the_marker_is_the_median_over_the_flight(tmp_path):
    path = tmp_path / NAME
    write_table(path, known_columns())
    flight = read_flight(path)
    assert flight.markers[5, 1, 0] == pytest.approx(0.6)


def test_a_missing_column_is_named(tmp_path):
    path = tmp_path / NAME
    write_table(path, known_columns())
    without_column(path, "vbat")
    with pytest.raises(FlightError, match="the column vbat is missing"):
        read_flight(path)


def test_a_drone_position_that_is_not_a_number_is_named(tmp_path):
    path = tmp_path / NAME
    write_table(path, known_columns())
    set_cell(path, 2, "drone_y", "abc")
    with pytest.raises(FlightError, match="drone position drone_y in row 2 is not a number"):
        read_flight(path)


def test_times_that_do_not_rise_are_refused(tmp_path):
    path = tmp_path / NAME
    columns = known_columns()
    columns["elapsed_time"] = [5.0, 5.0, 5.03]
    write_table(path, columns)
    with pytest.raises(FlightError, match="do not rise"):
        read_flight(path)


def test_the_name_is_the_file_stem_when_the_file_has_no_flight_name(tmp_path):
    path = tmp_path / "table.csv"
    write_table(path, known_columns())
    assert read_flight(path).name == "table"


def test_an_empty_marker_cell_is_left_out_of_the_median(tmp_path):
    path = tmp_path / NAME
    write_table(path, known_columns())
    set_cell(path, 1, "gate6_marker2_x", "")  # the first row: the median of 0.5 and 0.6
    assert read_flight(path).markers[5, 1, 0] == pytest.approx(0.55)


def test_a_marker_without_any_value_is_refused(tmp_path):
    path = tmp_path / NAME
    write_table(path, known_columns())
    for row in (1, 2, 3):
        set_cell(path, row, "gate6_marker2_x", "")
    with pytest.raises(FlightError, match="gate 6 marker 2 has no value in any row"):
        read_flight(path)


def test_a_value_that_is_not_finite_in_a_used_column_is_refused(tmp_path):
    path = tmp_path / NAME
    write_table(path, known_columns())
    set_cell(path, 2, "gyro_y", "nan")
    with pytest.raises(FlightError, match="column gyro_y in row 2 is not a finite number"):
        read_flight(path)


def test_a_made_up_rotation_spike_is_replaced_by_the_midpoint_of_its_neighbours():
    time = np.arange(10) * 0.009  # 9 ms per row, as the camera fault
    rotation = np.tile(np.eye(3), (10, 1, 1))
    rotation[5] = Rotation.from_euler(
        "z", 30, degrees=True
    ).as_matrix()  # 30 deg away, and back in the next row
    fixed, mask = repair_spikes(time, rotation)
    assert mask.tolist() == [False] * 5 + [True] + [False] * 4
    np.testing.assert_allclose(fixed[5], np.eye(3), atol=1e-12)
    np.testing.assert_allclose(fixed[4], np.eye(3), atol=1e-12)


def test_a_real_fast_turn_is_not_touched():
    time = np.arange(60) / 120  # 1000 deg/s, which is above the real turns but below the spikes
    rotation = Rotation.from_euler("z", (1000 * time)[:, None], degrees=True).as_matrix()
    fixed, mask = repair_spikes(time, rotation)
    assert not mask.any()
    np.testing.assert_allclose(fixed, rotation, atol=1e-12)


def test_a_long_gap_with_a_large_turn_is_not_touched():
    time = np.arange(20) * 0.03  # a gap of 30 ms, 20 deg per row: 667 deg/s
    rotation = Rotation.from_euler("z", (20 * np.arange(20))[:, None], degrees=True).as_matrix()
    _, mask = repair_spikes(time, rotation)
    assert not mask.any()
