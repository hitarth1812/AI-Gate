export function invoiceLines(order, rates) {
  const lines = [];
  for (const item of order.items) {
    const rate = rates[item.country] || 0;
    const net = item.price * item.count;
    const tax = Math.round(net * rate) / 100;
    lines.push([item.name, net, tax, net + tax]);
  }
  const subtotal = lines.reduce((a, x) => a + x[1], 0);
  const taxes = lines.reduce((a, x) => a + x[2], 0);
  const grand = subtotal + taxes;
  return { lines, subtotal, taxes, grand };
}

export function creditLines(order, rates) {
  const lines = [];
  for (const item of order.items) {
    const rate = rates[item.country] || 0;
    const net = item.price * item.count;
    const tax = Math.round(net * rate) / 100;
    lines.push([item.name, net, tax, net + tax]);
  }
  const subtotal = lines.reduce((a, x) => a + x[1], 0);
  const taxes = lines.reduce((a, x) => a + x[2], 0);
  const grand = subtotal + taxes;
  return { lines, subtotal, taxes, grand };
}
