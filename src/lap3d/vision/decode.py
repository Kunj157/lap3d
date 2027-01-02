"""Turn the maps of the corner model into gates with corners."""

import numpy as np

CELL, CENTRE_SCALE = 4, 64.0  # the same values as in model.py, which needs PyTorch
LOWEST_SCORE = 0.3
SAME_GATE = 24.0  # px. Corners whose gate centres are closer than this belong to one gate


def find_corners(maps: np.ndarray, lowest: float = LOWEST_SCORE) -> np.ndarray:
    """Return the corners of one picture, [c, 6]: kind, x, y, score, centre x, centre y. The best ones come first.

    `maps` are [14, h, w] with the heat after the sigmoid. A corner is a cell that beats its 8 neighbours.
    """
    heat = maps[:4]
    padded = np.pad(heat, ((0, 0), (1, 1), (1, 1)), constant_values=-1.0)
    highest = np.max(
        [
            padded[:, 1 + dy : 1 + dy + heat.shape[1], 1 + dx : 1 + dx + heat.shape[2]]
            for dy in (-1, 0, 1)
            for dx in (-1, 0, 1)
        ],
        axis=0,
    )
    kind, y, x = np.nonzero((heat >= highest) & (heat > lowest))
    at = maps[:, y, x]  # [14, c]
    px = (x + 0.5 + at[4]) * CELL
    py = (y + 0.5 + at[5]) * CELL
    row = np.arange(len(kind))
    cx = px + at[6 + 2 * kind, row] * CENTRE_SCALE
    cy = py + at[7 + 2 * kind, row] * CENTRE_SCALE
    found = np.column_stack([kind, px, py, heat[kind, y, x], cx, cy])
    return found[np.argsort(-found[:, 3], kind="stable")]


def group(found: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Put the corners of each gate together. Returns pixels [g, 4, 2], seen [g, 4] and score [g, 4]."""
    gates: list[dict[int, np.ndarray]] = []
    for corner in found:
        kind, best, closest = int(corner[0]), None, SAME_GATE
        for gate in gates:
            if kind not in gate:
                distance = np.linalg.norm(np.mean([c[4:6] for c in gate.values()], axis=0) - corner[4:6])
                if distance < closest:
                    best, closest = gate, distance
        if best is None:
            gates.append({kind: corner})
        else:
            best[kind] = corner
    pixels, score = np.zeros((len(gates), 4, 2)), np.zeros((len(gates), 4))
    for g, gate in enumerate(gates):
        for kind, corner in gate.items():
            pixels[g, kind], score[g, kind] = corner[1:3], corner[3]
    return pixels, score > 0, score
