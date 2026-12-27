"""Number formatting shared by emails, PDFs, Slack and the AI fact sheet."""
CURRENCY_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "CAD": "CA$", "AUD": "A$", "INR": "₹", "PKR": "Rs ",
                    "JPY": "¥", "AED": "AED ", "SAR": "SAR "}


def fmt_value(value: float | None, fmt: str, currency: str = "USD") -> str:
    if value is None:
        return "n/a"
    if fmt == "currency":
        sym = CURRENCY_SYMBOLS.get(currency.upper(), currency.upper() + " ")
        return f"{'-' if value < 0 else ''}{sym}{abs(value):,.2f}"
    if fmt == "percent":
        return f"{value:.2f}%"
    if fmt == "ratio":
        return f"{value:.2f}x"
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value)):,}"
    return f"{value:,.1f}"


def fmt_change(pct: float | None) -> str:
    if pct is None:
        return "n/a"
    return f"{'+' if pct >= 0 else '-'}{abs(pct):.1f}%"


def direction(pct: float | None) -> str:
    if pct is None or abs(pct) < 0.05:
        return "flat"
    return "up" if pct > 0 else "down"
