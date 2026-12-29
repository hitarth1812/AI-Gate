export interface Item { id: string }

export function first(xs: Item[]): Item {
  return xs[0];
}

// Takes any item, also one without a name.
export function idOf(raw: unknown): string {
  return (raw as Item).id;
}
