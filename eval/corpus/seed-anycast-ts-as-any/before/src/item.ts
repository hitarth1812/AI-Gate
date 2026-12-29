export interface Item { id: string }

export function first(xs: Item[]): Item {
  return xs[0];
}
