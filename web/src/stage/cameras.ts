// Where each camera is at a moment of the lap. The place depends only on the time, so scrubbing shows the same picture as playing.
import * as THREE from 'three'
import type { Box } from './hall'
import type { Path } from './path'

export type View = 'chase' | 'cockpit' | 'side' | 'track'
export type Pose = { position: THREE.Vector3; target: THREE.Vector3; up: THREE.Vector3; fov: number }

const UP = new THREE.Vector3(0, 0, 1)
const CHASE_BACK = 1.25 // m behind the drone
const CHASE_OVER = 0.32 // m over the drone
const CHASE_LAG = 0.15 // s. In a climb the camera is lower, in a dive higher
const CHASE_CLIMB = 0.45 // m, the most that a climb or a dive moves the camera
const COCKPIT_TILT = 0.6 // rad. Race drones lean forward, so their camera looks up
const WHOLE_PITCH = (48 * Math.PI) / 180

export function chase(path: Path, t: number, narrow: boolean): Pose {
  const drone = path.smooth(t, 0.05)
  const heading = path.heading(t)
  const back = CHASE_BACK * (narrow ? 1.25 : 1)
  const climb = 0.4 * (path.smooth(t - CHASE_LAG, 0.16).z - drone.z)
  const position = new THREE.Vector3(
    drone.x - back * Math.cos(heading),
    drone.y - back * Math.sin(heading),
    Math.max(drone.z + CHASE_OVER + THREE.MathUtils.clamp(climb, -CHASE_CLIMB, CHASE_CLIMB), 0.2),
  )
  return { position, target: path.smooth(t + 0.06, 0.1).lerp(drone, 0.5), up: UP.clone(), fov: narrow ? 78 : 68 }
}

export function cockpit(path: Path, t: number, narrow: boolean): Pose {
  const rotation = path.rotation(t)
  const look = new THREE.Vector3(Math.cos(COCKPIT_TILT), 0, Math.sin(COCKPIT_TILT)).applyQuaternion(rotation)
  const up = new THREE.Vector3(-Math.sin(COCKPIT_TILT), 0, Math.cos(COCKPIT_TILT)).applyQuaternion(rotation)
  const position = path.position(t).add(new THREE.Vector3(0.1, 0, 0.03).applyQuaternion(rotation))
  return { position, target: position.clone().addScaledVector(look, 3), up, fov: narrow ? 108 : 88 }
}

/** A camera on a rail beside the track. */
export function side(path: Path, t: number, box: Box, narrow: boolean): Pose {
  const drone = path.smooth(t, 0.25)
  const centre = (box.min.x + box.max.x) / 2
  const back = narrow ? 5 : 2.2
  const position = new THREE.Vector3(centre + (drone.x - centre) * 0.8, box.min.y - back, 3.4)
  return { position, target: path.smooth(t, 0.12), up: UP.clone(), fov: narrow ? 52 : 44 }
}

/** All gates and laps in the free part of the stage. On a high screen the long side of the track goes up. */
export function wholeTrack(box: Box, aspect: number): Pose {
  const centre = box.min.clone().add(box.max).multiplyScalar(0.5)
  const fov = 36
  const along = aspect < 1 ? new THREE.Vector3(-1, 0, 0) : new THREE.Vector3(0, -1, 0)
  const pitch = aspect < 1 ? WHOLE_PITCH * 1.3 : WHOLE_PITCH
  const away = along.multiplyScalar(Math.cos(pitch)).addScaledVector(UP, Math.sin(pitch))
  const camera = new THREE.PerspectiveCamera(fov, aspect, 0.1, 200)
  camera.up.copy(UP)
  const corners = [0, 1, 2, 3, 4, 5, 6, 7].map(
    (i) => new THREE.Vector3(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : 0),
  )
  // The distance where the last corner comes into view
  let [near, far] = [2, 90]
  for (let i = 0; i < 24; i++) {
    const d = (near + far) / 2
    camera.position.copy(centre).addScaledVector(away, d)
    camera.lookAt(centre)
    camera.updateMatrixWorld()
    const inside = corners.every((corner) => {
      const p = corner.clone().project(camera)
      return p.z < 1 && Math.abs(p.x) < 0.96 && Math.abs(p.y) < 0.96
    })
    if (inside) far = d
    else near = d
  }
  return { position: centre.clone().addScaledVector(away, far), target: centre, up: UP.clone(), fov }
}
