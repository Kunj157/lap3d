"""Made-up laps with a known fault, for the test of the causes. Nothing here is a measurement.

The track goes to and fro between two ends. Parts 1, 3 and 5 are straight. Parts 2, 4, 6 and 7 are U-turns:
straight on for a while, half a circle, and back. All gate openings are as large as needed.
"""

from dataclasses import dataclass, replace

import numpy as np
from made_up import markers

from lap3d.flight import Flight
from lap3d.laps import PARTS, Lap
from lap3d.pilot import Control

TURNS = (1, 3, 5, 6)  # part indices
STRAIGHT = 8.0  # m
RADIUS = 1.0  # m
STEPS = 400  # points in a part


@dataclass(frozen=True)
class Style:
    """How a lap is flown, one value for each part."""

    entry: np.ndarray  # m/s at the gate before the part
    lowest: np.ndarray  # m/s in the middle of a turn
    straight_on: np.ndarray  # m after the gate before the turn starts
    detour: np.ndarray  # m, height of a bump after the turn, which makes the way longer
    throttle: np.ndarray  # 0 to 1. More throttle is more speed between the gates


def usual() -> Style:
    return Style(np.full(7, 11.0), np.full(7, 5.0), np.full(7, 1.5), np.full(7, 0.3), np.full(7, 0.55))


def varied(random: np.random.Generator) -> Style:
    """Return a lap that differs from the usual one, each value on its own, about as much as the real laps do."""
    u = usual()
    return Style(
        u.entry + random.normal(0, 1.3, 7),
        u.lowest + random.normal(0, 0.8, 7),
        u.straight_on + random.normal(0, 0.2, 7),
        np.abs(u.detour + random.normal(0, 0.25, 7)),
        u.throttle + random.normal(0, 0.07, 7),
    )


def with_fault(style: Style, kind: str, part: int, size: float) -> Style:
    """Return the style with one value changed for the worse in one part."""
    name = {
        "entry": "entry",
        "turn": "lowest",
        "late": "straight_on",
        "way": "detour",
        "throttle": "throttle",
    }[kind]
    values = getattr(style, name).copy()
    values[part] += size if kind in ("late", "way") else -size
    return replace(style, **{name: values})


def _part(style: Style, part: int) -> tuple[np.ndarray, np.ndarray]:
    """Return the points from the gate of the part to the next one and the speed at each point.

    The points start at 0, 0 and the part first goes along +x.
    """
    u = np.linspace(0, 1, STEPS)
    v0, v1 = style.entry[part], style.entry[(part + 1) % PARTS]
    if part in TURNS:
        a = style.straight_on[part]
        lead = np.column_stack([a * u, 0 * u, 0 * u])[:-1]
        angle = np.pi * u
        arc = np.column_stack([a + RADIUS * np.sin(angle), RADIUS * (1 - np.cos(angle)), 0 * u])[:-1]
        bump = style.detour[part] * np.sin(np.pi * u) ** 2
        back = np.column_stack([a * (1 - u), np.full(STEPS, 2 * RADIUS), bump])
        points = np.vstack([lead, arc, back])
        middle = len(lead) + len(arc) // 2
    else:
        points = np.column_stack([STRAIGHT * u, 0 * u, style.detour[part] * np.sin(np.pi * u) ** 2])
        middle = STEPS // 2
    way = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    # The throttle changes the speed before and after the middle. In the middle of a turn, the turn sets the speed.
    push = 25 * (style.throttle[part] - 0.55)  # m/s
    vm = style.lowest[part] if part in TURNS else (v0 + v1) / 2 + 2
    speed = np.interp(way, [0, way[middle], way[-1]], [v0, vm, v1])
    return points, np.maximum(speed + push * np.sin(2 * np.pi * way / way[-1]) ** 2, 1.0)


def fly(style: Style, name: str = "00p") -> tuple[Lap, Control]:
    """Return the lap in this style, as a flight of its own, and its sticks."""
    at, heading, start = np.zeros(3), 1.0, 0.0
    times, points, velocities, gate_times, throttle = [], [], [], [0.0], []
    for part in range(PARTS):
        shape, speed = _part(style, part)
        shape = at + shape * [heading, 1, 1]
        step = np.linalg.norm(np.diff(shape, axis=0), axis=1) / ((speed[1:] + speed[:-1]) / 2)
        t = start + np.r_[0, np.cumsum(step)]
        direction = np.gradient(shape, axis=0)
        direction /= np.linalg.norm(direction, axis=1)[:, None]
        last = None if part == PARTS - 1 else -1
        times.append(t[:last])
        points.append(shape[:last])
        velocities.append((direction * speed[:, None])[:last])
        throttle.append(np.full(len(t[:last]), style.throttle[part]))
        at, start = shape[-1], t[-1]
        gate_times.append(start)
        if part in TURNS:
            heading = -heading
    fine, p, v, th = np.concatenate(times), np.vstack(points), np.vstack(velocities), np.concatenate(throttle)
    time = np.arange(0, fine[-1] + 1 / 240, 1 / 120)
    n = len(time)
    position = np.column_stack([np.interp(time, fine, p[:, k]) for k in range(3)])
    velocity = np.column_stack([np.interp(time, fine, v[:, k]) for k in range(3)])
    flight = Flight(
        name=name,
        time=time,
        position=position,
        velocity=velocity,
        rotation=np.broadcast_to(np.eye(3), (n, 3, 3)).copy(),
        gyro=np.zeros((n, 3)),
        acceleration=np.zeros((n, 3)),
        sticks=np.zeros((n, 4)),
        motors=np.zeros((n, 4)),
        battery=np.zeros(n),
        markers=markers(),
        repaired=np.zeros(n, dtype=bool),
    )
    length = np.linalg.norm(np.diff(position, axis=0), axis=1).sum()
    lap = Lap(flight, 1, np.array(gate_times), float(length), float(np.linalg.norm(velocity, axis=1).max()))
    sticks = np.column_stack([np.zeros((len(fine), 3)), th])
    return lap, Control(fine, sticks, fine, np.ones(len(fine)))
