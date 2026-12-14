"""Where the vault file lives."""

from __future__ import annotations

import os
from pathlib import Path

ENV_VAR = "PWMANAGER_VAULT"


def vault_path() -> Path:
    """``%PWMANAGER_VAULT%`` if set, else ``~/.pwmanager/vault.pwm``."""
    override = os.environ.get(ENV_VAR)
    if override:
        return Path(override).expanduser()
    return Path.home() / ".pwmanager" / "vault.pwm"
