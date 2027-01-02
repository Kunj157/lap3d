"""The camera of the drone: a fisheye model, its place on the drone and its delay.

The dataset has a calibration with the standard lens model, which misses the gate corners by 29 pixels
(median on flight 18p), because the lens is a fisheye. calibrate.py fits this model to the labels and the motion
capture of the training flights. docs/contract.md has the axes.
"""

from dataclasses import dataclass

import numpy as np
from scipy.spatial.transform import Rotation

WIDTH, HEIGHT = 640, 480
MAX_ANGLE = np.radians(95)  # from the optical axis. The model is fitted up to about 75 degrees


@dataclass(frozen=True)
class Camera:
    """Camera axes: x to the right in the picture, y down, z to the front."""

    focal: np.ndarray  # [2] px per rad near the middle
    centre: np.ndarray  # [2] px
    bend: np.ndarray  # [4] odd powers of the angle from the axis: angle^3, ^5, ^7, ^9
    position: np.ndarray  # [3] m, in body axes
    rotation: np.ndarray  # [3, 3] camera axes to body axes
    delay: (
        float  # s. A picture with the time t shows the drone at t - delay, on the clock of the motion capture
    )

    def project(self, points: np.ndarray) -> np.ndarray:
        """Return the pixels of points in camera axes, [..., 2]. Points behind the picture give NaN."""
        side = np.hypot(points[..., 0], points[..., 1])
        angle = np.arctan2(side, points[..., 2])
        scale = self._radius(angle) / np.maximum(side, 1e-12)
        pixels = points[..., :2] * scale[..., None] * self.focal + self.centre
        return np.where((angle < MAX_ANGLE)[..., None], pixels, np.nan)

    def rays(self, pixels: np.ndarray) -> np.ndarray:
        """Return the unit vectors in camera axes that end at these pixels, [..., 3]."""
        flat = (pixels - self.centre) / self.focal
        radius = np.hypot(flat[..., 0], flat[..., 1])
        table = np.linspace(0, MAX_ANGLE, 2000)
        angle = np.interp(radius, self._radius(table), table)
        side = np.sin(angle) / np.maximum(radius, 1e-12)
        return np.concatenate([flat * side[..., None], np.cos(angle)[..., None]], axis=-1)

    def see(self, points: np.ndarray, position: np.ndarray, rotation: np.ndarray) -> np.ndarray:
        """Return the pixels of points in hall axes, [n, 2], for a drone at this position and rotation."""
        body = (points - position) @ rotation
        return self.project((body - self.position) @ self.rotation)

    def _radius(self, angle: np.ndarray) -> np.ndarray:
        square = angle**2
        b = self.bend
        return angle * (1 + square * (b[0] + square * (b[1] + square * (b[2] + square * b[3]))))


def to_vector(camera: Camera) -> np.ndarray:
    turn = Rotation.from_matrix(camera.rotation).as_rotvec()
    return np.r_[camera.focal, camera.centre, camera.bend, camera.position, turn, camera.delay]


def from_vector(v: np.ndarray) -> Camera:
    return Camera(v[:2], v[2:4], v[4:8], v[8:11], Rotation.from_rotvec(v[11:14]).as_matrix(), float(v[14]))


# Printed by `python -m lap3d.vision.calibrate`, from flights 13p, 14p, 15p and 17p.
RACE_CAMERA = from_vector(
    np.array(
        [
            *(285.357065, 378.978617, 326.913576, 257.217866),
            *(0.015099, 0.037211, -0.028067, 0.005198),
            *(0.099916, -0.013919, 0.096501),
            *(-0.520040, 0.527441, -1.485816),
            0.033467,
        ]
    )
)
