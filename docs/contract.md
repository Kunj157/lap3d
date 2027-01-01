# Contract

The Python package and the web page both follow this file. Change it first, then change the code.

## Units and axes

- SI units everywhere: m, s, m/s, rad, rad/s, m/s². A different unit is part of the name. The sticks and the motors keep the units of the table.
- **Hall axes:** the axes of the motion capture system. z points up. The gates stand between x = -9 and x = 9. The page uses the same axes, with z up.
- **Body axes:** x forward, y left, z up. The origin is at the IMU.
- A rotation turns body axes into hall axes. Quaternions are w, x, y, z.

What the tables hold, measured on 2027-01-01 in flights 13p, 16p, 17p and 13a, because the dataset documents do not say it:

- `drone_velocity_linear_*` is in hall axes. It differs by 0.08 to 0.14 m/s (RMS) from the derivative of the position.
- `drone_rot[0..8]` is body to hall, stored column by column. Reshape to 3 x 3 and transpose it.
- `drone_velocity_angular_*` is in hall axes. `gyro_*` is in body axes.
- The gyro comes 0.02 s after the motion capture for the pilot (0.04 s for the autonomous drone), and the accelerometer about 0.04 s after it. Correct this before you compare sticks, IMU and motion.
- The accelerometer includes gravity: at rest it shows +9.8 on z.
- The rows follow the camera: 120 per second, with gaps where pictures are missing. The largest gap is 0.051 s, in flight 15a.
- The 4 markers of a gate are its inner corners. Their order differs from gate to gate and between the human and the autonomous track.
- Some marker rows are far off (gate 6). Use the median over the flight.
- In flight 17p, one row (20.772 s) has a rotation that jumps by about 30 degrees and back, and the gyro does not show it. `read_flight` repairs such single rows.

## Types in Python

All types are frozen dataclasses. Arrays have one row for each sample.

`flight.py`

- `Flight`: `name` ("16p"), `time` [n] s from the first row, `position` [n, 3], `velocity` [n, 3] hall axes, `rotation` [n, 3, 3] body to hall, `gyro` [n, 3] body axes, `acceleration` [n, 3] accelerometer in body axes, `sticks` [n, 4] roll, pitch, thrust, yaw as in the table, `motors` [n, 4], `battery` [n] V, `markers` [7, 4, 3] median position of each gate marker, `repaired` [n] rows with a repaired rotation.
- `read_flight(path) -> Flight`

`track.py`

- `Gate`: `number` 1 to 7, `centre` [3], `normal` [3] unit vector in the direction of flight, `corners` [4, 3].
- Corner order, as the arriving pilot sees the gate: top left, top right, bottom right, bottom left.
- `find_gates(flight) -> list[Gate]`. The normal is the normal of the plane that fits the corners best. Its sign is the direction of most passes.
- `mean_gates(list of list[Gate]) -> list[Gate]`: the median over several flights, for the page.

`laps.py`

- `Pass`: `gate`, `time` s in the flight, `position` [3].
- `find_passes(flight, gates) -> list[Pass]`, in order of time.
- `Lap`: `flight` (the `Flight`), `number` from 1 in each flight, `gate_times` [8] s in the flight, `length` m, `top_speed` m/s. Properties: `start`, `time`, `part_times` [7].
- `find_laps(flight, gates) -> list[Lap]`

`compare.py`

- `resample(flight, lap, rate) -> Samples` with `place` empty, `place_on_track(samples, lap, reference_samples, reference_lap, rate) -> [n]`.
- `time_at_place(samples, lap, places, rate) -> [m]` s from the start of the lap, `time_difference(samples, lap, other_samples, other, places, rate) -> [m]` s. Places outside 0 to 7 raise `ValueError`.

## Definitions

- **Gate pass:** the signed distance of the drone to the gate plane changes from negative to positive along the gate normal, and the point is inside the opening. The time and the point come from linear interpolation between the two rows.
- **Lap:** 8 passes one after the other, gates 1, 2, 3, 4, 5, 6, 7, 1. The lap time is the last pass minus the first. The next lap starts with the last pass of this one.
- **Part k** (1 to 7): from gate k to the next gate. Names: "1-2", "2-3", ... "7-1".
- **Length of the way:** the sum of the distances between the rows in the lap, with the two pass points as the ends.
- **Best lap:** the lap with the smallest lap time of all human race flights.
- **Best parts:** the smallest time of each part over all laps. Their sum is a bound, not a lap that anybody flew.
- **Place:** where a lap is on the track, from 0 to 7. At the pass of gate k the place is k - 1, and at the end of the lap it is 7. Between two gates, the place is the share of the way that the best lap has done at the matching point. Two points match when the sum of the squared distances over the part is smallest and the order stays the same. The place never goes back.
- **Time difference at a place:** the time of the lap at this place minus the time of the other lap at the same place, both from their start. Positive means slower. At a gate it is exactly the difference of the gate times.

## race.scene

One gzip file, little endian. After unzip:

1. 8 bytes: `LAP3D001`. A change of the layout needs a new number.
2. uint32: length of the header in bytes.
3. The header: JSON, filled with spaces to a multiple of 4.
4. Four arrays, one after the other. Each one holds lap after lap, in the order of the header.

| Array | Values for each sample | Type | One step is |
| --- | --- | --- | --- |
| position | x, y, z | int16 | 0.001 m |
| rotation | w, x, y, z | int16 | 1/32767 |
| speed | 1 | uint16 | 0.001 m/s |
| place | 1 | uint16 | 1/9000 |

Sample k of a lap is k / rate seconds after its start. The last sample is at or up to one step after the end of the lap, because a lap time is not a multiple of the step. Its place stays 7.

Header:

```
rate        samples per second, 120
gates       7 x {number, centre [3], normal [3], corners [4][3]}
laps        {flight, number, start, time, gateTimes [8] from 0 to the lap time, length, topSpeed, samples}
best        index of the best lap
bestParts   7 x {time, lap}: the smallest time of each part and the lap that flew it
madeUp      true in a scene with made-up values. The page then says so
```

The tests of both languages read `web/src/scene/golden.scene`. `tests/make_golden.py` writes it. It has 2 laps with made-up values on the real gates, so nothing in it is a result.
