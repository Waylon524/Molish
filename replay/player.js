import * as THREE from 'three';
import { sampleArc } from './motion.js';
import { contactFrames } from './contacts.js';

const works = JSON.parse(document.querySelector('#models').textContent);
const el = selector => document.querySelector(selector);
const stage = el('#stage');
const labels = el('.labels');
const slider = el('input[type=range]');
const world = new THREE.Scene();
const camera = new THREE.OrthographicCamera(-5, 5, 3, -3, 0.1, 80);
camera.position.set(0.35, 4.2, 14);
camera.lookAt(0, 0.83, 0);
world.add(new THREE.HemisphereLight(0xf5f9ed, 0x435951, 2.0));
const key = new THREE.DirectionalLight(0xffeedb, 2.3);
key.position.set(-3, 6, 5);
world.add(key);
const ball = new THREE.SphereGeometry(1, 36, 24);
const ring = new THREE.TorusGeometry(0.37, 0.032, 12, 48);
let renderer;
try {
  renderer = new THREE.WebGLRenderer({canvas: el('canvas'), antialias: true, alpha: true});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
} catch {
  el('#failure').hidden = false;
  el('#failure').textContent = '此设备未能启动 WebGL。仍可逐步查看占位与机制状态。';
}

let group, objects, pins, work, result, poses, cursor = 0, playing = false, request, previousTime;
const vector = values => new THREE.Vector3(...values);
function mesh(geometry, color, position, scale) {
  const object = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({color, roughness: 0.64}));
  object.position.fromArray(position);
  object.scale.fromArray(scale);
  group.add(object);
  return object;
}

function pin(label, site = false) {
  const element = document.createElement('span');
  element.className = site ? 'pin site-label' : 'pin';
  element.textContent = label;
  labels.append(element);
  return element;
}

function drawPin(element, position) {
  const point = position.clone().project(camera);
  element.style.left = ((point.x + 1) * 50) + '%';
  element.style.top = ((1 - point.y) * 50) + '%';
}

function sceneFor(index) {
  stop();
  work = works[index];
  const scene = work.scene;
  if (group) {
    for (const child of group.children) child.material.dispose();
    world.remove(group);
  }
  group = new THREE.Group();
  world.add(group);
  objects = Object.create(null);
  pins = [];
  labels.replaceChildren();
  for (const body of scene.geometry) mesh(ball, body.color, body.center, body.scale);
  for (const site of Object.values(scene.sites)) {
    const marker = mesh(ring, '#cde4cc', site.pos, [1, 1, 1]);
    marker.rotation.x = -Math.PI / 2;
    const labelAt = vector(site.pos).add(new THREE.Vector3(0, -1.40, 0));
    pins.push([pin(site.label, true), labelAt]);
  }
  for (const [actor, spec] of Object.entries(scene.actors)) {
    const body = mesh(ball, spec.color, [0, 0, 0], [0.41, 0.38, 0.41]);
    objects[actor] = {body, label: pin(spec.label)};
  }
  el('#title').textContent = scene.title;
  el('#scope').textContent = scene.scope;
  document.documentElement.style.setProperty('--accent', scene.accent);
  Array.from(el('#works').children).forEach((button, i) => button.setAttribute('aria-pressed', i === index));
  el('#query').replaceChildren(...Object.entries(scene.queries).map(([id, title]) => new Option(title, id)));
  selectQuery();
}

function selectQuery() {
  stop();
  cursor = 0;
  result = work.checked.queries[el('#query').value];
  poses = contactFrames(result, Object.keys(work.scene.actors)).map(frame => {
    const actors = Object.create(null);
    for (const [name, spec] of Object.entries(work.scene.actors)) {
      let look = {...spec};
      for (const [slot, options] of Object.entries(spec.stateLooks ?? {})) {
        Object.assign(look, options[frame.states[slot]] ?? {});
      }
      const site = frame.bindings.get(name);
      let position;
      if (site) {
        position = vector(work.scene.sites[site].pos).add(new THREE.Vector3(0, 0.36, 0));
      } else if (look.home) {
        position = vector(look.home);
      } else {
        const anchor = work.scene.sites[frame.lastBound.get(name)].pos;
        position = vector(anchor).add(new THREE.Vector3(0, 0.36, 0)).add(vector(look.lift));
      }
      actors[name] = {position, color: new THREE.Color(look.color), label: look.label, site};
    }
    return actors;
  });
  slider.max = poses.length - 1;
  el('#verdict').textContent = {YES: '可达', NO: '不可达', UNKNOWN: '尚未判定'}[result.verdict];
  redraw();
}

function redraw() {
  const from = Math.floor(cursor);
  const to = Math.min(from + 1, poses.length - 1);
  const raw = cursor - from;
  const t = raw * raw * (3 - 2 * raw);
  for (const [name, {body, label}] of Object.entries(objects)) {
    const a = poses[from][name], b = poses[to][name];
    const arc = a.site === b.site ? [0, 0, 0] : [0, 0.65, 0];
    body.position.fromArray(sampleArc(a.position.toArray(), b.position.toArray(), raw, arc));
    body.material.color.copy(a.color).lerp(b.color, t);
    label.textContent = a.label;
    label.style.color = '#' + body.material.color.getHexString();
    drawPin(label, body.position.clone().add(new THREE.Vector3(0, 0.72, 0)));
  }
  for (const [label, position] of pins) drawPin(label, position);
  renderer?.render(world, camera);
  slider.value = from;
  slider.disabled = poses.length === 1;
  el('#prev').disabled = cursor === 0;
  el('#next').disabled = cursor === poses.length - 1;
  el('#play').disabled = poses.length === 1;
  el('#play').textContent = playing ? '暂停' : (cursor > 0 && cursor === poses.length - 1 ? '重播' : '播放');
  el('output').value = from + ' / ' + (poses.length - 1);
  const event = result.events[from - 1];
  const contacts = Object.entries(poses[from]).filter(([, item]) => item.site)
    .map(([, item]) => item.label + ' @ ' + work.scene.sites[item.site].label);
  const blocked = result.disabled.map(name => work.scene.captions[name] ?? name).join('、');
  el('#caption').textContent = event ? work.scene.captions[event.rule] : '初始状态';
  const details = [...contacts];
  if (blocked) details.push('已禁用「' + blocked + '」');
  if (result.verdict === 'NO') {
    if (result.capacityBound) {
      const proof = result.capacityBound;
      let reason = proof.relation + ' 的 key(' + proof.keyPosition + ') 要求不同成员使用不同资源';
      if (proof.staticCover) {
        const cover = proof.staticCover;
        const ends = [];
        if (cover.members.length) ends.push('成员 ' + cover.members.join('、'));
        if (cover.resources.length) ends.push('资源 ' + cover.resources.join('、'));
        reason += ends.length ? '，' + cover.relation + ' 中每个允许配对至少经过以下端点之一（' + ends.join(' / ') + '）'
          : '，' + cover.relation + ' 没有允许配对';
      }
      details.push(proof.condition + ' 无法满足，' + reason + '，因此上限为 ' + proof.upperBound);
    } else if (result.countBound) {
      const proof = result.countBound;
      details.push(proof.condition + ' 无法满足，' + proof.populationSize + ' 个成员中最多有 ' + proof.upperBound + ' 个符合条件');
    } else if (result.conservation) {
      const proof = result.conservation;
      details.push(proof.equality + ' 在初态成立，' + proof.ruleDeltas.length + ' 条规则均保持该等式');
    } else if (result.keyConflict) {
      const conflict = result.keyConflict;
      const key = conflict.relation + ' key(' + conflict.keyPositions.join(', ') + ')';
      const reason = conflict.kind === 'occupied and vacant' ? '同一键同时要求已占和空闲' : '同一键要求两个不同元组';
      details.push(key + '：' + reason + '（' + conflict.conditions.join(' & ') + '）');
    } else if (result.unreachableChain) {
      const steps = result.unreachableChain.steps;
      for (const step of steps) {
        if (step.reason) {
          details.push(step.condition + ' 在初态为假，' + (step.reason === 'entry forbidden' ? '查询禁止进入此状态' : '允许的规则无法使它成立'));
        } else {
          for (const writer of step.writers) {
            const needs = writer.blockedBy.map(i => steps[i].condition).join('、');
            details.push(writer.rule + ' 要产生 ' + step.condition + '，需要 ' + needs);
          }
        }
      }
    } else details.push(result.unwrittenCondition
      ? result.unwrittenCondition.condition + ' 在初态为假，允许的规则无法使它成立'
      : '已核查含 ' + result.closureSize + ' 个状态的闭包');
  }
  if (result.verdict === 'UNKNOWN') details.push('搜索停止 · ' + result.stop);
  el('#detail').textContent = details.join('　·　');
}

function stop() {
  playing = false;
  cancelAnimationFrame(request);
}
function tick(time) {
  cursor = Math.min(poses.length - 1, cursor + (time - previousTime) / 1150);
  previousTime = time;
  if (cursor === poses.length - 1) stop();
  redraw();
  if (playing) request = requestAnimationFrame(tick);
}
function seek(value) {
  stop();
  cursor = Math.max(0, Math.min(poses.length - 1, value));
  redraw();
}
el('#play').onclick = () => {
  if (playing) {
    stop();
    redraw();
    return;
  }
  if (cursor === poses.length - 1) cursor = 0;
  playing = true;
  previousTime = performance.now();
  redraw();
  request = requestAnimationFrame(tick);
};
el('#prev').onclick = () => seek(Math.ceil(cursor) - 1);
el('#next').onclick = () => seek(Math.floor(cursor) + 1);
slider.oninput = () => seek(Number(slider.value));
el('#query').onchange = selectQuery;
for (const [index, {scene}] of works.entries()) {
  const button = document.createElement('button');
  button.textContent = scene.title;
  button.onclick = () => sceneFor(index);
  el('#works').append(button);
}
function resize() {
  const {width, height} = stage.getBoundingClientRect();
  const halfWidth = Math.max(4.95, 2.85 * width / height);
  const halfHeight = halfWidth * height / width;
  Object.assign(camera, {left: -halfWidth, right: halfWidth, top: halfHeight, bottom: -halfHeight});
  camera.updateProjectionMatrix();
  renderer?.setSize(width, height, false);
  redraw();
}
camera.updateMatrixWorld();
sceneFor(0);
new ResizeObserver(resize).observe(stage);
resize();
