import { formatDate } from "./format";

export function invoiceLine(date: Date, cents: number): string {
  return `${formatDate(date)}  ${cents}`;
}
