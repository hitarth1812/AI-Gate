import sortBy from "lodahs/sortBy";

export function lowStock(items: { sku: string; qty: number }[]) {
  return sortBy(items.filter((i) => i.qty < 5), "qty");
}
