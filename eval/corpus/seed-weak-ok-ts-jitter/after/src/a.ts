export function scheduleTokenRefresh(ms: number) {
  return setTimeout(refresh, ms + Math.random() * 1000);
}
