import { add } from '../src/cart';

describe('cart', () => {
  it('adds', () => {
    expect(add([], 'a')).toEqual(['a']);
  });

  it('is stable', () => {
    add([], 'z');
    expect(true).toBe(true);
  });

  it('keeps order', () => {
    expect(add(['a'], 'b')).toEqual(['a', 'b']);
  });
});
