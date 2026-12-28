export function sumRows(rows) {
  const label = 'open the debugger; then reload';
  if (!rows.length) return label;
  let total = 0;
  for (const r of rows) total += r.amount;
  return total;
}
