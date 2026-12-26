// Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
//
// Rocky in 3D, for the pages of the extended simulator.
// Frame: X = front, Y = left, Z = up, meters.
import * as THREE from 'three';
import { OBJLoader } from '/sim/web/vendor/OBJLoader.js';

THREE.Object3D.DEFAULT_UP.set(0, 0, 1);
export const mat = (color, more = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.85, ...more });
export function mesh(geometry, material, x, y, z, parent) {
  const m = new THREE.Mesh(geometry, material);
  m.position.set(x, y, z); m.castShadow = m.receiveShadow = true;
  parent.add(m);
  return m;
}

/** Daylight; the sun has to follow what it lights. */
export function light(scene) {
  scene.add(new THREE.HemisphereLight('#ffffff', '#8b8478', 1.7));
  const sun = new THREE.DirectionalLight('#fff3df', 2.2);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.camera.left = sun.shadow.camera.bottom = -0.7;
  sun.shadow.camera.right = sun.shadow.camera.top = 0.7;
  sun.shadow.camera.far = 6; sun.shadow.bias = -0.0005; sun.shadow.normalBias = 0.004;
  scene.add(sun, sun.target);
  return sun;
}

let shapes;                         // the parts of the 3D model, loaded once
const loadShapes = () => shapes ||= (async () => {
  const loader = new OBJLoader();
  const names = ['body_cad', 'coxa_L', 'coxa_R', 'femur_L', 'femur_R', 'tibia_L', 'tibia_R'];
  return Object.fromEntries(await Promise.all(names.map(async n => {
    let g; (await loader.loadAsync(`/sim/mesh/${n}.obj`)).traverse(o => { if (o.isMesh) g = o.geometry; });
    g.deleteAttribute('normal'); g.computeVertexNormals();     // not indexed: flat facets, like the print
    return [n, g];
  })));
})();

/** Fills the group `body`. Returns { joints, parts }: for each leg, the groups
 *  that turn [coxa, femur, tibia, angle of the hip] and their three meshes.
 *  info: /sim/scene. eye: material of the round screen. */
export async function buildRobot(info, body, eye) {
  const geo = await loadShapes();
  mesh(geo.body_cad, mat('#8d7f6e'), 0, 0, 0, body);
  // Round screen: center and axes of body/cad/screen_support.py
  const ax = new THREE.Vector3(0.88, -0.01, 0.47).normalize(), up = new THREE.Vector3(-ax.z, 0, ax.x);
  const screen = new THREE.Mesh(new THREE.CircleGeometry(0.0172, 48), eye);
  screen.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(up.clone().cross(ax).normalize(), up.clone().normalize(), ax));
  screen.position.set(0.0886, 0.0002, 0.0628).addScaledVector(up, 0.007).addScaledVector(ax, 0.0045);
  body.add(screen);
  const joints = [], parts = [];
  for (const l of info.legs) {
    const s = l.label[0];
    const coxa = new THREE.Group(), femur = new THREE.Group(), tibia = new THREE.Group();
    coxa.position.set(l.x / 1000, l.y / 1000, 0);
    femur.position.x = info.coxa / 1000; tibia.position.x = info.femur / 1000;
    body.add(coxa); coxa.add(femur); femur.add(tibia);
    parts.push([mesh(geo['coxa_' + s], mat('#4c4a4b'), 0, 0, 0, coxa), mesh(geo['femur_' + s], mat('#a08f79'), 0, 0, 0, femur),
      mesh(geo['tibia_' + s], mat('#a08f79'), 0, 0, 0, tibia)]);
    joints.push([coxa, femur, tibia, l.deg * Math.PI / 180]);
  }
  return { joints, parts };
}

/** angle(k): joint k (0 to 17) in radians, as Python sends them. */
export function bend(joints, angle) {
  joints.forEach(([coxa, femur, tibia, base], i) => {
    coxa.rotation.z = base + angle(i * 3); femur.rotation.y = -angle(i * 3 + 1); tibia.rotation.y = -angle(i * 3 + 2);
  });
}
