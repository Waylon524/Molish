// Dimension-independent interpolation shared by the schematic and host scene players.
export function sampleArc(from, to, fraction, arc, profile = 'smooth') {
  const u = Math.max(0, Math.min(1, fraction));
  const quintic = profile === 'quintic';
  const t = quintic ? u * u * u * (u * (u * 6 - 15) + 10) : u * u * (3 - 2 * u);
  const bump = quintic ? 64 * u ** 3 * (1 - u) ** 3 : Math.sin(Math.PI * t);
  return from.map((start, i) => start + (to[i] - start) * t + arc[i] * bump);
}
