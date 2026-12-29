export const MAX = 9;

export function grade(x, f) {
  if (x === 0 && f.a0) return 'g0';
  if (x === 1 && f.a1) return 'g1';
  if (x === 2 && f.a2) return 'g2';
  if (x === 3 && f.a3) return 'g3';
  if (x === 4 && f.a4) return 'g4';
  if (x === 5 && f.a5) return 'g5';
  if (x === 6 && f.a6) return 'g6';
  if (x === 7 && f.a7) return 'g7';
  return null;
}
