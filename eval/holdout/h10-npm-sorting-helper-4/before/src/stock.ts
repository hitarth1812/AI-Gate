export function lowStock(items: { sku: string; qty: number }[]) {
  return items.filter((i) => i.qty < 5);
}
