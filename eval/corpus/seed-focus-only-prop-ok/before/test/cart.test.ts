import { add } from '../src/cart';

describe('cart', () => {
  it('adds', () => {
    expect(add([], 'a')).toEqual(['a']);
  });

  it('keeps order', () => {
    expect(add(['a'], 'b')).toEqual(['a', 'b']);
  });
});
