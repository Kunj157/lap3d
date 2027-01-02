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
- The sticks, the motors and the gyro share one clock. For the pilot, this clock is 0.018 s behind the motion capture (0.014 to 0.020 s in the 6 flights), and the accelerometer is 0.044 s behind it. `read_control` corrects both. For the autonomous drone, the gyro is 0.04 s behind.
- The sticks were recorded 100 times per second and the IMU 500 times. The `500hz_freq_sync` table holds the same values, only interpolated, so the package reads the raw tables (`csv_raw/ros2bag_dump`).
- Sticks: 988 to 2012, the middle is 1500. Roll to the right, pitch to the front and yaw to the right are positive.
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

`pilot.py`

- `Control`: `stick_time` [m] s and `sticks` [m, 4] roll, pitch, yaw from -1 to 1 and throttle from 0 to 1. `load_time` [k] s and `load` [k] g. Both times are times in the flight, on the clock of the motion capture.
- `read_control(flight, channels, imu) -> Control`
- `LapMeasures`: `max_load` g, `throttle` 0 to 1, `margin` m and `margin_gate`, `stick_travel` full travels per second.
- `PartMeasures`, one for each part of a lap: `time` s, `way` m, `entry_speed` m/s, `lowest_speed` m/s, `turn_way` m, `throttle` 0 to 1, and the moments of the lowest speed and of the turn.

`causes.py`

- `Cause`: `kind`, `text`, `time` s from the start of the lap, `seconds`.
- `explain(measures, best) -> list of list of list[Cause]`: for each lap and each part, the causes, the largest first.

## Definitions

- **Gate pass:** the signed distance of the drone to the gate plane changes from negative to positive along the gate normal, and the point is inside the opening. The time and the point come from linear interpolation between the two rows.
- **Lap:** 8 passes one after the other, gates 1, 2, 3, 4, 5, 6, 7, 1. The lap time is the last pass minus the first. The next lap starts with the last pass of this one.
- **Part k** (1 to 7): from gate k to the next gate. Names: "1-2", "2-3", ... "7-1".
- **Length of the way:** the sum of the distances between the rows in the lap, with the two pass points as the ends.
- **Best lap:** the lap with the smallest lap time of all human race flights.
- **Best parts:** the smallest time of each part over all laps. Their sum is a bound, not a lap that anybody flew.
- **Place:** where a lap is on the track, from 0 to 7. At the pass of gate k the place is k - 1, and at the end of the lap it is 7. Between two gates, the place is the share of the way that the best lap has done at the matching point. Two points match when the sum of the squared distances over the part is smallest and the order stays the same. The place never goes back.
- **Time difference at a place:** the time of the lap at this place minus the time of the other lap at the same place, both from their start. Positive means slower. At a gate it is exactly the difference of the gate times.

- **Load:** the length of the accelerometer vector after a low-pass filter of 20 Hz, divided by 9.81. 1 g is hovering. It agrees with the motion capture: the median difference is below 0.04 g in each flight.
- **Distance to the gate edge:** the distance from the centre of the drone to the nearest edge of the opening, at the gate pass.
- **Stick travel:** the way that the roll, the pitch and the yaw stick move together, for each second. One full travel is from one end to the other end.
- **Turn part:** a part where the flight direction of the median lap turns by more than 90 degrees away from the direction at the entry. These are the parts 2-3, 4-5, 6-7 and 7-1.
- **Start of the turn:** the way from the gate until the flight direction is 30 degrees away from the direction at the gate.

## Causes

A part is explained when the lap loses 0.02 s or more against the best lap. The lost time is shared among these causes:

| Kind | Measure | Parts |
| --- | --- | --- |
| `way` | The lap flew more metres | all |
| `entry` | The speed at the first gate of the part is lower | all |
| `turn` | The lowest speed is lower | turn parts |
| `throttle` | The average throttle is lower | all |

- **`way` is arithmetic.** Time is way times slowness (s/m), so the lost time has two shares: (W - Wb) x (p + pb) / 2 for the longer way, and (p - pb) x (W + Wb) / 2 for the slower pace. W is the way and p the slowness of the part. Together they are exactly the lost time.
- **The others share the slower pace.** For each part, least squares with a constant over all laps except the best one gives one slope for each measure: how many seconds go together with 1 m/s or with the full throttle. The share of a cause is its slope times the difference to the best lap. A slope counts when it is 2.5 standard errors or more away from zero, in the expected direction. What the slopes do not explain stays open, so the shares are close to the lost time and not equal to it.
- The shares describe these 43 laps of one pilot. They are not a proof, and another pilot has other slopes. `lap3d.build` prints the test on flights that the model never saw.
- The report names a cause when it has 0.01 s or more and at least a quarter of the lost time. It names at most two, the largest first. After them comes the largest gain of the same size, with negative `seconds`. If there is no cause, the report says so.
- The moment of a cause: for `entry` the gate pass, for `turn` the lowest speed, for `way` the place where the lap is farthest away from the best lap at the same place, for `throttle` the place where its throttle is the most behind.
- If a turn part has a longer way and the turn starts 0.2 m or more later, the sentence says that too. The turn parts come from all laps together.

## The camera line

`lap3d.vision` calculates the flight from the pictures of the drone and its IMU. The path does not use the motion capture of the drone. These things come from it, and they stay the same for a flight without it:

- The map: the gate corners, and the side from which each gate is flown.
- The values of the camera, calibrated once on the training flights.
- The two delays of the IMU (0.018 s and 0.044 s). They were first found with all six flights. The training flights alone lead to the same choice: 0.022 s for the gyro makes the line 1 to 2 mm worse there.
- The floor is at z = 0. At the start, the drone stands less than 1 m above it. This only sorts out wrong first poses.

- **Camera time:** a picture with the time t shows the drone at t - 0.0335 s on the motion capture clock.
- **Corners:** a model finds the inner corners of the gates in each picture: top left, top right, bottom right, bottom left, as the camera sees them. From behind, left and right change places.
- **Start:** the drone stands on the floor. One whole gate and the direction of the gravity give the first pose.
- **Path:** a Kalman filter moves the pose with the IMU and corrects it with each corner. `live` is the path with the pictures so far. After the flight, a second pass from the end to the start uses all pictures, and this is the line on the page.
- **Split:** the corner model learns from 13p, 14p, 15p and 17p. All choices were made with 18p. 16p was used once, for the numbers in the README. Before that, its labels were only used to see that the calibration of the dataset does not fit, and no setting came from it. Whole flights are apart from each other, because two pictures after each other are almost the same.
- **Error:** the distance to the motion capture at each picture, over the whole flight, with the start and the landing.

## The calculated lap

`lap3d.fastest` looks for the fastest lap with the effort of the best real lap. It is an estimate with these assumptions:

- The drone is a point with a thrust direction. Motion: acceleration = thrust - drag x velocity - gravity.
- The thrust is at most the effort of the best lap: the root mean square of its thrust, which comes from the accelerometer and the drag. The real drone can push harder for a moment (6.3 g with full throttle), so the limit describes the pilot and not the motors.
- The thrust direction turns with at most 13.1 rad/s. The flights stop at this value, which is the limit of the flight controller. The turn acceleration is at most 200 rad/s².
- The drag is 0.6 1/s in all directions. The data shows 0.37 forward and 0.72 to the side.
- The middle of the drone stays 0.3 m away from the gate frames, which are 0.3 m wide. Between two steps of the search, 2 cm less are allowed. The pilot keeps this distance in 95 % of the passes. After a pass, the whole gate is solid.
- The thrust is at least 0.2 g, because the motors never stop.
- The gates are the gates of the flight with the best lap. The page shows the mean gates of all flights.
- The lap stays in the room that the real laps use. It starts and ends at gate 1 with the same speed.
- The nose points along the flight. The model does not ask if the pilot can see the next gate.

## race.scene

The format stays from version 1.0.0 of this project on. A reader of `LAP3D003` reads each later `LAP3D003` file. Such a file can have new keys in the header and new kinds in `others`, and a reader skips what it does not know.

One gzip file, little endian. After unzip:

1. 8 bytes: `LAP3D003`. A file that an old reader cannot read needs a new number.
2. uint32: length of the header in bytes.
3. The header: JSON, filled with spaces to a multiple of 4.
4. Six arrays, one after the other. Each one holds lap after lap, in the order of the header.
5. The first four of these arrays again, for the lines in `others`.

| Array | Values for each sample | Type | One step is |
| --- | --- | --- | --- |
| position | x, y, z | int16 | 0.001 m |
| rotation | w, x, y, z | int16 | 1/32767 |
| speed | 1 | uint16 | 0.001 m/s |
| place | 1 | uint16 | 1/9000 |
| sticks | roll, pitch, yaw, throttle | int16 | 0.001 |
| load | 1 | uint16 | 0.001 g |

Sample k of a lap is k / rate seconds after its start. The last sample is at or up to one step after the end of the lap, because a lap time is not a multiple of the step. Its place stays 7.

Header:

```
rate        samples per second, 120
gates       7 x {number, centre [3], normal [3], corners [4][3]}
laps        {flight, number, start, time, gateTimes [8] from 0 to the lap time, length, topSpeed, samples,
             pilot {maxLoad, throttle, margin, marginGate, stickTravel},
             causes 7 x [{kind, text, time, seconds}], empty for a part without a clear cause}
others      lines that were not measured: {kind, time, gateTimes [8], length, topSpeed, samples, ...}
             kind "fastest": the calculated lap, with load: its thrust limit in g
             kind "camera": laps[lap] as the camera and the IMU see it, at the same moments as the measured lap.
             time, gateTimes, length, topSpeed: time and gateTimes are those of the measured lap, the other two
             come from the camera path. ownGateTimes [8]: the gate times that the camera path itself gives,
             from its own start, which is some ms beside the measured one. causes: as in a lap, from the report that uses only the camera and the recorder
best        index of the best lap
bestParts   7 x {time, lap}: the smallest time of each part and the lap that flew it
madeUp      true in a scene with made-up values. The page then says so
```

The tests of both languages read `web/src/scene/golden.scene`. `tests/make_golden.py` writes it. It has 2 laps and 2 other lines with made-up values on the real gates, so nothing in it is a result.
