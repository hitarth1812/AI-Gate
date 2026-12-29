export function load(id) {
  return fetch(`/api/items/${id}`);
}
