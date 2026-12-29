export function f() {
  const token =
    createHash('md5').update(String(Math.random())).digest('hex');
  return token;
}
