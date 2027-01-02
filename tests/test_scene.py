import gzip

import numpy as np
import pytest
from make_golden import GOLDEN, golden_scene

from lap3d.scene import MAGIC, SceneError, read_scene, write_scene


def test_the_file_keeps_the_values(tmp_path):
    header, laps, others = golden_scene()
    write_scene(tmp_path / "s", header, laps, others)
    read_header, read_laps, read_others = read_scene(tmp_path / "s")
    assert read_header["bestParts"] == header["bestParts"]
    assert [lap["samples"] for lap in read_header["laps"]] == [len(lap.place) for lap in laps]
    for old, new in zip(laps, read_laps, strict=True):
        np.testing.assert_allclose(new.position, old.position, atol=0.00051)
        np.testing.assert_allclose(new.rotation, old.rotation, atol=0.00002)
        np.testing.assert_allclose(new.speed, old.speed, atol=0.00051)
        np.testing.assert_allclose(new.place, old.place, atol=0.00006)
        np.testing.assert_allclose(new.load, old.load, atol=0.00051)
    np.testing.assert_allclose(read_others[0].position, others[0].position, atol=0.00051)
    np.testing.assert_allclose(read_others[0].place, others[0].place, atol=0.00006)
    assert read_others[0].load.size == 0


def test_the_golden_file_is_up_to_date(tmp_path):
    write_scene(tmp_path / "s", *golden_scene())
    fresh, stored = read_scene(tmp_path / "s"), read_scene(GOLDEN)
    assert fresh[0].keys() == stored[0].keys()
    for a, b in zip(fresh[1] + fresh[2], stored[1] + stored[2], strict=True):
        np.testing.assert_allclose(a.position, b.position, atol=0.0011)


def test_a_golden_lap_passes_each_gate_at_its_time():
    header, laps, _ = golden_scene()
    for head, lap in zip(header["laps"], laps, strict=True):
        times = np.arange(len(lap.place)) / header["rate"]
        np.testing.assert_allclose(np.interp(head["gateTimes"], times, lap.place), np.arange(8), atol=0.01)


def test_another_file_is_refused(tmp_path):
    (tmp_path / "s").write_bytes(gzip.compress(b"LAP3D000" + bytes(50)))
    with pytest.raises(SceneError, match="not a scene file"):
        read_scene(tmp_path / "s")
    assert MAGIC == b"LAP3D003"


def test_a_value_that_does_not_fit_is_refused(tmp_path):
    header, laps, _ = golden_scene()
    header["others"] = []
    laps[0].position[5, 0] = 40
    with pytest.raises(SceneError, match="does not fit"):
        write_scene(tmp_path / "s", header, laps)
    laps[0].position[5, 0] = np.nan
    with pytest.raises(SceneError, match="does not fit"):
        write_scene(tmp_path / "s", header, laps)
