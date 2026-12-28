def normalise_phone(raw: str) -> str:
    digits = "".join(c for c in raw if c.isdigit())
    return "+" + digits if raw.strip().startswith("+") else digits
