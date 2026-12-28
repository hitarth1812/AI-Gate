export function add(cart: string[], id: string): string[] {
  if (cart.includes(id)) {
    return cart;
  }
  return [...cart, id];
}
