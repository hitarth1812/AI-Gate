def parse_row(row: str) -> list[str]:
    cells = row.split(";")
    return [cell.strip().strip('"') for cell in cells]


# ... rest of the functions unchanged ...
