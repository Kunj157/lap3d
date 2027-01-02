"""The gate corners in the pictures of a flight, from the labels of the dataset or from the model."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from lap3d.vision.camera import HEIGHT, WIDTH

# The corners of a gate that is seen from behind, in the order top left, top right, bottom right, bottom left.
FROM_BEHIND = np.array([1, 0, 3, 2])


@dataclass(frozen=True)
class Corners:
    """All gates in all pictures of a flight. One row is one gate in one picture."""

    picture_time: np.ndarray  # [p] s on the clock of the recorder, one for each picture, also without a gate
    picture: np.ndarray  # [m] index of the picture, rising
    pixels: np.ndarray  # [m, 4, 2] top left, top right, bottom right, bottom left, as the camera sees them
    seen: np.ndarray  # [m, 4] bool
    score: np.ndarray | None = None  # [m, 4] 0 to 1, how sure the model is. None: labels

    def of(self, k: int) -> tuple[np.ndarray, np.ndarray]:
        """Return the pixels and the seen mask of the gates in picture k."""
        a, b = np.searchsorted(self.picture, [k, k + 1])
        return self.pixels[a:b], self.seen[a:b]


def read_labels(folder: Path) -> Corners:
    """Read the label files of one flight, NNNNN_timestamp.txt. A line has a box and four corners."""
    files = sorted(Path(folder).rglob("[0-9]*_*.txt"))
    if not files:
        raise FileNotFoundError(f"no label files in {folder}")
    times, picture, rows = [], [], []
    for k, path in enumerate(files):
        times.append(int(path.stem.split("_")[1]) * 1e-6)
        for line in path.read_text().splitlines():
            if line.strip():
                picture.append(k)
                rows.append([float(v) for v in line.split()[5:]])
    table = np.array(rows, dtype=float).reshape(-1, 4, 3)
    return Corners(
        picture_time=np.array(times),
        picture=np.array(picture, dtype=int),
        pixels=table[..., :2] * [WIDTH, HEIGHT],
        seen=table[..., 2] > 0,
    )


def save(path: Path, corners: Corners) -> None:
    """Write the corners of a flight. 1/32 px is far below the error of a corner."""
    np.savez_compressed(
        path,
        picture_time=np.round(corners.picture_time * 1e6).astype(np.int64),
        picture=corners.picture.astype(np.uint16),
        pixels=np.round(corners.pixels * 32).astype(np.int16),
        seen=corners.seen,
        score=np.round(
            np.where(corners.seen, 1.0 if corners.score is None else corners.score, 0) * 255
        ).astype(np.uint8),
    )


def read(path: Path) -> Corners:
    with np.load(path) as z:
        return Corners(
            z["picture_time"] * 1e-6, z["picture"].astype(int), z["pixels"] / 32, z["seen"], z["score"] / 255
        )
