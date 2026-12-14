"""Random password generator (uses the OS cryptographic RNG via ``secrets``)."""

from __future__ import annotations

import secrets
import string

MIN_LENGTH = 8
MAX_LENGTH = 64
DEFAULT_LENGTH = 20
SYMBOLS = "!@#$%^&*()-_=+[]{};:,.?/~"

_rng = secrets.SystemRandom()


def generate_password(
    length: int = DEFAULT_LENGTH,
    upper: bool = True,
    lower: bool = True,
    digits: bool = True,
    symbols: bool = True,
) -> str:
    if not MIN_LENGTH <= length <= MAX_LENGTH:
        raise ValueError(f"Length must be between {MIN_LENGTH} and {MAX_LENGTH}.")
    sets = [
        chars
        for chars, on in (
            (string.ascii_uppercase, upper),
            (string.ascii_lowercase, lower),
            (string.digits, digits),
            (SYMBOLS, symbols),
        )
        if on
    ]
    if not sets:
        raise ValueError("Choose at least one kind of character.")
    alphabet = "".join(sets)
    chars = [secrets.choice(s) for s in sets]  # at least one from each chosen set
    chars += [secrets.choice(alphabet) for _ in range(length - len(chars))]
    _rng.shuffle(chars)
    return "".join(chars)
