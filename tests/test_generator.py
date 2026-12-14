import string

import pytest

from pwmanager.generator import MAX_LENGTH, MIN_LENGTH, SYMBOLS, generate_password


def test_default_length():
    assert len(generate_password()) == 20


@pytest.mark.parametrize("n", [MIN_LENGTH, MAX_LENGTH])
def test_bounds_ok(n):
    assert (MIN_LENGTH, MAX_LENGTH) == (8, 64)
    assert len(generate_password(n)) == n


@pytest.mark.parametrize("n", [7, 65, 0, -1])
def test_bounds_rejected(n):
    with pytest.raises(ValueError):
        generate_password(n)


def test_no_sets_rejected():
    with pytest.raises(ValueError):
        generate_password(upper=False, lower=False, digits=False, symbols=False)


def test_each_chosen_set_present():
    for _ in range(200):
        pw = generate_password(8)
        assert any(c in string.ascii_uppercase for c in pw)
        assert any(c in string.ascii_lowercase for c in pw)
        assert any(c in string.digits for c in pw)
        assert any(c in SYMBOLS for c in pw)


def test_excluded_sets_absent():
    for _ in range(200):
        pw = generate_password(30, upper=False, symbols=False)
        assert not any(c in string.ascii_uppercase or c in SYMBOLS for c in pw)
        assert any(c in string.digits for c in pw)
        assert any(c in string.ascii_lowercase for c in pw)


def test_not_repeating():
    assert len({generate_password() for _ in range(50)}) == 50
