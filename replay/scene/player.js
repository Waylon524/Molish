import * as T from 'three';
import { makeActions } from './actions.js';
import { makeWorld } from './world.js';
import { createCameraRig } from './camera.js';
import { createOverlay } from './hud.js';

const {spec,checked}=JSON.parse(document.querySelector('#scene-data').textContent);
const pick=id=>document.getElementById(id);
const params=new URLSearchParams(location.search);
const en=params.get('lang')==='en';
const tr=value=>Array.isArray(value)?value[en?1:0]:value;
const label=(id,zh,english)=>{pick(id).textContent=tr([zh,english]);};
document.documentElement.lang=en?'en':'zh-CN';
document.title=tr(spec.title);pick('title').textContent=document.title;
const alternate=new URL(location.href);alternate.searchParams.set('lang',en?'zh-CN':'en');
pick('lang').href=alternate.href;label('lang','English','中文');
label('view-label','视角','Camera');label('track-label','追踪','Track');label('clock-label','条件','Condition');
label('detail-label','组分','Components');label('ruler-label','标尺','Ruler');
label('back','返回','Back');label('previous','上一步','Previous');label('next','下一步','Next');
label('reset','复位','Reset');label('theme','日 / 夜','Light / dark');
const option=(select,id,name)=>select.add(new Option(tr(name),id));
for(const [id,v] of Object.entries(spec.camera.views))option(pick('view'),id,v.label);
option(pick('track'),'',['整体','Center']);
for(const [id,v] of Object.entries(spec.motion.actors))option(pick('track'),id,v.label);
for(const [id,v] of Object.entries(spec.motion.timingLabels))option(pick('clock'),id,v);
option(pick('details'),'',['选择组分','Select']);
(spec.details??[]).forEach((d,i)=>option(pick('details'),String(i),d.label));
pick('details').parentElement.hidden=!spec.details?.length;
pick('particles-label').textContent=tr(spec.particles?.label??'');pick('particles').parentElement.hidden=!spec.particles;
pick('ruler').parentElement.hidden=!spec.measure;
const renderer=new T.WebGLRenderer({canvas:pick('canvas'),antialias:true,alpha:false});
renderer.setPixelRatio(Math.min(devicePixelRatio||1,2));renderer.outputColorSpace=T.SRGBColorSpace;
renderer.toneMapping=T.ACESFilmicToneMapping;renderer.toneMappingExposure=spec.exposure??1.1;
const actions=makeActions(checked,spec.motion),world=makeWorld(spec,actions);
const rig=createCameraRig(pick('canvas'),spec.camera),hud=createOverlay(pick('labels'),spec,tr);
let cycle=0,playing=false,lastTime=null,frame=0,dark=matchMedia('(prefers-color-scheme:dark)').matches;
let detail=null,detailStep=0,returnPlaying=false,returnView;
function appearance(){world.theme(dark);document.documentElement.dataset.theme=dark?'dark':'light';}
function draw(now=performance.now()){
  const pose=actions.sample(cycle);
  const distance=rig.update(pose.center,now);
  const settings={track:pick('track').value,measure:pick('ruler').checked,
    particles:pick('particles').checked || !!spec.camera.views[pick('view').value]?.particles};
  const particles=world.update(pose,distance,settings);
  renderer.render(world.scene,rig.camera);hud(world,rig.camera,distance,pose,particles,settings);
  pick('play').textContent=playing?tr(['暂停','Pause']):tr(['播放','Play']);
  return {pose,distance,particles:particles.filter(p=>p.visible).map(p=>p.id)};
}
function tick(now){
  frame=0;
  if(playing && lastTime!==null)cycle=actions.advance(cycle,Math.min(.1,(now-lastTime)/1000)*Number(pick('speed').value),pick('clock').value);
  lastTime=now;draw(now);
  if(playing||rig.transitioning)schedule();
}
function schedule(){if(!frame)frame=requestAnimationFrame(tick);}
function focus(id,animated){
  pick('view').value=id;rig.focus(id,actions.sample(cycle).center,animated);schedule();
}
function resize(){
  const stage=pick('stage');renderer.setSize(stage.clientWidth,stage.clientHeight,false);
  rig.camera.aspect=stage.clientWidth/Math.max(1,stage.clientHeight);schedule();
}
function showDetail(){
  const page=detail.pages[detailStep][en?1:0];
  pick('dtitle').textContent=page.title;pick('description').textContent=page.description??'';
  pick('bullets').replaceChildren(...(page.bullets??[]).map(s=>{const li=document.createElement('li');li.textContent=s;return li;}));
  pick('facts').replaceChildren(...(page.facts??[]).map(f=>{const p=document.createElement('p');p.textContent=f.label+' · '+f.value;return p;}));
  pick('previous').disabled=detailStep===0;pick('next').disabled=detailStep+1===detail.pages.length;
}
function closeDetail(){
  if(!detail)return;
  detail=null;pick('panel').hidden=true;pick('details').value='';pick('view').value=returnView;
  rig.restore();playing=returnPlaying;lastTime=null;pick('play').disabled=false;schedule();
}
pick('details').onchange=()=>{
  if(!pick('details').value){closeDetail();return;}
  if(!detail){rig.remember();returnPlaying=playing;returnView=pick('view').value;}
  playing=false;pick('play').disabled=true;detail=spec.details[Number(pick('details').value)];detailStep=0;
  pick('panel').hidden=false;showDetail();focus(detail.view,false);
};
pick('previous').onclick=()=>{detailStep--;showDetail();};pick('next').onclick=()=>{detailStep++;showDetail();};
pick('back').onclick=closeDetail;
pick('view').onchange=()=>{const id=pick('view').value;closeDetail();focus(id,true);};
pick('play').onclick=()=>{playing=!playing;lastTime=null;schedule();};
pick('zoom-out').onclick=()=>{rig.zoom(1.7);schedule();};pick('zoom-in').onclick=()=>{rig.zoom(1/1.7);schedule();};
pick('reset').onclick=()=>{closeDetail();cycle=0;playing=false;lastTime=null;pick('track').selectedIndex=0;
  pick('clock').selectedIndex=0;pick('ruler').checked=pick('particles').checked=false;pick('speed').value='1';focus(spec.camera.initial,false);};
pick('theme').onclick=()=>{dark=!dark;appearance();schedule();};
for(const id of ['clock','track','ruler','particles','speed'])pick(id).onchange=schedule;
rig.orbit.addEventListener('change',schedule);
appearance();resize();focus(spec.camera.initial,false);draw();new ResizeObserver(resize).observe(pick('stage'));
if(params.has('inspect'))window.sceneReview={
  sample:actions.sample, advance:actions.advance,
  set(input){if(typeof input.cycle==='number')cycle=input.cycle;
    if(input.dark!==undefined){dark=input.dark;appearance();}
    for(const id of ['ruler','particles'])if(id in input)pick(id).checked=input[id];
    for(const id of ['clock','track'])if(id in input)pick(id).value=input[id];
    if(input.view)focus(input.view,false);
    if(input.camera){const {position,target}=input.camera;rig.camera.position.fromArray(position);rig.orbit.target.fromArray(target);rig.orbit.update();}
    return draw();},
  camera:()=>({position:rig.camera.position.toArray(),target:rig.orbit.target.toArray()})
};
