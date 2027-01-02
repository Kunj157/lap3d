"""Write and read race.scene, the one file that the web page loads. docs/contract.md has the layout."""

import gzip
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

MAGIC = b"LAP3D003"
POSITION_STEP = 0.001  # m. 16 bits reach 32 m, the hall needs 10 m
ROTATION_STEP = 1 / 32767
SPEED_STEP = 0.001  # m/s. 16 bits reach 65 m/s
PLACE_STEP = 1 / 9000  # parts. 16 bits reach place 7.28, a lap ends at 7
STICK_STEP = 0.001
LOAD_STEP = 0.001  # g. 16 bits reach 65 g

# Name, values for each sample, type in the file, step.
ARRAYS = (
    ("position", 3, "<i2", POSITION_STEP),
    ("rotation", 4, "<i2", ROTATION_STEP),
    ("speed", 1, "<u2", SPEED_STEP),
    ("place", 1, "<u2", PLACE_STEP),
    ("sticks", 4, "<i2", STICK_STEP),
    ("load", 1, "<u2", LOAD_STEP),
)
OTHER_ARRAYS = ARRAYS[:4]  # a line that nobody flew has no sticks and no load


class SceneError(Exception):
    pass


@dataclass(frozen=True)
class Samples:
    """One lap at the fixed rate of the scene. Sample k is k / rate seconds after the start of the lap."""

    position: np.ndarray  # [n, 3] m, hall axes
    rotation: np.ndarray  # [n, 4] unit quaternion w x y z, body to hall
    speed: np.ndarray  # [n] m/s
    # The next three come from other modules. Empty: not set yet, and write_scene refuses it.
    place: np.ndarray = field(
        default_factory=lambda: np.empty(0)
    )  # [n] parts, 0 at the start gate and 7 at the end
    sticks: np.ndarray = field(
        default_factory=lambda: np.empty(0)
    )  # [n, 4] roll, pitch, yaw from -1 to 1, throttle from 0 to 1
    load: np.ndarray = field(default_factory=lambda: np.empty(0))  # [n] g


def write_scene(path: Path, header: dict, laps: list[Samples], others: list[Samples] = ()) -> None:
    """Write the file. The header gets the number of samples of each lap and of each other line."""
    header = {"others": [], **header}
    for key, lines in (("laps", laps), ("others", others)):
        if len(header[key]) != len(lines):
            raise SceneError(f"{len(header[key])} {key} in the header and {len(lines)} {key} with samples")
        header[key] = [{**h, "samples": len(s.position)} for h, s in zip(header[key], lines, strict=True)]
    head = json.dumps(header, separators=(",", ":"), allow_nan=False).encode()
    head += b" " * (-len(head) % 4)
    raw = MAGIC + np.uint32(len(head)).astype("<u4").tobytes() + head
    columns = [(lap, *array) for array in ARRAYS for lap in laps]
    columns += [(line, *array) for array in OTHER_ARRAYS for line in others]
    for lap, name, width, kind, step in columns:
        n = len(lap.position)
        values = np.asarray(getattr(lap, name), float)
        if values.shape != ((n, width) if width > 1 else (n,)):
            raise SceneError(f"{name} has the shape {values.shape} in a lap with {n} samples")
        steps = np.round(values / step)
        limits = np.iinfo(kind)
        if not ((steps >= limits.min) & (steps <= limits.max)).all():
            raise SceneError(f"{name} has a value that does not fit in the file")
        raw += steps.astype(kind).tobytes()
    Path(path).write_bytes(gzip.compress(raw, 9, mtime=0))


def read_scene(path: Path) -> tuple[dict, list[Samples], list[Samples]]:
    """Return the header, the samples of the laps and the samples of the other lines."""
    raw = gzip.decompress(Path(path).read_bytes())
    if raw[:8] != MAGIC:
        raise SceneError(f"{path} is not a scene file of this version")
    size = int(np.frombuffer(raw, "<u4", 1, 8)[0])
    header = json.loads(raw[12 : 12 + size])
    at, result = 12 + size, []
    for key, arrays in (("laps", ARRAYS), ("others", OTHER_ARRAYS)):
        counts = [lap["samples"] for lap in header[key]]
        total = sum(counts)
        columns = []
        for _, width, kind, step in arrays:
            values = np.frombuffer(raw, kind, total * width, at) * step
            at += total * width * 2
            shaped = values.reshape(total, width) if width > 1 else values
            columns.append(np.split(shaped, np.cumsum(counts)[:-1]))
        result.append([Samples(*(column[i] for column in columns)) for i in range(len(counts))])
    return header, *result
