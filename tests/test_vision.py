"""Test the vision part with a made-up flight, where the truth is known."""

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from lap3d.laps import Lap
from lap3d.vision.camera import HEIGHT, RACE_CAMERA, WIDTH, from_vector, to_vector
from lap3d.vision.corners import Corners, read, read_labels, save
from lap3d.vision.decode import find_corners, group
from lap3d.vision.fly import Seen, camera_lines
from lap3d.vision.pose import (
    GRAVITY,
    Motion,
    PoseError,
    corner_order,
    find_start,
    fit_pose,
    see_gates,
    solve_plane,
    track,
)

GATE = np.array([[0, 0.75, 0.75], [0, -0.75, 0.75], [0, -0.75, -0.75], [0, 0.75, -0.75]])
REST = 1.0  # s, the drone stands still


def made_up_gates() -> np.ndarray:
    """Seven gates around a hall of 20 x 10 m."""
    places = [(-5, 2, 1.5), (0, 3, 2), (6, 2, 1.4), (8, -1, 1.6), (4, -3, 2.2), (-1, -3, 1.3), (-7, -2, 1.7)]
    turns = [0, 10, -40, -100, 170, 190, 120]
    return np.array(
        [
            GATE @ Rotation.from_euler("z", a, degrees=True).as_matrix().T + p
            for p, a in zip(places, turns, strict=True)
        ]
    )


def true_pose(time: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """A start from a ramp on the floor and then laps. The nose follows the flight direction, with some roll and pitch."""
    t = np.maximum(np.asarray(time, dtype=float) - REST, 0)
    ease = t**4 / (t**4 + 4)  # a soft start
    angle = 0.9 * t * ease
    position = np.column_stack(
        [-8 * np.cos(angle), 4 * np.sin(angle), 0.1 + ease * (1.5 + 0.4 * np.sin(1.3 * t))]
    )
    yaw = 0.55 + 0.6 * ease - angle * ease  # at the start it looks at the first gate
    lean = np.column_stack([yaw, 0.26 + 0.3 * ease * np.sin(t), 0.5 * ease * np.sin(0.9 * t)])
    return position, Rotation.from_euler("ZYX", lean).as_matrix()


def made_up_flight(seed: int = 0, end: float = 8.0, noise: float = 2.0) -> tuple[Corners, Motion]:
    random = np.random.default_rng(seed)
    time, h = np.arange(-0.02, end, 0.002), 1e-3
    p0, p1, p2 = (true_pose(time + d)[0] for d in (-h, 0, h))
    r0, r1, r2 = (true_pose(time + d)[1] for d in (-h, 0, h))
    load = np.einsum("nji,nj->ni", r1, (p0 - 2 * p1 + p2) / h**2 - GRAVITY)
    gyro = (Rotation.from_matrix(r0).inv() * Rotation.from_matrix(r2)).as_rotvec() / (2 * h)
    gates, pictures, rows = made_up_gates(), np.arange(0, end - 0.05, 1 / 60), []
    for k, (p, r) in enumerate(zip(*true_pose(pictures), strict=True)):
        pixels = see_gates(RACE_CAMERA, gates, p, r)
        inside = ((pixels > 0) & (pixels < [WIDTH, HEIGHT])).all(axis=2)
        rows += [
            (k, pixels[g] + random.normal(0, noise, (4, 2)), inside[g]) for g in range(7) if inside[g].any()
        ]
    corners = Corners(
        pictures + RACE_CAMERA.delay,
        np.array([r[0] for r in rows]),
        np.nan_to_num(np.array([r[1] for r in rows])),
        np.array([r[2] for r in rows]),
    )
    wobble = random.normal(0, 1, (2, len(time), 3))
    return corners, Motion(time, gyro + 0.05 * wobble[0] + 0.01, load + 0.5 * wobble[1] + 0.1)


def test_rays_and_pixels_are_inverse():
    pixels = np.random.default_rng(0).uniform([0, 0], [WIDTH, HEIGHT], (200, 2))
    assert RACE_CAMERA.project(RACE_CAMERA.rays(pixels)) == pytest.approx(pixels, abs=0.05)
    assert np.isnan(RACE_CAMERA.project(np.array([0.0, 0.0, -1.0]))).all()


def test_camera_looks_forward_and_up():
    forward, _, up = RACE_CAMERA.rotation[:, 2]
    assert np.degrees(np.arctan2(up, forward)) == pytest.approx(51.6, abs=2)
    assert to_vector(from_vector(to_vector(RACE_CAMERA))) == pytest.approx(to_vector(RACE_CAMERA))


def test_one_gate_gives_the_pose():
    gate = made_up_gates()[2]
    position, rotation = np.array([1.0, 1.0, 1.0]), Rotation.from_euler("ZYX", [0.2, 0.5, -0.3]).as_matrix()
    rays = RACE_CAMERA.rays(RACE_CAMERA.see(gate, position, rotation))
    eye, axes = solve_plane(rays, gate)
    assert eye == pytest.approx(position + rotation @ RACE_CAMERA.position, abs=0.01)
    assert axes == pytest.approx(rotation @ RACE_CAMERA.rotation, abs=0.01)


def test_a_wrong_corner_pulls_only_a_little():
    gates = made_up_gates()
    position, rotation = np.array([-8.0, 0.0, 1.0]), Rotation.from_euler("ZYX", [0.5, 0.5, 0.1]).as_matrix()
    points = gates[:2].reshape(-1, 3)
    pixels = RACE_CAMERA.see(points, position, rotation)
    pixels[3] += [80, -50]
    near = np.array([-7.6, -0.3, 1.3]), rotation @ Rotation.from_rotvec([0.05, -0.1, 0.1]).as_matrix()
    found, _ = fit_pose(RACE_CAMERA, points, pixels, *near)
    assert found == pytest.approx(position, abs=0.08)


def test_left_and_right_change_sides_behind_a_gate():
    gate = made_up_gates()[:1]
    assert corner_order(gate, np.array([-9.0, 2.0, 1.5])).tolist() == [[0, 1, 2, 3]]
    assert corner_order(gate, np.array([9.0, 2.0, 1.5])).tolist() == [[1, 0, 3, 2]]


def test_the_path_comes_back_from_corners_and_imu():
    corners, motion = made_up_flight()
    gates = made_up_gates()
    position, _ = find_start(RACE_CAMERA, gates, corners, motion)
    assert np.linalg.norm(position - true_pose(np.zeros(1))[0][0]) < 0.3
    path = track(RACE_CAMERA, gates, corners, motion)
    p, r = true_pose(path.time)
    error = np.linalg.norm(path.position - p, axis=1)
    turn = np.degrees((Rotation.from_matrix(path.rotation) * Rotation.from_matrix(r).inv()).magnitude())
    assert np.median(error) < 0.04
    assert error.max() < 0.25
    assert np.median(turn) < 1.0
    live = np.linalg.norm(path.live.position - p, axis=1)
    assert np.median(error) < np.median(live) < 0.1


def test_each_lap_gets_its_own_camera_line():
    def lap(number: int, start: float, part: float = 0.5) -> Lap:
        return Lap(None, number, start + part * np.arange(8), 50.0, 20.0)

    real = [lap(1, 2.0), lap(2, 5.5), lap(3, 9.0)]
    seen = Seen(None, [lap(1, 2.01, 0.501), lap(2, 9.02)], None)  # the camera lost the second lap
    lines = camera_lines(real, seen)
    assert [(k, line.number, own.number) for k, line, own in lines] == [(0, 1, 1), (2, 3, 2)]
    assert lines[0][1].gate_times == pytest.approx(real[0].gate_times)
    assert lines[0][2].time == pytest.approx(3.507)


def test_wrong_corners_do_not_move_the_path():
    corners, motion = made_up_flight(seed=1)
    random = np.random.default_rng(1)
    wrong = random.random(corners.seen.shape) < 0.05
    corners.pixels[wrong] = random.uniform([0, 0], [WIDTH, HEIGHT], (int(wrong.sum()), 2))
    path = track(RACE_CAMERA, made_up_gates(), corners, motion)
    error = np.linalg.norm(path.position - true_pose(path.time)[0], axis=1)
    assert np.median(error) < 0.05


def test_no_gate_is_a_clear_error():
    corners, motion = made_up_flight(end=2.0)
    corners.seen[:] = False
    with pytest.raises(PoseError, match="no whole gate"):
        find_start(RACE_CAMERA, made_up_gates(), corners, motion)


def test_maps_become_gates():
    """Two gates close to each other, one of them with a corner outside of the picture."""
    want = {(0, 0): (100.3, 80.9), (0, 1): (160.0, 82.0), (0, 2): (158.0, 140.0), (0, 3): (99.0, 138.2)}
    want |= {(1, 0): (130.0, 100.0), (1, 1): (200.5, 101.0), (1, 2): (199.0, 170.0)}
    centres = {0: np.array([129.0, 110.0]), 1: np.array([165.0, 136.0])}
    maps = np.zeros((14, 60, 80), np.float32)
    for (gate, kind), (x, y) in want.items():
        column, row = int(x / 4), int(y / 4)
        maps[kind, row, column] = 0.9
        maps[kind, row, column + 1] = 0.6  # a neighbour that is not a corner of its own
        maps[4:6, row, column] = x / 4 - column - 0.5, y / 4 - row - 0.5
        maps[6 + 2 * kind : 8 + 2 * kind, row, column] = (centres[gate] - [x, y]) / 64
    pixels, seen, score = group(find_corners(maps))
    assert sorted(seen.sum(axis=1).tolist()) == [3, 4]
    first = int(np.argmax(seen.sum(axis=1)))
    assert pixels[first] == pytest.approx(np.array([want[0, k] for k in range(4)]), abs=0.01)
    assert score[first] == pytest.approx(0.9)


def test_corner_files(tmp_path):
    label = "0 0.5 0.5 0.2 0.2 0.4 0.4 2 0.6 0.4 2 0.6 0.6 2 0.0 0.0 0\n"
    (tmp_path / "00000_1000000.txt").write_text(label)
    (tmp_path / "00001_1008000.txt").write_text("")
    corners = read_labels(tmp_path)
    assert corners.picture_time == pytest.approx([1.0, 1.008])
    assert corners.pixels[0, 1] == pytest.approx([384, 192])
    assert corners.seen.tolist() == [[True, True, True, False]]
    assert len(corners.of(1)[0]) == 0
    save(tmp_path / "corners.npz", corners)
    again = read(tmp_path / "corners.npz")
    assert again.pixels == pytest.approx(corners.pixels, abs=1 / 32)
    assert again.picture_time == pytest.approx(corners.picture_time)
    with pytest.raises(FileNotFoundError):
        read_labels(tmp_path / "empty")
