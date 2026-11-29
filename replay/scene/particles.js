import * as T from 'three';
const smooth = value => { const u = Math.max(0,Math.min(1,value)); return u**3*(u*(u*6-15)+10); };
const ramp = (phase, range) => smooth((phase-range[0])/(range[1]-range[0]));

// Periodic material identities may overlap across a boundary. Anchors may refer to
// the current actor or to its pose at a named time in this material's own cycle.
export function attachParticles(config, sample, makeBody, scene) {
  const streams = [];
  for (const [actor, emitter] of Object.entries(config.emitters)) {
    for (const track of config.tracks) {
      const capacity = Math.ceil((track.life[1]-track.life[0])/config.period);
      const pool = Array.from({length:capacity}, () => {
        const group = new T.Group();
        for (const part of track.parts) group.add(makeBody(part, true));
        scene.add(group); return group;
      });
      streams.push({actor, emitter, track, pool});
    }
  }
  return function update(pose, visible) {
    const active = [];
    for (const {actor,emitter,track,pool} of streams) {
      pool.forEach(object => { object.visible = false; });
      if (!visible) continue;
      const newest = Math.floor((pose.cycle + emitter.shift - track.life[0])/config.period);
      for (let i=0; i<pool.length; i++) {
        const index = newest-i, start=index*config.period-emitter.shift, phase=pose.cycle-start;
        if (phase<track.life[0] || phase>track.life[1]) continue;
        const group=pool[((index%pool.length)+pool.length)%pool.length];
        const leg=track.path.find(leg=>phase<leg.until) ?? track.path.at(-1);
        const position=leg.anchor==='live' ? pose.positions[actor] : sample(start+leg.anchor).positions[actor];
        const t=leg.tween ? ramp(phase,leg.tween) : 0;
        const weight=ramp(phase,track.fadeIn)*(1-ramp(phase,track.fadeOut));
        group.position.fromArray(position);
        const shift=emitter.port.map((v,k)=>v+leg.from[k]+(leg.to[k]-leg.from[k])*t);
        group.position.x+=shift[0]; group.position.y+=shift[1]; group.position.z+=shift[2]*emitter.side;
        group.visible=weight>.001;
        for (const child of group.children) {child.material.opacity=weight;child.material.depthWrite=weight>.995;}
        const label=track.labels.find(item=>phase>=item.start && phase<item.end);
        active.push({id:actor+'/'+index+'/'+track.id,position:group.position,label:label?.text,visible:group.visible});
      }
    }
    return active;
  };
}
