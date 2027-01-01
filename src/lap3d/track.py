"""Find the gates of the track in the marker positions of a flight. docs/contract.md has the corner order."""

from dataclasses import dataclass

import numpy as np

from lap3d.flight import Flight

UP = np.array([0.0, 0.0, 1.0])  # hall z axis, points up


class TrackError(Exception):
    pass


@dataclass(frozen=True, eq=False)
class Gate:
    """One gate. The normal points the way of flight, and the corners go top left, top right, bottom right, bottom left."""

    number: int  # 1 to 7
    centre: np.ndarray  # [3] m
    normal: np.ndarray  # [3] unit vector
    corners: np.ndarray  # [4, 3] m, the inner corners of the opening


def find_gates(flight: Flight) -> list[Gate]:
    """Return the gates of a flight. Each normal points the way of most passes through the gate."""
    gates = []
    for number, markers in enumerate(flight.markers, start=1):
        centre = markers.mean(axis=0)
        normal = np.linalg.svd(markers - centre)[2][2]
        trial = Gate(number, centre, normal, sort_corners(markers, centre, normal))
        _, _, signs = crossings(flight, trial)
        if signs.size == 0:
            raise TrackError(f"No pass through gate {number} in flight {flight.name}")
        if signs.sum() == 0:
            raise TrackError(f"The passes through gate {number} in flight {flight.name} go both ways equally")
        if signs.sum() < 0:
            normal = -normal
        gates.append(Gate(number, centre, normal, sort_corners(markers, centre, normal)))
    return gates


def sort_corners(markers: np.ndarray, centre: np.ndarray, normal: np.ndarray) -> np.ndarray:
    """Return the corners of a gate in the order that the arriving pilot sees them, whatever the input order.

    The angle of each corner is measured in the plane of the gate from its left axis. The corners lie at
    45, 135, 225 and 315 degrees, so the cut at 0 degrees is far from all of them.
    """
    left = np.cross(UP, normal)
    left /= np.linalg.norm(left)
    up = UP - (UP @ normal) * normal
    up /= np.linalg.norm(up)
    rel = markers - centre
    angle = np.arctan2(rel @ up, rel @ left) % (2 * np.pi)
    return markers[np.argsort(angle)]


def crossings(flight: Flight, gate: Gate) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the time, the point and the direction (+1 along the normal, -1 against it) of each crossing.

    A crossing counts only when its point lies inside the opening. Times and points come from linear
    interpolation between the two rows.
    """
    dist = (flight.position - gate.centre) @ gate.normal
    before, after = dist[:-1], dist[1:]
    rising = (before < 0) & (after >= 0)
    falling = (before >= 0) & (after < 0)
    rows = np.flatnonzero(rising | falling)
    frac = -before[rows] / (after[rows] - before[rows])
    time = flight.time[rows] + frac * (flight.time[rows + 1] - flight.time[rows])
    point = flight.position[rows] + frac[:, None] * (flight.position[rows + 1] - flight.position[rows])
    inside = inside_opening(point, gate)
    sign = np.where(rising[rows], 1, -1)
    return time[inside], point[inside], sign[inside]


def inside_opening(points: np.ndarray, gate: Gate) -> np.ndarray:
    """Return True for each point in the plane of the gate that lies inside the four corners."""
    edges = np.roll(gate.corners, -1, axis=0) - gate.corners
    rel = points[:, None, :] - gate.corners[None, :, :]
    side = np.cross(edges[None, :, :], rel) @ gate.normal
    return np.all(side > 0, axis=1) | np.all(side < 0, axis=1)


def mean_gates(flights: list[list[Gate]]) -> list[Gate]:
    """Return the median gate over several flights. Each flight uses the normal of the first flight."""
    result = []
    for same_gate in zip(*flights, strict=True):
        reference = same_gate[0].normal
        normals = np.array([g.normal * np.sign(g.normal @ reference) for g in same_gate])
        normal = np.median(normals, axis=0)
        normal /= np.linalg.norm(normal)
        centre = np.median([g.centre for g in same_gate], axis=0)
        corners = np.median([sort_corners(g.corners, g.centre, normal) for g in same_gate], axis=0)
        result.append(Gate(same_gate[0].number, centre, normal, corners))
    return result
