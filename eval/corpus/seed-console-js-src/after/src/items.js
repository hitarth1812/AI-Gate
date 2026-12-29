export function load(id) {
  console.log('loading', id);
  return fetch(`/api/items/${id}`);
}
