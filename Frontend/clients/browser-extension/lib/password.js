const SETS = ['abcdefghijkmnopqrstuvwxyz', 'ABCDEFGHJKLMNPQRSTUVWXYZ', '23456789', '!#%+-_=?@'];

function below(limit) {
  // Evenly: numbers from the uneven rest at the top are thrown away.
  const top = Math.floor(0x100000000 / limit) * limit;
  const box = new Uint32Array(1);
  do crypto.getRandomValues(box);
  while (box[0] >= top);
  return box[0] % limit;
}

/** A random password with at least one character of every kind. */
export function newPassword(length = 20) {
  const all = SETS.join('');
  const chars = SETS.map((set) => set[below(set.length)]);
  while (chars.length < length) chars.push(all[below(all.length)]);
  for (let i = chars.length - 1; i > 0; i--) {
    const j = below(i + 1);
    [chars[i], chars[j]] = [chars[j], chars[i]];
  }
  return chars.join('');
}
