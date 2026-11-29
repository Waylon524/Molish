import { PerspectiveCamera, Vector3 } from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

export function createCameraRig(canvas, spec) {
  const camera = new PerspectiveCamera(spec.fov, 1, .05, 5000000);
  const orbit = new OrbitControls(camera, canvas);
  [orbit.minDistance, orbit.maxDistance] = spec.range;
  orbit.enableDamping = false;
  orbit.zoomSpeed = spec.zoomSpeed;
  [orbit.minPolarAngle, orbit.maxPolarAngle] = spec.polarRange;
  let following, flight, restoring;
  const presets = spec.views;
  function distanceTo(value) {
    const direction = camera.position.clone().sub(orbit.target).normalize();
    camera.position.copy(orbit.target).addScaledVector(direction, value);
    orbit.update();
  }
  function fly(distance, animated = true) {
    const from = camera.position.distanceTo(orbit.target);
    const to = Math.max(orbit.minDistance, Math.min(orbit.maxDistance, distance));
    flight = animated ? {from, to, start: performance.now(), ms: Math.min(850, 350 + 75 * Math.abs(Math.log(to / from)))} : null;
    if (!animated) distanceTo(to);
  }
  function focus(id, center, animated = true) {
    const view = presets[id];
    const oldDistance = camera.position.distanceTo(orbit.target);
    const distance = Math.max(view.distance, (view.fit || 0) / Math.max(view.minAspect || .55, camera.aspect));
    orbit.target.fromArray(view.target); orbit.target.x += center;
    following = center;
    const direction = new Vector3(...view.direction).normalize();
    camera.position.copy(orbit.target).addScaledVector(direction, animated ? oldDistance : distance);
    orbit.update(); fly(distance, animated);
  }
  function update(center, now) {
    const delta = center - (following ?? center);
    following = center;
    orbit.target.x += delta; camera.position.x += delta;
    if (flight) {
      const u = Math.min(1, (now - flight.start) / flight.ms), t = u * u * (3 - 2 * u);
      distanceTo(Math.exp(Math.log(flight.from) + t * Math.log(flight.to / flight.from)));
      if (u === 1) flight = null;
    }
    const distance = camera.position.distanceTo(orbit.target);
    camera.near = Math.max(.05, distance / 100);
    camera.far = Math.max(20000, distance * 12);
    camera.updateProjectionMatrix(); camera.updateMatrixWorld();
    return distance;
  }
  function remember() { restoring = [camera.position.clone(), orbit.target.clone(), following]; }
  function restore() {
    if (!restoring) return;
    flight = null;
    camera.position.copy(restoring[0]); orbit.target.copy(restoring[1]);
    following = restoring[2]; restoring = null; orbit.update();
  }
  orbit.addEventListener('start', () => { flight = null; });
  return {camera, orbit, focus, update, remember, restore,
    zoom(factor) { fly((flight?.to ?? orbit.getDistance()) * factor); },
    get transitioning() { return Boolean(flight); }};
}
