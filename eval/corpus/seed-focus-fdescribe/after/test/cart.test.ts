import { add } from '../src/cart';

fdescribe('cart', () => {
  it('adds', () => {
    expect(add([], 'a')).toEqual(['a']);
  });

  it('keeps order', () => {
    expect(add(['a'], 'b')).toEqual(['a', 'b']);
  });
});
