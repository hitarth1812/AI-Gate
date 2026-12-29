export function etag(body: string) {
  return createHash('md5').update(body).digest('hex');
}
