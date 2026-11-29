import { makeActions } from './actions.js';
export function validateScene(spec,checked) {
  if(spec.format!=='molish-track-scene/1')throw Error('Unknown scene format');
  makeActions(checked,spec.motion);
  const actors=Object.keys(spec.motion.actors), anchors=new Set(['world','center',...actors,...actors.map(a=>'prior/'+a)]);
  const has=(obj,key)=>obj!=null && Object.hasOwn(obj,key);
  function need(found,label){if(!found)throw Error('Missing or invalid '+label);}
  for(const name of Object.keys(spec.motion.sites))need(checked.entities[name]==='site','site '+name);
  for(const shape of Object.values(spec.geometry)) {
    need(['surface','ring','cylinder','sphere'].includes(shape.type),'geometry type '+shape.type);
    if(shape.type==='surface'){
      const positions=spec.surfaces[shape.surface],indices=spec.surfaces[shape.indices];
      need(Array.isArray(positions)&&positions.length%3===0&&positions.every(Number.isFinite),'surface positions');
      need(Array.isArray(indices)&&indices.length%3===0&&indices.every(i=>Number.isInteger(i)&&i>=0&&i<positions.length/3),'surface indices');
    }
  }
  function part(p){need(has(spec.geometry,p.shape),'shape '+p.shape);need(has(spec.materials,p.material),'material '+p.material);}
  for(const layer of spec.layers){
    if(layer.anchor)need(anchors.has(layer.anchor),'anchor '+layer.anchor);
    if(layer.kind==='assembly')layer.parts.forEach(part);
    else if(layer.kind==='instances'){part(layer);need(['shell','cylindrical-lattice'].includes(layer.layout.kind),'instance layout');}
    else if(layer.kind==='cable'){
      need(anchors.has(layer.from)&&anchors.has(layer.to),'cable endpoints');
      need(layer.join>0 && layer.join<1 && layer.helix.pitch>0 && layer.segments>=2 && layer.sides>=3,'cable dimensions');
      need(has(spec.materials,layer.material),'cable material');
    } else if(layer.kind==='path')need(has(spec.materials,layer.material)&&layer.points.length>=2&&layer.radii.length>=2,'path');
    else throw Error('Unknown layer '+layer.kind);
    for(const a of [layer.contact,layer.trackActor])if(a)need(actors.includes(a),'actor '+a);
  }
  for(const label of spec.labels)need(anchors.has(label.anchor),'label anchor '+label.anchor);
  if(spec.particles){
    need(spec.particles.period>0,'emission period');
    for(const a of Object.keys(spec.particles.emitters))need(actors.includes(a),'emitter '+a);
    for(const track of spec.particles.tracks){track.parts.forEach(part);need(track.life[1]>track.life[0]&&track.path.length,'particle track');}
  }
  need(has(spec.camera.views,spec.camera.initial),'initial camera');
  for(const view of Object.values(spec.camera.views))need(view.distance>0&&view.direction.some(n=>n!==0),'camera pose');
  for(const d of spec.details??[])need(has(spec.camera.views,d.view)&&d.pages.length,'component camera or pages');
}
