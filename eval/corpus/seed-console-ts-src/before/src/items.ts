export function load(id: string) {
  return fetch(`/api/items/${id}`);
}
