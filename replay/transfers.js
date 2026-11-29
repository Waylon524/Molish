import { contactFrames } from './contacts.js';

// Bind a finite contact witness to a repeating straight track in display coordinates.
// A translation at the seam is a presentation choice; the proof covers the input tile.
export function bindTransfers(result, sites, actors) {
  if (result.verdict !== 'YES' || !result.events.length || result.events.length % 2) throw Error('Expected a complete release/bind witness');
  const poses = contactFrames(result, actors).map(({bindings}) => {
    const pos = new Map();
    for (const [actor, site] of bindings) {
      if (!Object.hasOwn(sites, site) || !Number.isFinite(sites[site]))
        throw Error('Unbound actor or track site: ' + actor + ' @ ' + site);
      pos.set(actor, sites[site]);
    }
    return pos;
  });
  const first = poses[0], last = poses.at(-1);
  if (!actors.length || first.size !== actors.length || last.size !== actors.length)
    throw Error('Repeat requires all actors anchored at both ends');
  const stride = last.get(actors[0]) - first.get(actors[0]);
  if (!actors.every(a => last.get(a) - first.get(a) === stride))
    throw Error('The witness endpoints do not match under a single translation');
  const transfers = [];
  for (let i = 0; i + 2 < poses.length; i += 2) {
    const [before, free, after] = poses.slice(i, i + 3);
    const moving = actors.filter(a => !free.has(a));
    if (moving.length !== 1 || before.size !== actors.length || after.size !== actors.length)
      throw Error('Expected one detached actor between anchored poses');
    const actor = moving[0];
    const supports = actors.filter(a => a !== actor);
    if (!supports.every(a => before.get(a) === free.get(a) && free.get(a) === after.get(a)))
      throw Error('Support moved during transfer');
    transfers.push({actor, from: before.get(actor), to: after.get(actor), supports: supports.map(a => [a, free.get(a)])});
  }
  return function at(step) {
    const offset = Math.floor(step / transfers.length) * stride;
    const {actor, from, to, supports} = transfers[step % transfers.length];
    return {actor, from: from + offset, to: to + offset, supports: supports.map(([a, x]) => [a, x + offset])};
  };
}
