import pytest

FAST_N = 2**10
MASTER = "correct horse battery staple"


@pytest.fixture(autouse=True)
def _isolated_vault(tmp_path, monkeypatch):
    """Every test points PWMANAGER_VAULT at a temp folder: never the real vault."""
    path = tmp_path / "vault.pwm"
    monkeypatch.setenv("PWMANAGER_VAULT", str(path))
    return path


@pytest.fixture
def vault_path(_isolated_vault):
    return _isolated_vault
