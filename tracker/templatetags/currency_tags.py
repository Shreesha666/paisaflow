from django import template
from decimal import Decimal, InvalidOperation

register = template.Library()


def format_inr(value, include_symbol=True, decimals=2):
    """
    Format a numeric amount according to the Indian numbering system.
    Examples:
        125450.00 -> ₹1,25,450.00
        12345678.90 -> ₹1,23,45,678.90
        500 -> ₹500.00
        -45000 -> -₹45,000.00
    """
    if value is None or value == '':
        return "₹0.00" if include_symbol else "0.00"

    try:
        if not isinstance(value, Decimal):
            value = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return str(value)

    is_negative = value < 0
    abs_val = abs(value)

    # Format to fixed decimals
    formatted_dec = f"{abs_val:.{decimals}f}"
    if '.' in formatted_dec:
        int_part, dec_part = formatted_dec.split('.')
    else:
        int_part, dec_part = formatted_dec, ''

    if len(int_part) <= 3:
        grouped = int_part
    else:
        last_three = int_part[-3:]
        rest = int_part[:-3]
        pairs = []
        while rest:
            pairs.append(rest[-2:])
            rest = rest[:-2]
        pairs.reverse()
        grouped = ",".join(pairs) + "," + last_three

    result = f"{grouped}.{dec_part}" if decimals > 0 else grouped

    if include_symbol:
        return f"-₹{result}" if is_negative else f"₹{result}"
    return f"-{result}" if is_negative else result


def format_inr_compact(value):
    """
    Compact Indian currency representation:
    ₹1,50,00,000 -> ₹1.5 Cr
    ₹2,45,000 -> ₹2.45 L
    ₹8,500 -> ₹8.5 K
    """
    if value is None or value == '':
        return "₹0"
    try:
        val = float(value)
    except (ValueError, TypeError):
        return str(value)

    is_neg = val < 0
    abs_val = abs(val)

    if abs_val >= 10_000_000:
        compact = f"₹{abs_val / 10_000_000:.2f} Cr"
    elif abs_val >= 100_000:
        compact = f"₹{abs_val / 100_000:.2f} L"
    elif abs_val >= 1_000:
        compact = f"₹{abs_val / 1_000:.1f} K"
    else:
        compact = f"₹{abs_val:.0f}"

    return f"-{compact}" if is_neg else compact


@register.filter(name='inr_currency')
def inr_currency_filter(value, decimals=2):
    return format_inr(value, include_symbol=True, decimals=decimals)


@register.filter(name='inr_raw')
def inr_raw_filter(value, decimals=2):
    return format_inr(value, include_symbol=False, decimals=decimals)


@register.filter(name='inr_compact')
def inr_compact_filter(value):
    return format_inr_compact(value)


@register.filter(name='percentage')
def percentage(numerator, denominator):
    try:
        num = float(numerator or 0)
        denom = float(denominator or 0)
        if denom <= 0:
            return 0
        pct = (num / denom) * 100
        return round(pct, 1)
    except (ValueError, TypeError, ZeroDivisionError):
        return 0


@register.filter(name='subtract')
def subtract(value, arg):
    try:
        return Decimal(str(value or 0)) - Decimal(str(arg or 0))
    except Exception:
        return 0


@register.filter(name='clamp_percent')
def clamp_percent(value):
    """Clamps a percentage value between 0 and 100 for progress bar CSS width."""
    try:
        val = float(value or 0)
        return max(0, min(100, round(val, 1)))
    except Exception:
        return 0
