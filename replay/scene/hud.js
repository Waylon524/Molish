import { Vector3 } from 'three';

export function createOverlay(root, spec, translate) {
  const tags=new Map(), line=document.createElementNS('http://www.w3.org/2000/svg','svg');
  const path=document.createElementNS(line.namespaceURI,'path');
  line.append(path); root.append(line);
  const point=(position,camera)=>{
    const p=position.clone().project(camera);
    return [(p.x+1)*root.clientWidth/2,(1-p.y)*root.clientHeight/2,p.z];
  };
  return function update(world,camera,distance,pose,particles,settings){
    const shown=new Set(), placed=[];
    function tag(id,text,position,offset) {
      const [x,y,z]=point(position,camera);
      if(z<=-1||z>=1||x<0||x>root.clientWidth||y<0||y>root.clientHeight)return;
      if(!tags.has(id)){const el=document.createElement('span');root.append(el);tags.set(id,el);}
      const el=tags.get(id);el.textContent=text;el.hidden=false;shown.add(id);
      const w=el.offsetWidth/2,h=el.offsetHeight/2;
      const tx=Math.max(w+2,Math.min(root.clientWidth-w-2,x+offset[0]));
      let ty=Math.max(h+2,Math.min(root.clientHeight-h-2,y+offset[1]));
      for(let n=0;n<4 && placed.some(p=>Math.abs(tx-p.x)<w+p.w+3&&Math.abs(ty-p.y)<h+p.h+3);n++)
        ty=Math.min(root.clientHeight-h-2,ty+2*h+4);
      placed.push({x:tx,y:ty,w,h});el.style.transform='translate('+tx+'px,'+ty+'px) translate(-50%,-50%)';
    }
    spec.labels.forEach((label,i)=>{
      if(distance>=label.range[0] && distance<label.range[1]){
        const p=world.points.get(label.anchor).clone().add(new Vector3(...label.at));
        tag('static/'+i,translate(label.text),p,label.offset);
      }
    });
    for(const item of particles) if(item.visible && item.label) tag(item.id,item.label,item.position,[20,18]);
    let start,end;
    if(settings.track){
      start=world.points.get('prior/'+settings.track)?.x;end=world.points.get('next/'+settings.track)?.x;
    }else{
      const n=Object.keys(pose.positions).length;
      start=pose.center+(pose.from-pose.positions[pose.actor][0])/n;
      end=pose.center+(pose.to-pose.positions[pose.actor][0])/n;
    }
    const measure=settings.measure && Number.isFinite(start)&&Number.isFinite(end)&&distance<spec.measure.range;
    path.style.display=measure?'':'none';
    if(measure){
      const a=new Vector3(start,...spec.measure.plane),b=new Vector3(end,...spec.measure.plane);
      const [x,y]=point(a,camera),[x2,y2]=point(b,camera);
      path.setAttribute('d','M'+x+' '+(y-5)+'v10 M'+x+' '+y+'L'+x2+' '+y2+' M'+x2+' '+(y2-5)+'v10');
      tag('measure',Number(Math.abs(end-start).toFixed(3))+' '+spec.units,a.lerp(b,.5),[0,25]);
    }
    for(const [id,el] of tags) if(!shown.has(id)){el.remove();tags.delete(id);}
  };
}
