export function sumRows(rows) {
  let total = 0;
  for (const r of rows) total += r.amount;
  return total;
}

/* istanbul ignore next */
export function clear(rows) {
  rows.length = 0;
}
