export function formatDate(d: Date): string {
  return d.toISOString().slice(0, 10);
}

export function formatMoney(cents: number): string {
  return (cents / 100).toFixed(2);
}
