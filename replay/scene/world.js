import * as T from 'three';
import { makeCable, makeGeometry, makeInstances } from './shapes.js';
import { attachParticles } from './particles.js';

const vec = (...args) => new T.Vector3(...args);
const inRange = (value, interval) => !interval || value>=interval[0] && value<interval[1];
export function makeWorld(spec, actions) {
  const scene = new T.Scene(), geometries = new Map(), materials = [], updates = [], points = new Map();
  const shapes = spec.geometry;
  function geometry(name) {
    if (!geometries.has(name)) geometries.set(name, makeGeometry(shapes[name], spec.surfaces));
    return geometries.get(name);
  }
  function material(id, alpha=false) {
    const style=spec.materials[id];
    const options={color:0xffffff,opacity:style.alpha??1,transparent:alpha || (style.alpha??1)<1,
      depthWrite:!alpha && (style.alpha??1)>=1,side:style.twoSided?T.DoubleSide:T.FrontSide};
    const mat=style.basic ? new T.MeshBasicMaterial({...options,wireframe:!!style.wireframe}) :
      new T.MeshStandardMaterial({...options,roughness:style.roughness??.48,metalness:style.metalness??.08});
    materials.push([mat,style.color]);return mat;
  }
  function makeBody(part,alpha) {
    const mesh=new T.Mesh(geometry(part.shape),material(part.material,alpha));
    mesh.position.fromArray(part.at??[0,0,0]);mesh.scale.fromArray(part.scale??[1,1,1]);
    if (part.rotate) mesh.rotation.set(...part.rotate);
    return mesh;
  }
  function theme(dark) {
    const ix=dark?1:0;
    scene.background=new T.Color(spec.background[ix]);
    for (const [mat,colors] of materials) mat.color.set(colors[ix]);
    hemi.intensity=spec.lighting.ambient.intensity[ix];
  }
  const ambient=spec.lighting.ambient;
  const hemi=new T.HemisphereLight(ambient.sky,ambient.ground);scene.add(hemi);
  for (const lamp of spec.lighting.directional) {
    const light=new T.DirectionalLight(lamp.color,lamp.intensity);
    light.position.fromArray(lamp.position);scene.add(light);
  }

  for (const layer of spec.layers) {
    const group=new T.Group();scene.add(group);
    if (layer.kind==='assembly') {
      for (const part of layer.parts) group.add(makeBody(part));
    } else if (layer.kind==='instances') {
      group.add(makeInstances(layer,geometry(layer.shape),material(layer.material)));
    } else if (layer.kind==='path') {
      const curve=new T.CatmullRomCurve3(layer.points.map(p=>vec(...p)));
      const tube=new T.TubeGeometry(curve,layer.segments??36,1,12,false);
      const pos=tube.attributes.position;
      for (let j=0;j<=tube.parameters.tubularSegments;j++){
        const u=j/tube.parameters.tubularSegments, center=curve.getPointAt(u), section=u*(layer.radii.length-1);
        const k=Math.min(layer.radii.length-2,Math.floor(section)), radius=T.MathUtils.lerp(layer.radii[k],layer.radii[k+1],section-k);
        for (let n=0;n<=12;n++){
          const index=j*13+n, p=vec().fromBufferAttribute(pos,index).sub(center).multiplyScalar(radius).add(center);
          pos.setXYZ(index,p.x,p.y,p.z);
        }
      }
      tube.computeVertexNormals();group.add(new T.Mesh(tube,material(layer.material)));
    } else if (layer.kind==='cable') {
      const cable=makeCable(layer,material(layer.material));group.add(cable.mesh);
      updates.push((pose,distance)=>{ if(inRange(distance,layer.range)) cable.update(points.get(layer.from),points.get(layer.to)); });
    } else throw Error('Unknown layer '+layer.kind);
    updates.push((pose,distance,settings)=>{
      group.visible=inRange(distance,layer.range);
      if (layer.contact) group.visible &&= pose.actor!==layer.contact || pose.occupied;
      if (layer.trackActor) group.visible &&= settings.track===layer.trackActor && !!points.get('prior/'+layer.trackActor);
      if (layer.anchor && points.get(layer.anchor)) group.position.copy(points.get(layer.anchor));
      if (layer.offset) group.position.add(vec(...layer.offset));
      if (layer.snap) group.position.x=Math.floor(group.position.x/layer.snap)*layer.snap;
      if (layer.floorY!==undefined) group.position.y=layer.floorY;
    });
  }
  const emit=spec.particles?attachParticles(spec.particles,actions.sample,makeBody,scene):()=>[];
  function update(pose,distance,settings) {
    points.clear(); points.set('world',vec()); points.set('center',vec(pose.center,0,0));
    for(const [actor,pos] of Object.entries(pose.positions)) {
      points.set(actor,vec(...pos));
      // Include the previous completed stride when following a stationary actor.
      const period=spec.motion.actors;
      for(let k=0;k<=Object.keys(period).length && pose.step-k>=0;k++){
        if(k===0 && pose.cycle===pose.step) continue;
        const stride=k===0?pose:actions.sample(pose.step-k);
        if(stride.actor===actor){
          points.set('prior/'+actor,vec(stride.from,spec.motion.height,0));
          points.set('next/'+actor,vec(stride.to,spec.motion.height,0));break;
        }
      }
    }
    for(const fn of updates) fn(pose,distance,settings);
    return emit(pose,settings.particles && inRange(distance,spec.particles?.range));
  }
  return {scene,theme,update,points};
}
