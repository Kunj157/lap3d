"""Make race.scene for the web page from the flight tables.

uv run python -m lap3d.build            write web/public/race.scene and print the key numbers
uv run python -m lap3d.build --numbers  print the key numbers only
"""

import sys
from pathlib import Path

import numpy as np

from .compare import place_on_track, resample
from .flight import read_flight
from .laps import Lap, find_laps
from .scene import Samples, write_scene
from .source import RACE_FLIGHTS, fetch
from .track import Gate, find_gates, mean_gates

OUT = Path(__file__).parents[2] / "web/public/race.scene"
RATE = 120  # samples per second, as in the tables
PART_NAMES = ("1-2", "2-3", "3-4", "4-5", "5-6", "6-7", "7-1")


def best_of(laps: list[Lap]) -> int:
    return int(np.argmin([lap.time for lap in laps]))


def best_parts(laps: list[Lap]) -> list[dict]:
    times = np.array([lap.part_times for lap in laps])
    return [{"time": float(times[:, k].min()), "lap": int(times[:, k].argmin())} for k in range(7)]


def header(gates: list[Gate], laps: list[Lap]) -> dict:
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
                "time": float(lap.time),
                "gateTimes": (np.asarray(lap.gate_times) - lap.start).tolist(),
                "length": round(float(lap.length), 3),
                "topSpeed": round(float(lap.top_speed), 3),
            }
            for lap in laps
        ],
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

    samples = [resample(flight, lap, RATE) for flight, _, found in human for lap in found]
    best = best_of(laps)
    placed = [
        Samples(s.position, s.rotation, s.speed, place_on_track(s, lap, samples[best], laps[best], RATE))
        for s, lap in zip(samples, laps, strict=True)
    ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    write_scene(OUT, header(mean_gates([gates for _, gates, _ in human]), laps), placed)
    print(f"{OUT.name}: {OUT.stat().st_size / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
