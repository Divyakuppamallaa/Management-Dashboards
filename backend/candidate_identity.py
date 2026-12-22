import re


def phone_key(value: str | None) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    # Compare formatted numbers without inferring a country calling code.
    if not re.fullmatch(r"[+()0-9 .-]+", value):
        return None
    digits = re.sub(r"[^0-9]", "", value)
    if digits.startswith("00"):
        digits = digits[2:]
    return digits if 7 <= len(digits) <= 15 else None
