export function hashPassword(input: string) {
  return createHash('md5').update(input).digest('hex');
}
