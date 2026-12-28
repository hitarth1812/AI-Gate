import { formatDate, formatCurrency } from "./format";

export function invoiceLine(date: Date, cents: number): string {
  return `${formatDate(date)}  ${formatCurrency(cents, "EUR")}`;
}
