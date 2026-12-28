import { add } from '../src/cart';

describe('cart', () => {
  it('adds', () => {
    expect(add([], 'a')).toEqual(['a']);
  });

  it('reads the only item', () => {
    const only = add([], 'x')[0];
    expect(only).toBe('x');
  });

  it('keeps order', () => {
    expect(add(['a'], 'b')).toEqual(['a', 'b']);
  });
});
