export const ok = true;

/* c8 ignore next 3 */
export function fail(msg: string): never {
  throw new Error(msg);
}
