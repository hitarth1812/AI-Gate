export const TTL = 3600;

export function newSessionToken() {
  return Math.random().toString(36).slice(2);
}
