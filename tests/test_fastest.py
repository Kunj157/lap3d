"""Test the model of the fastest lap where the answer is known."""

import numpy as np
import pytest
from make_golden import golden_scene

pytest.importorskip("casadi")

from scipy.interpolate import CubicHermiteSpline

from lap3d import fastest
from lap3d.fastest import (
    DOWN,
    GRAVITY,
    FastestError,
    Limits,
    Way,
    closest_to_frames,
    gate_frame,
    point_time,
    solve,
)
from lap3d.flight import Flight
from lap3d.laps import Lap

NODES = 12  # fewer than in the package, for a fast test
GATES = np.array([gate["corners"] for gate in golden_scene()[0]["gates"]])


@pytest.fixture(autouse=True)
def coarse(monkeypatch):
    monkeypatch.setattr(fastest, "NODES", NODES)
    monkeypatch.setattr(fastest, "LOOSE", 3)


def circle(radius: float, speed: float) -> Way:
    """One level round at a constant speed. The thrust carries the drone and bends its way."""
    angle = np.linspace(0, 2 * np.pi, 7 * NODES + 1)
    out = np.column_stack([np.cos(angle), np.sin(angle), np.zeros(len(angle))])
    along = np.column_stack([-np.sin(angle), np.cos(angle), np.zeros(len(angle))])
    force = -out * speed**2 / radius - DOWN
    thrust = np.linalg.norm(force, axis=1)
    return Way(
        radius * out + [0, 0, 2],
        speed * along,
        force / thrust[:, None],
        thrust,
        np.full(7, 2 * np.pi * radius / speed / 7),
    )


def start_lap() -> Way:
    """A soft line through the centres of the golden gates, far slower than the limits."""
    normals = np.array([gate["normal"] for gate in golden_scene()[0]["gates"]])
    knots = np.arange(8)
    line = CubicHermiteSpline(knots, GATES.mean(axis=1)[knots % 7], normals[knots % 7] * 7)
    at = np.linspace(0, 7, 7 * NODES + 1)
    part = np.full(7, 1.0)
    force = line(at, 2) - DOWN + 0.6 * line(at, 1)
    thrust = np.linalg.norm(force, axis=1)
    return Way(line(at), line(at, 1), force / thrust[:, None], thrust, part)


def test_a_circle_takes_the_time_of_the_formula():
    """With the thrust that a level circle needs at 10 m/s, the model cannot fly it faster than 10 m/s."""
    way = circle(4.0, 10.0)
    limits = Limits(thrust=float(way.thrust[0]) / GRAVITY, drag=0.0)
    play = 0.02
    fast = solve(way, GATES, limits, tube=play)
    assert fast.time == pytest.approx(2 * np.pi * 4.0 / 10.0, rel=0.01)


def circle_lap(radius: float, speed: float) -> Lap:
    time = np.linspace(0, 2 * np.pi * radius / speed + 1, 1500)
    angle = time * speed / radius
    out = np.column_stack([np.cos(angle), np.sin(angle), np.zeros(len(angle))])
    along = np.column_stack([-np.sin(angle), np.cos(angle), np.zeros(len(angle))])
    turns = np.repeat(np.eye(3)[None], len(time), axis=0)
    none = np.zeros((len(time), 4))
    flight = Flight(
        "made-up",
        time,
        radius * out,
        speed * along,
        turns,
        none[:, :3],
        none[:, :3],
        none,
        none,
        none[:, 0],
        GATES,
        np.zeros(len(time), bool),
    )
    return Lap(flight, 2, 0.5 + np.linspace(0, 2 * np.pi * radius / speed, 8), 2 * np.pi * radius, speed)


def test_a_point_on_a_circle_takes_the_time_of_the_formula():
    """Across the way, the thrust carries and bends. Along the way, it beats the drag."""
    lap, drag = circle_lap(4.0, 10.0), 0.6
    thrust = np.linalg.norm([10.0**2 / 4.0, GRAVITY, drag * 10.0]) / GRAVITY
    assert point_time(lap, thrust, drag) == pytest.approx(lap.time, rel=0.01)
    assert point_time(lap, thrust * 0.9, drag) > lap.time * 1.03


def test_the_fastest_lap_keeps_all_limits():
    limits = Limits(thrust=4.0)
    way = solve(start_lap(), GATES, limits)
    assert (
        2.5 < way.time < 5.5
    )  # real laps on almost the same gates take 4.15 to 5.3 s with about this thrust
    assert way.thrust.max() <= 4.0 * GRAVITY * 1.001
    assert (
        closest_to_frames(way, GATES) > limits.clearance - 0.05
    )  # 12 steps per part are coarse, the package has 22
    # The thrust direction does not turn faster than the real drone.
    angle = np.arccos(np.clip((way.up[1:] * way.up[:-1]).sum(axis=1), -1, 1))
    assert (angle / np.diff(way.times)).max() <= limits.turn_rate * 1.02
    # The motion agrees with the forces.
    force = way.thrust[:, None] * way.up + DOWN - limits.drag * way.velocity
    gained = np.trapezoid(force, way.times, axis=0)
    assert gained == pytest.approx(way.velocity[-1] - way.velocity[0], abs=0.05)
    # Each gate is passed at its time, from the right side.
    for k, gate in enumerate(golden_scene()[0]["gates"]):
        at = way.position[k * NODES] - gate["centre"]
        assert at @ gate["normal"] == pytest.approx(0, abs=1e-3)
        assert way.velocity[k * NODES] @ gate["normal"] > 0
    # More thrust makes it faster.
    assert solve(way, GATES, Limits(thrust=5.0)).time < way.time


def test_the_shorter_edge_of_an_opening_counts():
    gate = np.array([[0, 0.75, 1.5], [0, -0.75, 1.5], [0, -0.7, 0], [0, 0.7, 0.04]])
    _, _, wide, high = gate_frame(gate)
    assert wide == pytest.approx(0.7, abs=1e-3)
    assert high == pytest.approx(0.73, abs=2e-3)


def test_a_line_without_an_answer_is_an_error():
    with pytest.raises(FastestError, match="no solution"):
        solve(circle(4.0, 10.0), GATES, Limits(thrust=1.2, drag=0.0), tube=0.01, steps=40)
