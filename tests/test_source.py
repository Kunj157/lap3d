import io
import zipfile

import pytest

from lap3d import source


def fake_release(monkeypatch, content, chunk=1000):
    """Serve the bytes as release chunks and count the requests."""
    parts = [content[i : i + chunk] for i in range(0, len(content), chunk)]
    asked = []

    def get(url, tries=5, method="GET", headers=None):
        part = parts[int(url[-2:]) - 1]
        if method == "HEAD":
            return {"Content-Length": str(len(part))}, b""
        first, last = map(int, headers["Range"].removeprefix("bytes=").split("-"))
        asked.append(last - first + 1)
        return {}, part[first : last + 1]

    monkeypatch.setattr(source, "get", get)
    monkeypatch.setitem(source.CHUNKS, "piloted", len(parts))
    return asked


def release_zip(name, text):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("piloted/other.bin", bytes(5000))
        z.writestr(name, text)
    return data.getvalue()


def test_a_table_is_read_across_the_chunks(monkeypatch, tmp_path):
    text = "a,b\n" + "1,2\n" * 900
    asked = fake_release(monkeypatch, release_zip(source.member("05p", "cam_ts_sync")[1], text))
    path = source.fetch("05p", folder=tmp_path)
    assert path.read_text() == text
    assert path.name == "flight-05p-ellipse_cam_ts_sync.csv"
    count = len(asked)
    assert source.fetch("05p", folder=tmp_path) == path
    assert len(asked) == count, "a file that is there is not loaded again"


def test_a_changed_race_table_is_refused(monkeypatch, tmp_path):
    fake_release(monkeypatch, release_zip(source.member("16p", "cam_ts_sync")[1], "not the real table"))
    with pytest.raises(source.SourceError, match=r"not the file of release v3\.0\.0"):
        source.fetch("16p", folder=tmp_path)


def test_corners_are_loaded_once_and_checked(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(source, "get", lambda url: (asked.append(url), ({}, b"corners"))[1])
    path = source.fetch_corners("13p", folder=tmp_path)
    assert path.read_bytes() == b"corners"
    assert source.fetch_corners("13p", folder=tmp_path) == path
    assert asked == [source.CORNERS + "corners-13p.npz"]
    sums = tmp_path / "sums.json"
    sums.write_text('{"corners-13p.npz": "another file"}')
    monkeypatch.setattr(source, "CHECKSUMS", sums)
    with pytest.raises(source.SourceError, match="not the file of release corners-1"):
        source.fetch_corners("13p", folder=tmp_path)


def test_the_names_follow_the_release():
    assert source.member("16p", "cam_ts_sync") == (
        "piloted",
        "piloted/flight-16p-trackRATM/flight-16p-trackRATM_cam_ts_sync.csv",
    )
    assert [source.track_of(f) for f in ("01a", "07p", "18a")] == ["ellipse", "lemniscate", "trackRATM"]
    with pytest.raises(source.SourceError):
        source.track_of("19p")
