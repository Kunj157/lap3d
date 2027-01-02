# lap3d

Shows real drone race laps in 3D, where each lap loses time against the best one, and what goes together with the loss.

**[Open the page](https://kunj157.github.io/lap3d/)**

[![A race drone in yellow chases the best lap through the gates](docs/preview.webp)](https://kunj157.github.io/lap3d/)

The page has 43 laps from 6 flights of a human pilot, recorded with motion capture in a hall with 7 gates. Pick a lap and race it against the best one. The report shows the time lost from gate to gate, with reasons such as "Slow entry: 13.6 m/s at gate 1, 15.3 m/s in the best lap".

## How it works

1. **Reader:** the program loads the tables of the race flights from the public dataset and checks each file.
2. **Gates:** the markers on the gates give the position and the opening of each gate.
3. **Laps:** a gate counts when the drone goes through its opening. Eight passes in the right order are one lap.
4. **Comparison:** each point of a lap is matched with the point of the best lap at the same place on the track. The difference of the two times is the curve on the page.
5. **Pilot:** the recorded sticks and the IMU give the throttle, the stick movement and the load.
6. **Reasons:** a longer way costs time that is simple to calculate. A model of all laps shares the rest between the speed at the gate, the lowest speed in the turn and the throttle.
7. **Calculated lap:** a model with the limits from the flights looks for the fastest line through all gates.
8. **Camera:** a small model finds the gate corners in the pictures of the drone. A Kalman filter joins them with the IMU and gives the flight without motion capture.
9. **Page:** a web page draws the hall, the drones and the report from one file of 0.7 MB.

## Results

| | |
| --- | --- |
| Best lap | 4.154 s (flight 16p, lap 4) |
| Median lap | 4.679 s, 51 m |
| Top speed | 21.0 m/s |
| Best time of each part, added together | 3.885 s. Nobody flew this lap |
| Calculated fastest lap with the effort of the best lap | 3.90 s, an estimate |

`uv run python -m lap3d.build --numbers` prints these numbers.

### The error of each layer

| Layer | Error | Limit | Command |
| --- | --- | --- | --- |
| Gates | Between the six flights, a corner is at most 0.9 cm away from its median place | The error of the motion capture itself is not measured here | 1 |
| Gate times | With half of the measurements: 0.03 ms off (median), 0.5 ms at most | The same | 1 |
| Time difference between the gates | Below 4 ms in 99 % of the places, 44 ms at most | The test slows each part evenly | 1 |
| Reasons | 19 ms off the lost time of a part (median), 49 ms for 90 % | One pilot. They prove no cause | 2 |
| Calculated lap | On 37 real lines: 0.5 % off the real time (median), 3.8 % at most | Read 3.90 s as 3.8 to 4.0 s | 3 |
| Camera line | 4.7 cm off (median), 7.5 cm for 90 %, 12 cm at most | One flight, in the hall of the training flights | 4 |
| Report from the camera | 3 ms off the measured lost time of a part (median), 35 of 37 reasons | The same flight | 2 |

Commands: (1) `uv run python scripts/accuracy.py`, 1 minute. (2) `uv run --extra fastest python -m lap3d.build`, 1 minute. (3) `uv run --extra fastest python -m lap3d.fastest --check`, 2 minutes. (4) `uv run python -m lap3d.vision.fly 16p`.

The next sections say how each number was measured.

### How good are the lap times?

A second program that shares no code with this one found the same laps. Its lap times are equal to less than 1 ms.

At a gate, the time difference on the page comes straight from the gate times. Between the gates it depends on the matching. To measure its error, each part of each lap was made slower by a known 0.1 s. In 99 % of the places the result was right within 4 ms. The largest error was 44 ms.

`uv run python scripts/accuracy.py` repeats this test in about 1 minute. It also takes away each second measurement and finds the gate times again.

### How good are the reasons?

| Test | Result |
| --- | --- |
| Flights that the model never saw: the reasons together against the lost time of a part | 19 ms off (median), 49 ms for 90 % of the parts. The median loss of a part is 30 to 111 ms |
| Made-up laps with one known fault | 29 of 29 faults come first in the report |
| The same faults in laps where everything else varies too | 48 of 52 faults are in the report, and 41 of them come first |
| A second program checks 10 random reasons against the raw tables | 8 of 10 were right. One used a wrong word for a gain (corrected), and one share differed by 0.007 s |

The check by the second program is from 2027-01-02. `uv run python -m lap3d.build` prints the first test, and `uv run pytest -s tests/test_causes.py` the second and the third.

### How good is the calculated lap?

A model looks for the fastest line through all gates. Its thrust limit is the effort of the best lap, 4.1 g, measured with the accelerometer. The limits for the turns and the drag come from the flights too. None of these numbers is fitted to a lap time.

| Test | Result |
| --- | --- |
| The model on the real lines of 37 laps (without the first lap of each flight), 15 cm of play | +0.5 % off the real time (median), 2.8 % for 90 % of the laps, 3.8 % at most. 34 of 37 laps are within 3 % |
| A simple point on the same lines, with one fitted factor (limit = 1.05 x effort) | All 37 laps are within 3 %, 2.8 % at most |
| A second program flies the calculated line, with its own code | 3.898 s for a line of 3.898 s |
| The search starts from four other real laps | 3.903 s each time |
| Gate distance 20 or 40 cm in place of 30 cm | 3.81 or 3.99 s |
| Drag a third smaller or larger | 3.88 or 3.93 s |
| A third more steps | 3.92 s |

The model knows the track by heart, makes no mistake and does not need to see the next gate. So read 3.90 s as about 3.8 to 4.0 s, and not as a time that the pilot must reach. `uv run --extra fastest python -m lap3d.fastest --check` prints the lap and the first two tests in about 2 minutes. The second program is from 2027-01-02, and it checked the version before a small change of the gate size (3.898 s, now 3.903 s). [docs/contract.md](docs/contract.md) has all assumptions.

### How good is the camera line?

The drone has a camera and a motion sensor (IMU). `lap3d.vision` calculates the flight from these two, and the motion capture is the truth to compare with. The corner model learns from flights 13p, 14p, 15p and 17p. All choices are made with 18p. Flight 16p is the final test, and the model ran on it once, on 2027-01-02.

| Distance to the motion capture, flight 16p | True corners, median | 90 % | Corners from the model, median | 90 % |
| --- | --- | --- | --- | --- |
| One picture alone | 8.3 cm | 27.0 cm | 8.3 cm | 30.8 cm |
| In flight, with the pictures so far | 5.5 cm | 11.0 cm | 5.8 cm | 11.7 cm |
| After the flight, with all pictures (the line on the page) | 4.7 cm | 7.6 cm | **4.7 cm** | **7.5 cm** |

The line on the page is 12 cm off at most. One picture alone can be wrong by many metres. The tilt is 0.8 degrees off (median), 1.5 degrees for 90 % and 15.8 degrees at most.

| The lap report from the camera, flight 16p | Against the motion capture |
| --- | --- |
| Laps | 6 of 6 found, no wrong ones |
| Lap time | 2 ms off (median), 4 ms at most |
| Lost time of a part | 3 ms off (median), 5 ms for 90 %, 9 ms at most |
| Reasons | 35 of the 37 measured ones are there, and 3 others |

`uv run python -m lap3d.vision.fly 16p` prints the first table and the laps, with `--labels` for the true corners (this downloads the labels). `uv run --extra fastest python -m lap3d.build` prints the report.

The model saw every third picture of the training flights in half the size, 12 times. All flights are on one track in one hall, so the numbers say nothing about another hall. The line needs the map of the gates, and [docs/contract.md](docs/contract.md) lists everything else that it gets.

## Try it

You need [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org) 22.

```bash
scripts/page.sh
```

This loads the tables (90 MB), calculates all laps and lines, builds the page and prints its address. It takes about 4 minutes. To change the page, use `npm run dev` in the folder `web`.

## Limits

- The reasons describe 43 laps of one pilot. They show what goes together with lost time, and they prove nothing about another pilot or track.
- In part 7-1, the reasons explain only about half of the differences between the laps.
- The gates, their size and the movement of the drone are measured. The colours, the stands, the floor and the lights of the hall are made for the page.
- All laps come from one pilot, one drone and one track.
- The dataset also has an autonomous drone. The page does not show it: it flew a planned path on a track with slightly different gates, so a race between the two is not fair.

## The way to version 1.0.0

| Version | Goal |
| --- | --- |
| 0.1 (done) | All laps in 3D, and the time lost from gate to gate |
| 0.2 (done) | Why a lap loses time: the line, the speed, the sticks |
| 0.3 (done) | The fastest lap that the same effort allows on this track |
| 0.4 (done) | The gates and the position of the drone from its camera |
| 1.0.0 (done) | The full way from a flight to the report, with a file format that stays |

## Checks

```bash
scripts/check.sh                            # Python
cd web && npm ci && npm run check           # web page
npm run build && npm run browser            # web page in real browsers, after: npx playwright install
```

[docs/contract.md](docs/contract.md) has the units, the axes, the definitions and the layout of the scene file.

## Data and licences

The flights come from [Race Against the Machine](https://github.com/tii-racing/drone-racing-dataset) by TII Racing, release v3.0.0, licence [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Papers:

- M. Bosello et al., "Race Against the Machine: A Fully-Annotated, Open-Design Dataset of Autonomous and Piloted High-Speed Flight", IEEE Robotics and Automation Letters 9(4), 2024. [doi:10.1109/LRA.2024.3371288](https://doi.org/10.1109/LRA.2024.3371288)
- M. Bosello et al., "On Your Own: Pro-Level Autonomous Drone Racing in Uninstrumented Arenas", IEEE Robotics and Automation Letters 11(3), 2026. [doi:10.1109/LRA.2026.3653405](https://doi.org/10.1109/LRA.2026.3653405)

The code has the [MIT licence](LICENSE). Scene files that are made from the flights keep CC BY 4.0.
