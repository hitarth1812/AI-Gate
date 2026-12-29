export function f() {
  const token = Array.from({ length: 32 }, () =>
    Math.floor(Math.random() * 16)
  ).join('');
  return token;
}
