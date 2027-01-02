"""Get single files of the TII Racing dataset without the download of all 17 GB.

The release splits each zip into chunks. SplitFile reads the chunks as one file with range requests,
so that zipfile loads only the parts that it needs.

    uv run python -m lap3d.source          get the camera-rate tables of the 12 race flights (90 MB packed)
    uv run python -m lap3d.source 16p 17p  get the tables of these flights only
"""

import hashlib
import io
import json
import sys
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = "https://github.com/tii-racing/drone-racing-dataset/releases/download/v3.0.0/"
# The gate corners that the corner model found in the pictures. They belong to this project, not to the dataset.
CORNERS = "https://github.com/Kunj157/lap3d/releases/download/corners-1/"
CHUNKS = {"autonomous": 3, "piloted": 7}
DATA = Path(__file__).parents[2] / "data"
CHECKSUMS = Path(__file__).with_name("checksums.json")
# Small tables in the rate of the recording: sticks (100 per second) and IMU (500 per second).
RAW_TABLES = ("channels", "imu")
RACE_FLIGHTS = tuple(f"{n}{kind}" for kind in "pa" for n in range(13, 19))

# One range request. Larger blocks mean fewer requests, and a cut connection loses more.
BLOCK_BYTES = 4 << 20
# GitHub cuts connections when there are more.
DOWNLOADS_AT_ONCE = 2


class SourceError(Exception):
    pass


def get(url: str, tries: int = 5, **request) -> tuple[dict, bytes]:
    """Return the headers and the body, and try again when the connection is cut."""
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, **request), timeout=60) as r:
                return r.headers, r.read()
        except OSError:
            if k == tries - 1:
                raise
            time.sleep(2**k)
    raise AssertionError("not reached")


class SplitFile(io.RawIOBase):
    """The chunks of one release zip, read as one file."""

    def __init__(self, kind: str):
        self.pos, self.size, self.parts = 0, 0, []
        for i in range(1, CHUNKS[kind] + 1):
            url = f"{BASE}{kind}_zipchunk{i:02d}"
            n = int(get(url, method="HEAD")[0]["Content-Length"])
            self.parts.append((self.size, n, url))
            self.size += n

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        self.pos = (0, self.pos, self.size)[whence] + offset
        return self.pos

    def readinto(self, buffer) -> int:
        for start, n, url in self.parts:
            if start <= self.pos < start + n:
                first = self.pos - start
                length = min(len(buffer), n - first)
                data = get(url, headers={"Range": f"bytes={first}-{first + length - 1}"})[1]
                if len(data) != length:
                    raise SourceError(f"{url}: asked for {length} bytes and got {len(data)}")
                buffer[:length] = data
                self.pos += length
                return length
        return 0


def track_of(flight: str) -> str:
    """Return the track name of a flight like '16p'."""
    number = int(flight[:-1])
    if not 1 <= number <= 18 or flight[-1] not in "ap":
        raise SourceError(f"{flight!r} is not a flight. Use 01a to 18a or 01p to 18p.")
    return ("ellipse", "lemniscate", "trackRATM")[(number - 1) // 6]


def member(flight: str, table: str) -> tuple[str, str]:
    """Return the zip and the name in the zip of one table."""
    kind = {"a": "autonomous", "p": "piloted"}[flight[-1]]
    folder = f"flight-{flight}-{track_of(flight)}"
    if table in RAW_TABLES:
        return kind, f"{kind}/{folder}/csv_raw/ros2bag_dump/{table}_{folder}.csv"
    return kind, f"{kind}/{folder}/{folder}_{table}.csv"


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(flight: str, table: str = "cam_ts_sync", folder: Path = DATA) -> Path:
    """Return the local path of a table. Download it first if it is not there."""
    kind, name = member(flight, table)
    path = folder / Path(name).name
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        unfinished = path.with_suffix(".part")
        with zipfile.ZipFile(io.BufferedReader(SplitFile(kind), BLOCK_BYTES)) as z:
            unfinished.write_bytes(z.read(name))  # zipfile compares the size and the CRC
        unfinished.rename(path)
    return checked(path, "v3.0.0")


def checked(path: Path, release: str) -> Path:
    known = json.loads(CHECKSUMS.read_text()) if CHECKSUMS.exists() else {}
    if path.name in known and digest(path) != known[path.name]:
        raise SourceError(f"{path} is not the file of release {release}. Delete it and try again.")
    return path


def fetch_corners(flight: str, folder: Path = DATA) -> Path:
    """Return the local path of the corners that the model found in a flight. Download them first if needed."""
    path = folder / f"corners-{flight}.npz"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        unfinished = path.with_suffix(".part")
        unfinished.write_bytes(get(CORNERS + path.name)[1])
        unfinished.rename(path)
    return checked(path, "corners-1")


def main(flights: list[str]) -> int:
    with ThreadPoolExecutor(DOWNLOADS_AT_ONCE) as pool:
        for path in pool.map(fetch, flights or RACE_FLIGHTS):
            print(f"{path.stat().st_size / 1e6:6.1f} MB  {digest(path)}  {path.name}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
