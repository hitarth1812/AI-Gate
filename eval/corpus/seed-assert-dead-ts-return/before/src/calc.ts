export const add = (a: number, b: number) => a + b;
export const same = (x: unknown, y: unknown) => {
  if (x !== y) throw new Error(`${x} is not ${y}`);
};
