// Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
// app.js -- logic for the hexapod web interface

// ============================================================
// WebSocket
// ============================================================
let ws = null;
let wsReconnectTimer = null;
let isWalking = false;

function connectWS() {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const url = `${proto}//${location.host}/ws`;
  ws = new WebSocket(url);

  ws.onopen = () => {
    setStatus(true);
  };

  ws.onmessage = (evt) => {
    try {
      const data = JSON.parse(evt.data);
      if (data.type === "telemetry") {
        updateTelemetry(data);
      }
    } catch (e) {}
  };

  ws.onclose = () => {
    setStatus(false);
    wsReconnectTimer = setTimeout(connectWS, 2000);
  };

  ws.onerror = () => {
    setStatus(false);
  };
}

function sendCmd(obj) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(obj));
  }
}

function setStatus(connected) {
  const el = document.getElementById('status');
  if (connected) {
    el.textContent = 'CONNECTED';
    el.className = 'status connected';
  } else {
    el.textContent = 'DISCONNECTED';
    el.className = 'status disconnected';
  }
}

function updateTelemetry(data) {
  document.getElementById('tlm-gait').textContent = data.gait;
  document.getElementById('tlm-speed').textContent = data.speed.toFixed(2);
  document.getElementById('tlm-phase').textContent = (data.gait_phase * 100).toFixed(0) + '%';
  document.getElementById('tlm-walking').textContent = data.walking ? 'YES' : 'NO';
  isWalking = data.walking;
  document.getElementById('btn-toggle').textContent = isWalking ? 'STOP' : 'START';
  document.getElementById('btn-toggle').classList.toggle('active', isWalking);

  if (data.feet) {
    updateViz3D(data.feet, data.body_height);
  }
}

// ============================================================
// UI controls
// ============================================================
document.getElementById('btn-toggle').addEventListener('click', () => {
  if (isWalking) {
    sendCmd({cmd: 'stop'});
  } else {
    sendCmd({cmd: 'start'});
  }
});

document.getElementById('btn-estop').addEventListener('click', () => {
  sendCmd({cmd: 'emergency_stop'});
});

document.getElementById('sel-gait').addEventListener('change', (e) => {
  sendCmd({cmd: 'set_gait', gait: e.target.value});
});

function bindSlider(id, lblId, cmd) {
  const el = document.getElementById(id);
  const lbl = document.getElementById(lblId);
  el.addEventListener('input', () => {
    const v = parseFloat(el.value);
    lbl.textContent = id === 'slider-speed' ? v.toFixed(2) : Math.round(v);
    sendCmd({cmd: cmd, [cmd === 'set_speed' ? 'speed' :
                       cmd === 'set_height' ? 'height' :
                       'value']: v});
  });
}

bindSlider('slider-speed',    'lbl-speed',    'set_speed');
bindSlider('slider-height',   'lbl-height',   'set_height');
bindSlider('slider-step-len', 'lbl-step-len', 'set_step_length');
bindSlider('slider-step-h',   'lbl-step-h',   'set_step_height');

// ============================================================
// Virtual joystick
// ============================================================
const joystick = document.getElementById('joystick');
const knob = document.getElementById('joystick-knob');
let joyActive = false;
let joyX = 0, joyZ = 0;

function getCenter() {
  const rect = joystick.getBoundingClientRect();
  return {x: rect.left + rect.width/2, y: rect.top + rect.height/2, r: rect.width/2 - 25};
}

function setKnobPosition(dx, dy) {
  const center = getCenter();
  const dist = Math.sqrt(dx*dx + dy*dy);
  if (dist > center.r) {
    dx = dx / dist * center.r;
    dy = dy / dist * center.r;
  }
  knob.style.transform = `translate(calc(-50% + ${dx}px), calc(-50% + ${dy}px))`;

  // Normalize between -1 and 1
  joyX = -dy / center.r;  // up = forward = +X
  joyZ = -dx / center.r;  // left = +Z
  // Sign flip: joystick left -> dx negative -> -dx positive -> Z positive (left in world space)
  document.getElementById('js-x').textContent = joyX.toFixed(2);
  document.getElementById('js-z').textContent = joyZ.toFixed(2);
  sendCmd({cmd: 'move', x: joyX, z: joyZ, rotation: 0});
}

function resetKnob() {
  knob.style.transform = 'translate(-50%, -50%)';
  joyX = 0; joyZ = 0;
  document.getElementById('js-x').textContent = '0.00';
  document.getElementById('js-z').textContent = '0.00';
  sendCmd({cmd: 'move', x: 0, z: 0, rotation: 0});
}

function getEventPos(e) {
  if (e.touches && e.touches.length > 0) {
    return {x: e.touches[0].clientX, y: e.touches[0].clientY};
  }
  return {x: e.clientX, y: e.clientY};
}

joystick.addEventListener('mousedown', (e) => {
  joyActive = true;
  const center = getCenter();
  const pos = getEventPos(e);
  setKnobPosition(pos.x - center.x, pos.y - center.y);
  e.preventDefault();
});
joystick.addEventListener('touchstart', (e) => {
  joyActive = true;
  const center = getCenter();
  const pos = getEventPos(e);
  setKnobPosition(pos.x - center.x, pos.y - center.y);
  e.preventDefault();
});

window.addEventListener('mousemove', (e) => {
  if (!joyActive) return;
  const center = getCenter();
  const pos = getEventPos(e);
  setKnobPosition(pos.x - center.x, pos.y - center.y);
});
window.addEventListener('touchmove', (e) => {
  if (!joyActive) return;
  const center = getCenter();
  const pos = getEventPos(e);
  setKnobPosition(pos.x - center.x, pos.y - center.y);
  e.preventDefault();
}, {passive: false});

window.addEventListener('mouseup', () => { if (joyActive) { joyActive = false; resetKnob(); }});
window.addEventListener('touchend', () => { if (joyActive) { joyActive = false; resetKnob(); }});

// ============================================================
// 3D view, Three.js -- simplified version
// ============================================================
const viz3d = document.getElementById('viz3d');
const W = viz3d.clientWidth, H = viz3d.clientHeight;

const renderer = new THREE.WebGLRenderer({antialias: true});
renderer.setSize(W, H);
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
viz3d.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x050b14);

const camera = new THREE.PerspectiveCamera(45, W/H, 1, 2000);
camera.position.set(200, 180, 200);
camera.lookAt(0, 30, 0);

scene.add(new THREE.AmbientLight(0xffffff, 0.5));
const dl = new THREE.DirectionalLight(0xffffff, 0.7);
dl.position.set(100, 200, 80);
scene.add(dl);

const grid = new THREE.GridHelper(400, 20, 0x1a3050, 0x1a3050);
scene.add(grid);

const COL_A = 0x4fc3f7, COL_B = 0xff8a65, COL_BODY = 0x37474f;

// Body
const bodyGrp = new THREE.Group();
scene.add(bodyGrp);

const bodyShape = new THREE.Shape();
const BR = 60, iR = BR * 0.85;
for (let i = 0; i < 6; i++) {
  const a = i * Math.PI/3 + Math.PI/6;
  if (i === 0) bodyShape.moveTo(Math.cos(a)*iR, Math.sin(a)*iR);
  else bodyShape.lineTo(Math.cos(a)*iR, Math.sin(a)*iR);
}
bodyShape.closePath();
const bodyMesh = new THREE.Mesh(
  new THREE.ExtrudeGeometry(bodyShape, {depth: 14, bevelEnabled: true, bevelThickness: 2, bevelSize: 2, bevelSegments: 2}),
  new THREE.MeshStandardMaterial({color: COL_BODY, metalness: 0.3, roughness: 0.5})
);
bodyMesh.rotation.x = -Math.PI/2;
bodyMesh.position.y = -7;
bodyGrp.add(bodyMesh);

const head = new THREE.Mesh(
  new THREE.SphereGeometry(8, 12, 12),
  new THREE.MeshStandardMaterial({color: 0xef5350, emissive: 0xb71c1c, emissiveIntensity: 0.3})
);
head.position.set(iR + 10, 2, 0);
bodyGrp.add(head);

// Legs (same structures as in the simulator)
const hexV = [];
for (let i = 0; i < 6; i++) {
  const a = i * Math.PI/3 + Math.PI/6;
  hexV.push({x: Math.cos(a)*BR, z: Math.sin(a)*BR});
}
const mounts = [
  {x: hexV[0].x, z: hexV[0].z, grp: 'A'},
  {x: hexV[1].x, z: hexV[1].z, grp: 'B'},
  {x: hexV[2].x, z: hexV[2].z, grp: 'A'},
  {x: hexV[5].x, z: hexV[5].z, grp: 'B'},
  {x: hexV[4].x, z: hexV[4].z, grp: 'A'},
  {x: hexV[3].x, z: hexV[3].z, grp: 'B'},
];

const COXA = 30, FEMUR = 60, TIBIA = 80;

function mkCyl(len, r, col) {
  const g = new THREE.CylinderGeometry(r, r, len, 8);
  g.translate(0, len/2, 0);
  return new THREE.Mesh(g, new THREE.MeshStandardMaterial({color: col, metalness: 0.2, roughness: 0.5}));
}
function mkSphere(r, col) {
  return new THREE.Mesh(new THREE.SphereGeometry(r, 8, 8), new THREE.MeshStandardMaterial({color: col}));
}

function orientSeg(mesh, a, b) {
  const dir = new THREE.Vector3().subVectors(b, a);
  const len = dir.length();
  mesh.position.copy(a);
  if (len < 0.01) return;
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
  mesh.scale.y = len / mesh.geometry.parameters.height;
}

function solveIK(shoulder, foot) {
  const coxaAngle = Math.atan2(foot.z - shoulder.z, foot.x - shoulder.x);
  const coxaEnd = {x: shoulder.x + Math.cos(coxaAngle)*COXA, y: shoulder.y, z: shoulder.z + Math.sin(coxaAngle)*COXA};
  const dx = foot.x - coxaEnd.x, dz = foot.z - coxaEnd.z;
  const h = Math.sqrt(dx*dx + dz*dz);
  const v = foot.y - coxaEnd.y;
  let d = Math.sqrt(h*h + v*v);
  const max = FEMUR + TIBIA - 0.5;
  if (d > max) d = max;
  if (d < 1) d = 1;
  const cosH = (FEMUR*FEMUR + d*d - TIBIA*TIBIA) / (2*FEMUR*d);
  const hipSub = Math.acos(Math.max(-1, Math.min(1, cosH)));
  const reach = Math.atan2(v, h);
  const fA = reach + hipSub;
  const knee = {
    x: coxaEnd.x + Math.cos(coxaAngle)*FEMUR*Math.cos(fA),
    y: coxaEnd.y + FEMUR*Math.sin(fA),
    z: coxaEnd.z + Math.sin(coxaAngle)*FEMUR*Math.cos(fA),
  };
  return {coxaEnd, knee};
}

const legs = [];
for (let i = 0; i < 6; i++) {
  const col = mounts[i].grp === 'A' ? COL_A : COL_B;
  const c = mkCyl(COXA, 5, col), f = mkCyl(FEMUR, 4, col), t = mkCyl(TIBIA, 3, col);
  const tip = mkSphere(5, col);
  scene.add(c); scene.add(f); scene.add(t); scene.add(tip);
  legs.push({c, f, t, tip});
}

function updateViz3D(feet, bodyH) {
  if (!feet || feet.length !== 6) return;
  bodyGrp.position.y = bodyH || 35;
  for (let i = 0; i < 6; i++) {
    const foot = {x: feet[i][0], y: feet[i][1], z: feet[i][2]};
    const shoulder = {x: mounts[i].x, y: bodyH || 35, z: mounts[i].z};
    const {coxaEnd, knee} = solveIK(shoulder, foot);
    orientSeg(legs[i].c, new THREE.Vector3(shoulder.x, shoulder.y, shoulder.z), new THREE.Vector3(coxaEnd.x, coxaEnd.y, coxaEnd.z));
    orientSeg(legs[i].f, new THREE.Vector3(coxaEnd.x, coxaEnd.y, coxaEnd.z), new THREE.Vector3(knee.x, knee.y, knee.z));
    orientSeg(legs[i].t, new THREE.Vector3(knee.x, knee.y, knee.z), new THREE.Vector3(foot.x, foot.y, foot.z));
    legs[i].tip.position.set(foot.x, foot.y, foot.z);
  }
}

function animate() {
  requestAnimationFrame(animate);
  bodyGrp.rotation.y = 0;  // could add an auto rotation here
  renderer.render(scene, camera);
}
animate();

// Initial state
updateViz3D([
  [70, 0, 50], [85, 0, 0], [70, 0, -50],
  [-70, 0, -50], [-85, 0, 0], [-70, 0, 50]
], 35);

// ============================================================
// Startup
// ============================================================
connectWS();
