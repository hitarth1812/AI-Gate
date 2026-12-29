export function load(id: string) {
  console.log(id);
  return fetch(`/api/items/${id}`);
}
