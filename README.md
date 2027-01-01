# lap3d

Shows real drone race laps in 3D and explains where and why each lap wins or loses time.

The work on version 0.1.0 is in progress. There is no web page yet.

## Get the data

```bash
uv run python -m lap3d.source
```

This loads the tables of the 12 race flights into `data/` (90 MB). The script reads only these files from the release and checks each one.

## Checks

```bash
scripts/check.sh                            # Python
cd web && npm ci && npm run check           # web page
```

[docs/contract.md](docs/contract.md) has the units, the axes, the definitions and the layout of the scene file.

## Data and licences

The flights come from [Race Against the Machine](https://github.com/tii-racing/drone-racing-dataset) by TII Racing, release v3.0.0, licence [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Papers:

- M. Bosello et al., "Race Against the Machine: A Fully-Annotated, Open-Design Dataset of Autonomous and Piloted High-Speed Flight", IEEE Robotics and Automation Letters 9(4), 2024. [doi:10.1109/LRA.2024.3371288](https://doi.org/10.1109/LRA.2024.3371288)
- M. Bosello et al., "On Your Own: Pro-Level Autonomous Drone Racing in Uninstrumented Arenas", IEEE Robotics and Automation Letters 11(3), 2026. [doi:10.1109/LRA.2026.3653405](https://doi.org/10.1109/LRA.2026.3653405)

The code has the [MIT licence](LICENSE). Scene files that are made from the flights keep CC BY 4.0.
