"""Write the small scene that the Python and the TypeScript reader are both tested with.

Run it after a change of the file format: uv run python tests/make_golden.py
The gates are close to the real ones. The two laps are made up.
"""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

from lap3d.scene import Samples, read_scene, write_scene

GOLDEN = Path(__file__).resolve().parents[1] / "web/src/scene/golden.scene"
RATE = 120
HALF = 0.765  # m, half of the gate opening
CENTRES = np.array(
    [
        [0.58, 0.80, 3.61],
        [8.14, 2.07, 1.60],
        [8.53, -0.77, 1.61],
        [-8.70, -1.83, 4.36],
        [-8.69, -1.83, 2.19],
        [-3.90, -1.79, 1.18],
        [-4.00, 2.31, 1.62],
    ]
)
FORWARD = np.array([1, 1, -1, -1, 1, 1, -1])  # direction of flight along x
PART_TIMES = np.array([[0.5, 0.45, 1.05, 0.5, 0.375, 0.5, 0.875], [0.55, 0.45, 1.25, 0.5, 0.4, 0.6, 1.0]])
CAUSED = (0, 2, 5, 6)  # the parts where the second lap loses time, except one
CAUSE = {
    "kind": "entry",
    "text": "13.0 m/s at the gate, 14.0 m/s in the best lap",
    "time": 1.0,
    "seconds": 0.05,
}
SHIFTS = np.array([[0, 0, 0], [0, 0.3, -0.2]])  # m, from the gate centres


def gate(k):
    left = np.array([0, FORWARD[k], 0]) * HALF
    up = np.array([0, 0, HALF])
    corners = CENTRES[k] + [left + up, -left + up, -left - up, left - up]
    return {
        "number": k + 1,
        "centre": CENTRES[k].tolist(),
        "normal": [float(FORWARD[k]), 0.0, 0.0],
        "corners": corners.tolist(),
    }


def made_up_lap(k, shift=0.0):
    gate_times = np.r_[0, np.cumsum(PART_TIMES[k])]
    points = (CENTRES + SHIFTS[k] + [0, shift, 0])[[*range(7), 0]]
    tangents = np.c_[FORWARD, np.zeros((7, 2))][[*range(7), 0]] * 14.0
    way = CubicHermiteSpline(np.arange(8), points, tangents)
    n = int(np.ceil(gate_times[-1] * RATE)) + 1
    t = np.minimum(np.arange(n) / RATE, gate_times[-1])
    place = PchipInterpolator(gate_times, np.arange(8))(t)
    position = way(place)
    velocity = way(place, 1) * PchipInterpolator(gate_times, np.arange(8))(t, 1)[:, None]
    yaw = np.arctan2(velocity[:, 1], velocity[:, 0])
    rotation = Rotation.from_euler("ZYX", np.c_[yaw, np.full(n, 0.6), np.zeros(n)])
    speed = np.linalg.norm(velocity, axis=1)
    length = np.linalg.norm(np.diff(position, axis=0), axis=1).sum()
    header = {
        "flight": "00p",
        "number": k + 1,
        "start": [3.0, 10.0][k],
        "time": gate_times[-1],
        "gateTimes": gate_times.tolist(),
        "length": round(float(length), 3),
        "topSpeed": round(float(speed.max()), 3),
        "pilot": {
            "maxLoad": 3.5,
            "throttle": 0.5,
            "margin": [0.765, 0.465][k],
            "marginGate": 1,
            "stickTravel": 1.9,
        },
        "causes": [[CAUSE] if k == 1 and part in CAUSED else [] for part in range(7)],
    }
    # The sticks and the load are smooth curves without a meaning.
    wave = np.sin(t * 6 + np.arange(4)[:, None]).T
    sticks = np.c_[wave[:, :3] * [0.9, 0.4, 0.6], 0.5 + 0.5 * wave[:, 3]]
    load = 2 + 1.5 * np.cos(t * 5)
    return header, Samples(position, rotation.as_quat(scalar_first=True), speed, place, sticks, load)


def golden_scene():
    headers, laps = zip(*(made_up_lap(k) for k in range(2)), strict=True)
    # A third lap, as a line that nobody flew.
    head, line = made_up_lap(0, shift=0.15)
    other = {key: head[key] for key in ("time", "gateTimes", "length", "topSpeed")} | {
        "kind": "fastest",
        "load": 4.5,
    }
    line = replace(line, sticks=np.empty(0), load=np.empty(0))
    # The second lap again, 5 cm higher, as the camera saw it.
    head = headers[1]
    seen = {key: head[key] for key in ("time", "gateTimes", "length", "topSpeed")} | {
        "kind": "camera",
        "lap": 1,
        "ownGateTimes": [round(t + 0.002 * (k > 0), 4) for k, t in enumerate(head["gateTimes"])],
        "causes": head["causes"],
    }
    seen_line = replace(line, **{k: getattr(laps[1], k) for k in ("rotation", "speed", "place")})
    seen_line = replace(seen_line, position=laps[1].position + np.array([0, 0, 0.05]))
    best_parts = [
        {"time": float(PART_TIMES[:, p].min()), "lap": int(PART_TIMES[:, p].argmin())} for p in range(7)
    ]
    header = {
        "rate": RATE,
        "gates": [gate(k) for k in range(7)],
        "laps": list(headers),
        "best": 0,
        "others": [other, seen],
        "bestParts": best_parts,
        "madeUp": True,
    }
    return header, list(laps), [line, seen_line]


def main():
    write_scene(GOLDEN, *golden_scene())
    header, laps, others = read_scene(GOLDEN)
    # A few values as text, so that the other language does not only test itself.
    picks = [
        {
            "lap": i,
            "sample": k,
            "position": lap.position[k].round(3).tolist(),
            "rotation": lap.rotation[k].round(4).tolist(),
            "speed": round(float(lap.speed[k]), 3),
            "place": round(float(lap.place[k]), 4),
            "sticks": lap.sticks[k].round(3).tolist(),
            "load": round(float(lap.load[k]), 3),
        }
        for i, lap in enumerate(laps)
        for k in (0, 123, len(lap.place) - 1)
    ]
    other = {"samples": len(others[0].place), "last": others[0].position[-1].round(3).tolist()}
    text = {"laps": [h["samples"] for h in header["laps"]], "picks": picks, "other": other}
    GOLDEN.with_suffix(".json").write_text(json.dumps(text, indent=2) + "\n")


if __name__ == "__main__":
    main()
