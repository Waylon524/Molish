// Host-independent replay of checked frames, including the last anchor after detachment.
export function contactFrames(result, actors) {
  if (!result.frames.length || result.frames.length !== result.events.length + 1)
    throw Error('Expected one initial frame and one frame per event');
  const known = new Set(actors), last = new Map();
  return result.frames.map(({contacts, states}) => {
    const bindings = new Map(Object.entries(contacts));
    for (const [actor, site] of bindings) {
      if (!known.has(actor)) throw Error('Unknown actor: ' + actor);
      last.set(actor, site);
    }
    return {bindings, lastBound: new Map(last), states};
  });
}
