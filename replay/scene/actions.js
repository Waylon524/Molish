import { bindTransfers } from '../transfers.js';
import { sampleArc } from '../motion.js';

export function makeActions(checked, spec) {
  const actors = Object.keys(spec.actors);
  const query = checked.queries[spec.query];
  if (!query || actors.some(actor => checked.entities[actor] !== 'actor'))
    throw Error('Unknown transfer query or actor binding');
  const result = spec.trace !== 'full' && query.projection?.kind === 'contacts' ? query.projection : query;
  const transfer = bindTransfers(result, spec.sites, actors);
  const phases = spec.phases, count = result.events.length / 2;
  const shift = transfer(count).from - transfer(0).from;
  let previous = 0;
  for (const phase of phases) {
    if (!(phase.end > previous && phase.end <= 1) ||
        !spec.poses[phase.from] || !spec.poses[phase.to]) throw Error('Invalid phase or pose');
    previous = phase.end;
  }
  if (previous !== 1) throw Error('Phases must cover the entire step');
  for (const lengths of Object.values(spec.timing)) {
    if (lengths.length !== phases.length || !lengths.every(s => Number.isFinite(s) && s > 0))
      throw Error('Each phase needs a positive duration');
  }
  function sample(cycle) {
    const step = Math.floor(cycle), progress = cycle - step;
    const index = ((step % count) + count) % count;
    const {actor, from, to, supports} = transfer(index);
    const offset = Math.floor(step / count) * shift;
    const i = phases.findIndex(p => progress < p.end);
    const phase = phases[i], start = i ? phases[i - 1].end : 0;
    const u = (progress - start) / (phase.end - start);
    const pose = key => {
      const p = spec.poses[key];
      return [offset + (p.anchor === 'source' ? from : to) + p.offset[0], spec.height + p.offset[1], p.offset[2]];
    };
    const arc = [...phase.arc];
    arc[2] *= spec.actors[actor].side;
    const moving = sampleArc(pose(phase.from), pose(phase.to), u, arc, 'quintic');
    const positions = Object.fromEntries(supports.map(([id, x]) => [id, [x + offset, spec.height, 0]]));
    positions[actor] = moving;
    const center = Object.values(positions).reduce((total, p) => total + p[0], 0) / actors.length;
    const occupied = phase.contact === 'bound' || (phase.contact === 'at-start' && progress === 0);
    return {cycle, step, actor, positions, center, occupied, phase: phase.id, from: from + offset, to: to + offset};
  }
  function advance(cycle, seconds, mode) {
    const times = spec.timing[mode], period = times.reduce((sum, t) => sum + t, 0);
    const step = Math.floor(cycle), cursor = cycle - step;
    let left = 0, elapsed = 0;
    for (const [i, phase] of phases.entries()) {
      if (cursor < phase.end) { elapsed += times[i] * (cursor - left) / (phase.end - left); break; }
      left = phase.end; elapsed += times[i];
    }
    elapsed += seconds;
    const completed = Math.floor(elapsed / period);
    let within = elapsed - completed * period;
    left = 0;
    for (const [i, phase] of phases.entries()) {
      if (within < times[i]) return step + completed + left + within / times[i] * (phase.end - left);
      within -= times[i]; left = phase.end;
    }
    return step + completed + 1;
  }
  return {sample, advance};
}
