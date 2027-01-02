"""Make race.scene for the web page from the flight tables.

uv run python -m lap3d.build            write web/public/race.scene and print the key numbers
uv run python -m lap3d.build --numbers  print the key numbers only
"""

import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np

from .causes import LOSS, Cause, explain, find_slopes, unseen_errors
from .compare import place_on_track, resample
from .fastest import as_lap, effort, fastest_lap
from .flight import read_flight
from .laps import Lap, find_laps
from .pilot import (
    Control,
    LapMeasures,
    PartMeasures,
    load_at,
    measure_lap,
    measure_parts,
    read_control,
    sticks_at,
)
from .scene import Samples, write_scene
from .source import RACE_FLIGHTS, fetch
from .track import Gate, find_gates, mean_gates
from .vision.fly import camera_lines, compare, corners_file, see_flight
from .vision.report import Report, camera_report, compare_reports

OUT = Path(__file__).parents[2] / "web/public/race.scene"
RATE = 120  # samples per second, as in the tables
CAMERA_FLIGHT = "16p"  # the test flight: the corner model never saw its pictures
PART_NAMES = ("1-2", "2-3", "3-4", "4-5", "5-6", "6-7", "7-1")


def best_of(laps: list[Lap]) -> int:
    return int(np.argmin([lap.time for lap in laps]))


def best_parts(laps: list[Lap]) -> list[dict]:
    times = np.array([lap.part_times for lap in laps])
    return [{"time": float(times[:, k].min()), "lap": int(times[:, k].argmin())} for k in range(7)]


def pilot_header(m: LapMeasures) -> dict:
    return {
        "maxLoad": round(m.max_load, 2),
        "throttle": round(m.throttle, 3),
        "margin": round(m.margin, 3),
        "marginGate": m.margin_gate,
        "stickTravel": round(m.stick_travel, 2),
    }


def cause_header(cause: Cause) -> dict:
    return {
        "kind": cause.kind,
        "text": cause.text,
        "time": round(cause.time, 3),
        "seconds": round(cause.seconds, 3),
    }


def line_header(lap: Lap) -> dict:
    """Return the part of the header that a real lap and a calculated lap have in common."""
    return {
        "time": float(lap.time),
        "gateTimes": (np.asarray(lap.gate_times) - lap.start).tolist(),
        "length": round(float(lap.length), 3),
        "topSpeed": round(float(lap.top_speed), 3),
    }


def header(
    gates: list[Gate],
    laps: list[Lap],
    pilot: list[dict],
    causes: list[list[list[Cause]]],
    others: list[dict],
) -> dict:
    return {
        "rate": RATE,
        "gates": [
            {
                "number": gate.number,
                "centre": np.round(gate.centre, 4).tolist(),
                "normal": np.round(gate.normal, 5).tolist(),
                "corners": np.round(gate.corners, 4).tolist(),
            }
            for gate in gates
        ],
        "laps": [
            {
                "flight": lap.flight.name,
                "number": lap.number,
                "start": round(float(lap.start), 6),
                **line_header(lap),
                "pilot": p,
                "causes": [[cause_header(c) for c in part] for part in q],
            }
            for lap, p, q in zip(laps, pilot, causes, strict=True)
        ],
        "others": others,
        "best": best_of(laps),
        "bestParts": best_parts(laps),
        "madeUp": False,
    }


def key_numbers(title: str, laps: list[Lap], flights: list[str]) -> str:
    times = np.array([lap.time for lap in laps])
    best = laps[best_of(laps)]
    parts = best_parts(laps)
    per_flight = [sum(lap.flight.name == name for lap in laps) for name in flights]
    return "\n".join(
        [
            f"{title}: {len(laps)} laps, per flight {per_flight}",
            f"  best lap      {best.time:.3f} s (flight {best.flight.name}, lap {best.number})",
            f"  median lap    {np.median(times):.3f} s, {np.median([lap.length for lap in laps]):.1f} m",
            f"  top speed     {max(lap.top_speed for lap in laps):.1f} m/s",
            f"  best parts    {sum(p['time'] for p in parts):.3f} s together, no lap that anybody flew",
            "  best lap      "
            + "  ".join(f"{n} {t:.3f}" for n, t in zip(PART_NAMES, best.part_times, strict=True)),
        ]
    )


def cause_numbers(
    laps: list[Lap], measures: list[list[PartMeasures]], causes: list[list[list[Cause]]], best: int
) -> str:
    """Return how many parts have a cause, and how well the causes explain flights that the model never saw."""
    lost = np.array([[m.time - b.time for m, b in zip(lap, measures[best], strict=True)] for lap in measures])
    named = np.array([[any(c.seconds > 0 for c in part) for part in lap] for lap in causes])
    kinds = Counter(c.kind for lap in causes for part in lap for c in part if c.seconds > 0)
    errors = unseen_errors(measures, [lap.flight.name for lap in laps], best)
    others = np.arange(len(laps)) != best
    lines = [
        f"Causes: {(lost >= LOSS).sum()} parts lose {LOSS} s or more, {named.sum()} of them have a clear cause",
        "  named: " + ", ".join(f"{kind} {n}" for kind, n in kinds.most_common()),
        "  In a flight that the model never saw, the causes together miss the lost time by this much (median):",
    ]
    for part, (name, slopes) in enumerate(zip(PART_NAMES, find_slopes(measures, best), strict=True)):
        y, e = lost[others, part], errors[others, part]
        explained = 1 - (e**2).sum() / ((y - y.mean()) ** 2).sum()
        lines.append(
            f"  {name}  {1000 * np.median(np.abs(e)):3.0f} ms of {1000 * np.median(y):3.0f} ms, "
            f"{100 * explained:.0f} % of the differences.  "
            + "  ".join(f"{k} {v:+.3f}" for k, v in slopes.items())
        )
    lines.append(
        f"  all  {1000 * np.median(np.abs(errors[others])):3.0f} ms, 90 % below {1000 * np.quantile(np.abs(errors[others]), 0.9):.0f} ms"
    )
    return "\n".join(lines)


def see_camera(
    measured: Report, samples: list[Samples], control: Control, best: int
) -> tuple[list[dict], list[Samples]]:
    """Return the headers and the lines of the laps that the camera saw, with the report that they give."""
    laps = measured.laps
    flight, gates, corners, seen = see_flight(CAMERA_FLIGHT)
    print(compare(flight, gates, corners, seen))
    numbers = [k for k, lap in enumerate(laps) if lap.flight.name == CAMERA_FLIGHT]
    found = [(numbers[k], lap, own) for k, lap, own in camera_lines([laps[k] for k in numbers], seen)]
    owns = {k: own for k, _, own in found}
    report = camera_report(laps, samples, measured.measures, owns, control, best, RATE)
    print(compare_reports(measured, report, list(owns), best))
    heads = [
        {
            "kind": "camera",
            "lap": k,
            "ownGateTimes": [round(float(t), 4) for t in own.gate_times - own.start],
            "causes": [[cause_header(cause) for cause in part] for part in report.causes[k]],
            **line_header(lap),
        }
        for k, lap, own in found
    ]
    lines = [replace(resample(lap.flight, lap, RATE), place=samples[k].place) for k, lap, _ in found]
    return heads, lines


def main(arguments: list[str]) -> int:
    human, automatic = [], []
    for name in RACE_FLIGHTS:
        flight = read_flight(fetch(name))
        gates = find_gates(flight)
        found = find_laps(flight, gates)
        if not found:
            raise SystemExit(f"Flight {name} has no lap. The gates or the gate passes are wrong.")
        (human if name.endswith("p") else automatic).append((flight, gates, found))
    laps = [lap for *_, found in human for lap in found]
    print(key_numbers("Human pilot", laps, [flight.name for flight, *_ in human]))
    other = [lap for *_, found in automatic for lap in found]
    names = [flight.name for flight, *_ in automatic]
    print(key_numbers("Automatic controller, on its own gates", other, names))
    if "--numbers" in arguments:
        return 0

    controls = {
        flight.name: read_control(flight, fetch(flight.name, "channels"), fetch(flight.name, "imu"))
        for flight, *_ in human
    }
    samples = [resample(lap.flight, lap, RATE) for lap in laps]
    best = best_of(laps)
    placed = [
        replace(
            s,
            place=place_on_track(s, lap, samples[best], laps[best], RATE),
            sticks=sticks_at(controls[lap.flight.name], lap.start + np.arange(len(s.position)) / RATE),
            load=load_at(controls[lap.flight.name], lap.start + np.arange(len(s.position)) / RATE),
        )
        for s, lap in zip(samples, laps, strict=True)
    ]
    measures = [measure_parts(lap, controls[lap.flight.name]) for lap in laps]
    causes = explain(laps, placed, measures, best, RATE)
    print(cause_numbers(laps, measures, causes, best))
    gates_of = {flight.name: gates for flight, gates, _ in human}
    loads = [effort(lap, controls[lap.flight.name]) for lap in laps]
    corners = {name: np.array([gate.corners for gate in gates]) for name, gates in gates_of.items()}
    real, limits, way = fastest_lap(laps, loads, corners)
    calculated = as_lap(way, real)
    print(f"Calculated fastest lap: {calculated.time:.3f} s with a thrust of up to {limits.thrust:.2f} g")
    line = resample(calculated.flight, calculated, RATE)
    line = replace(line, place=place_on_track(line, calculated, samples[best], laps[best], RATE))
    others = [{"kind": "fastest", "load": round(limits.thrust, 2), **line_header(calculated)}]
    lines = [line]
    if corners_file(CAMERA_FLIGHT).exists():
        measured = Report(laps, measures, causes)
        heads, seen = see_camera(measured, placed, controls[CAMERA_FLIGHT], best)
        others += heads
        lines += seen
    pilot = [
        pilot_header(measure_lap(lap, gates_of[lap.flight.name], controls[lap.flight.name])) for lap in laps
    ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    head = header(mean_gates([gates for _, gates, _ in human]), laps, pilot, causes, others)
    write_scene(OUT, head, placed, lines)
    print(f"{OUT.name}: {OUT.stat().st_size / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
