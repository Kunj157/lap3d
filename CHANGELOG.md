# Changelog

All important changes are in this file. The format is [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.0.0] - 2027-01-02

### Added

- `scripts/page.sh` goes from the dataset to the page with one command
- The README has the error of each layer in one table, and `scripts/accuracy.py` also measures the gates and the gate times

### Changed

- The format of the scene file stays from now on. A test reads a later file with a new kind of line and a new key

## [0.4.0] - 2027-01-02

### Added

- The flight from the camera and the IMU of the drone (`lap3d.vision`), without motion capture
- The page shows the camera line of flight 16p next to the measured line, with the distance between them
- The lap report from the camera only, and its difference to the measured report
- `notebooks/corners.ipynb` trains the corner model on Kaggle

## [0.3.0] - 2027-01-02

### Added

- Calculated fastest lap (`lap3d.fastest`): a model with limits from the flights looks for the fastest line through all gates with the effort of the best lap
- The page can race each lap against the calculated lap
- `lap3d.fastest --check` flies the real lines of 37 laps with the model and prints the error

### Changed

- The scene file has the number `LAP3D003`, with room for lines that nobody flew
- On a phone, the panel takes less space

## [0.2.0] - 2027-01-02

### Added

- Reasons for the lost time of each part: a longer way, a slow entry, a slower turn or less throttle, each with its share in seconds and a link to its moment in 3D
- Live view of the two sticks and of the load in g
- Numbers of the pilot for each lap: highest load, average throttle, distance to the gate edges and stick travel
- `lap3d.build` prints how well the reasons explain flights that the model never saw

### Changed

- A linter checks the page code, also the rules of React
- The scene file has the number `LAP3D002`, with the sticks, the load and the reasons

## [0.1.1] - 2027-01-02

### Added

- Tests that open the page in Chromium, Firefox and the engine of Safari, on a desktop and a phone size, for each pull request and after each release
- Picture for links to the page

### Changed

- The 3D code is a file of its own, so that the first part of the page is smaller, and the build stops when the page gets too heavy
- A release goes live only after all checks

### Fixed

- The page says so when the browser takes the 3D memory away, and brings the lap back
- An error while the page draws shows a message and not an empty page

## [0.1.0] - 2027-01-01

### Added

- `lap3d.source` gets single tables of the TII Racing dataset without the download of all 17 GB
- Scene file with a reader in Python and in TypeScript
- Measurement of the gates, the laps and the place on the track, with a repair for single bad rows of the motion capture
- `lap3d.build` makes the scene file with the 43 laps of the human pilot, and `scripts/accuracy.py` measures how exact the comparison is
- Web page that races each lap against the best lap in 3D, with a chase, a cockpit, a side and a track camera
- List of all laps, and a report that shows the time lost from gate to gate
