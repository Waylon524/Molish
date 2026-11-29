import * as T from 'three';

export function makeGeometry(spec, surfaces) {
  if (spec.type === 'surface') {
    const geometry = new T.BufferGeometry();
    geometry.setAttribute('position', new T.Float32BufferAttribute(surfaces[spec.surface], 3));
    geometry.setIndex(surfaces[spec.indices]);
    geometry.computeVertexNormals();
    return geometry;
  }
  if (spec.type === 'ring') return new T.TorusGeometry(...spec.parameters);
  if (spec.type === 'cylinder') return new T.CylinderGeometry(...spec.parameters);
  const shape = new T.SphereGeometry(1, ...(spec.segments ?? [20,14]));
  if (spec.waves) {
    const pos = shape.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i);
      let radius = 1;
      for (const [weight, axis, modulation, offset] of spec.waves) {
        radius += weight * Math.sin(axis[0]*x + axis[1]*y + axis[2]*z + offset)
                         * Math.cos(modulation[0]*x + modulation[1]*y + modulation[2]*z);
      }
      pos.setXYZ(i,x*radius,y*radius,z*radius);
    }
    shape.computeVertexNormals();
  }
  return shape;
}

export function makeInstances(layer, geometry, material) {
  const layout = layer.layout, matrices = [], item = new T.Object3D();
  item.scale.fromArray(layer.scale);
  if (layout.kind === 'shell') {
    for (let i = 0; i < layout.count; i++) {
      const y = 1 - (i + .5) / layout.count * 2, r = Math.sqrt(1 - y*y), angle = i*2.39996323;
      item.position.set(Math.cos(angle)*r, y, Math.sin(angle)*r).multiplyScalar(layout.radius);
      item.updateMatrix(); matrices.push(item.matrix.clone());
    }
  } else if (layout.kind === 'cylindrical-lattice') {
    for (let strand = 0; strand < layout.strands; strand++) {
      const angle = strand * Math.PI * 2 / layout.strands;
      for (let i = layout.first; i < layout.first + layout.count; i++) {
        item.position.set(i*layout.pitch + layout.shift + strand*layout.stagger/layout.strands,
          Math.cos(angle)*layout.radius + layout.axisY, Math.sin(angle)*layout.radius);
        item.rotation.x = angle;
        item.updateMatrix(); matrices.push(item.matrix.clone());
      }
    }
  } else throw Error('Unknown instance layout ' + layout.kind);
  const mesh = new T.InstancedMesh(geometry, material, matrices.length);
  matrices.forEach((matrix,i) => mesh.setMatrixAt(i,matrix));
  return mesh;
}

// Cubic neck smoothly joins a helix. Endpoints may follow any two scene anchors.
export function makeCable(spec, material) {
  const {segments,sides,radius,join,helix} = spec;
  const vec = () => new T.Vector3();
  const geo = new T.TubeGeometry(new T.LineCurve3(vec(),new T.Vector3(0,1,0)),segments,radius,sides,false);
  const positions = geo.attributes.position;
  const start = vec(), end = vec(), control1 = vec(), control2 = vec();
  const center = vec(), tangent = vec(), previous = vec(), normal = vec(), binormal = vec();
  const ref = new T.Vector3(1,0,0);
  function point(u, out) {
    if (u <= join) {
      const t = u/join, r = 1-t;
      return out.copy(start).multiplyScalar(r**3).addScaledVector(control1,3*r*r*t)
        .addScaledVector(control2,3*r*t*t).addScaledVector(end,t**3);
    }
    const y = (u-join)/(1-join)*helix.length, angle = helix.phase + y*2*Math.PI/helix.pitch;
    return out.set(helix.radius*Math.cos(angle),y,helix.radius*Math.sin(angle)).add(center);
  }
  let lastStart, lastEnd;
  function update(a,b) {
    if (lastStart?.equals(a) && lastEnd?.equals(b)) return;
    lastStart ??= vec(); lastEnd ??= vec(); lastStart.copy(a); lastEnd.copy(b);
    start.copy(a).add(new T.Vector3(...spec.port));
    center.copy(b).add(new T.Vector3(...helix.origin));
    end.set(helix.radius*Math.cos(helix.phase),0,helix.radius*Math.sin(helix.phase)).add(center);
    control1.copy(start).add(new T.Vector3(...spec.tangent));
    const run = helix.length * join / (3*(1-join)), omega = 2*Math.PI/helix.pitch;
    control2.copy(end).sub(new T.Vector3(-Math.sin(helix.phase)*helix.radius*omega,1,Math.cos(helix.phase)*helix.radius*omega).multiplyScalar(run));
    const p = vec();
    for (let j=0; j<=segments; j++) {
      const u=j/segments; point(u,p); point(Math.min(1,u+.001),tangent); point(Math.max(0,u-.001),previous);
      tangent.sub(previous).normalize();
      if (Math.abs(tangent.x)>.999) ref.set(0,0,1); else ref.set(1,0,0);
      normal.crossVectors(tangent,ref).normalize(); binormal.crossVectors(tangent,normal).normalize();
      for (let k=0;k<=sides;k++) {
        const angle=k/sides*2*Math.PI,c=radius*Math.cos(angle),s=radius*Math.sin(angle);
        positions.setXYZ(j*(sides+1)+k,p.x+normal.x*c+binormal.x*s,p.y+normal.y*c+binormal.y*s,p.z+normal.z*c+binormal.z*s);
      }
    }
    positions.needsUpdate=true; geo.computeVertexNormals(); geo.computeBoundingSphere();
  }
  return {mesh:new T.Mesh(geo,material),update};
}
