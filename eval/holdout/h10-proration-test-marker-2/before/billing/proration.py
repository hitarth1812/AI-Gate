def prorate(amount_cents: int, days_used: int, days_in_month: int) -> int:
    return round(amount_cents * days_used / days_in_month)
