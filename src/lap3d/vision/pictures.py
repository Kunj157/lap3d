"""Get the pictures and the corner labels of one flight.

uv run python -m lap3d.vision.pictures 18p     get the pictures (305 MB) and the labels of this flight
"""

import io
import sys
import zipfile
from pathlib import Path

from lap3d.source import BLOCK_BYTES, DATA, SplitFile, track_of

PICTURES, LABELS = "camera", "label"


def fetch_archive(flight: str, kind: str, folder: Path = DATA) -> Path:
    """Return the folder with the unpacked pictures or labels of a flight. Download them first if needed."""
    name = f"{kind}_flight-{flight}-{track_of(flight)}"
    target = Path(folder) / name
    if target.exists():
        return target
    unfinished = Path(folder) / f"{name}.part"
    packed = Path(folder) / f"{name}.zip.part"
    Path(folder).mkdir(parents=True, exist_ok=True)
    source = "autonomous" if flight[-1] == "a" else "piloted"
    with zipfile.ZipFile(io.BufferedReader(SplitFile(source), BLOCK_BYTES)) as z:
        member = f"{source}/flight-{flight}-{track_of(flight)}/{name}.zip"
        with z.open(member) as r, packed.open("wb") as w:
            while block := r.read(BLOCK_BYTES):
                w.write(block)
    with zipfile.ZipFile(packed) as z:
        z.extractall(unfinished)
    packed.unlink()
    unfinished.rename(target)
    return target


def find_pictures(folder: Path) -> list[Path]:
    """Return the pictures of a flight in the order of the flight. The names are NNNNN_timestamp.jpg."""
    files = sorted((p for p in Path(folder).rglob("[0-9]*_*.jpg")), key=lambda p: p.name)
    if not files:
        raise FileNotFoundError(f"no pictures in {folder}")
    return files


def main(flights: list[str]) -> int:
    for flight in flights:
        for kind in (PICTURES, LABELS):
            folder = fetch_archive(flight, kind)
            print(f"{flight} {kind}: {sum(1 for p in folder.rglob('*') if p.is_file())} files in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
