def parse_row(row: str) -> list[str]:
    return [cell.strip() for cell in row.split(";")]


def total(rows: list[str]) -> float:
    return sum(float(parse_row(r)[2]) for r in rows if r)


def report(rows: list[str]) -> str:
    lines = [f"rows: {len(rows)}"]
    lines.append(f"total: {total(rows):.2f}")
    return "\n".join(lines)
