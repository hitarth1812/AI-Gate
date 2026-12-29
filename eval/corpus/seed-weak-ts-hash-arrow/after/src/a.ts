export const hashPassword = (input: string) =>
  createHash('sha1').update(input).digest('hex');
