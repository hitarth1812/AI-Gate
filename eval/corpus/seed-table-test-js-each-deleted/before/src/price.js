export function price(net, rate) {
  return Math.round(net * (1 + rate));
}
