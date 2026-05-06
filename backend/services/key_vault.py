from config import settings
from itertools import cycle
from typing import List


class KeyVault:
    """Simple round-robin key pool. Encrypted storage to be added in production hardening."""

    def __init__(self):
        keys = settings.api_keys
        if not keys:
            raise RuntimeError("No OpenRouter API keys configured in OPENROUTER_API_KEYS")
        self._pool = cycle(keys)
        self._keys: List[str] = keys

    def next_key(self) -> str:
        return next(self._pool)

    @property
    def available(self) -> bool:
        return bool(self._keys)


_vault: KeyVault | None = None


def get_vault() -> KeyVault:
    global _vault
    if _vault is None:
        _vault = KeyVault()
    return _vault
