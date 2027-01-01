# Changelog

All important changes are in this file. The format is [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2027-01-01

### Added

- `lap3d.source` gets single tables of the TII Racing dataset without the download of all 17 GB
- Scene file with a reader in Python and in TypeScript
- Measurement of the gates, the laps and the place on the track, with a repair for single bad rows of the motion capture
- `lap3d.build` makes the scene file with the 43 laps of the human pilot, and `scripts/accuracy.py` measures how exact the comparison is
- Web page that races each lap against the best lap in 3D, with a chase, a cockpit, a side and a track camera
- List of all laps, and a report that shows the time lost from gate to gate
