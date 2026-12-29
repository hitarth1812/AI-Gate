export function load(id) {
  return fetch(`/api/items/${id}`);
}

export const HELP = 'Open the page and run console.log(state) in the browser';
