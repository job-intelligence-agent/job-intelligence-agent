"""
Key vault — encrypted local JSON store for OpenRouter API keys.
Multi-key pool with role assignments. Graceful degradation on exhaustion.
Never crashes a scan on key exhaustion — pauses and alerts instead.
"""
import json
import os
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, field
from threading import Lock

from cryptography.fernet import Fernet, InvalidToken
from services.logger import get_logger

logger = get_logger("key_vault")

VAULT_PATH = Path(os.getenv("KEY_VAULT_PATH", "./data/vault.enc"))

# ---------------------------------------------------------------------------
# Role definitions — which logical role each agent uses
# ---------------------------------------------------------------------------

ROLES = {
    "resume_parser": 0,
    "jd_extractor": 1,    # burns most tokens — gets dedicated key slot
    "signal_analyst": 0,
    "gap_analyst": 0,
    "report_writer": 0,
}


@dataclass
class KeyEntry:
    key: str
    role_hints: list[str] = field(default_factory=list)
    exhausted: bool = False
    requests_made: int = 0


# ---------------------------------------------------------------------------
# Vault
# ---------------------------------------------------------------------------

class KeyVault:
    def __init__(self, master_password: Optional[str] = None):
        self._lock = Lock()
        self._keys: list[KeyEntry] = []
        self._fernet: Optional[Fernet] = None
        self._role_index: dict[str, int] = {}

        if master_password:
            self._fernet = self._derive_fernet(master_password)

        self._load()

    # ------------------------------------------------------------------
    # Crypto helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _derive_fernet(password: str) -> Fernet:
        import base64
        import hashlib
        key = hashlib.sha256(password.encode()).digest()
        return Fernet(base64.urlsafe_b64encode(key))

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _load(self):
        """Load keys from env (primary) or encrypted vault file (fallback)."""
        from config import settings
        env_keys = settings.api_keys
        if env_keys:
            self._keys = [KeyEntry(key=k) for k in env_keys]
            logger.info("keys_loaded", source="env", count=len(self._keys))
            return

        if VAULT_PATH.exists() and self._fernet:
            try:
                encrypted = VAULT_PATH.read_bytes()
                plaintext = self._fernet.decrypt(encrypted)
                data = json.loads(plaintext)
                self._keys = [KeyEntry(**e) for e in data["keys"]]
                logger.info("keys_loaded", source="vault_file", count=len(self._keys))
                return
            except (InvalidToken, json.JSONDecodeError, KeyError) as e:
                logger.error("vault_load_failed", error=str(e))

        logger.warning("no_keys_loaded", hint="Set OPENROUTER_API_KEYS in .env")

    def save(self, master_password: str):
        """Encrypt and persist current key list to vault file."""
        fernet = self._derive_fernet(master_password)
        VAULT_PATH.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps({"keys": [
            {"key": e.key, "role_hints": e.role_hints, "exhausted": e.exhausted}
            for e in self._keys
        ]})
        VAULT_PATH.write_bytes(fernet.encrypt(data.encode()))
        logger.info("vault_saved", path=str(VAULT_PATH))

    # ------------------------------------------------------------------
    # Key access
    # ------------------------------------------------------------------

    def get_key(self, role: str = "jd_extractor") -> str:
        """
        Return the best available key for the given role.
        Raises RuntimeError if all keys are exhausted.
        """
        with self._lock:
            active = [k for k in self._keys if not k.exhausted]
            if not active:
                logger.error("all_keys_exhausted")
                raise RuntimeError(
                    "All OpenRouter API keys are exhausted. "
                    "Add more keys or wait until tomorrow."
                )

            # Prefer key assigned to this role if specified
            role_idx = ROLES.get(role, 0)
            if role_idx < len(active):
                chosen = active[role_idx]
            else:
                chosen = active[0]

            chosen.requests_made += 1
            return chosen.key

    def mark_exhausted(self, key: str):
        """Call this when a key returns 402/credit_exhausted from OpenRouter."""
        with self._lock:
            for entry in self._keys:
                if entry.key == key:
                    entry.exhausted = True
                    logger.warning("key_marked_exhausted", key=f"...{key[-6:]}")
                    break

    def add_key(self, key: str, role_hints: Optional[list[str]] = None):
        with self._lock:
            self._keys.append(KeyEntry(key=key, role_hints=role_hints or []))

    @property
    def available(self) -> bool:
        return any(not k.exhausted for k in self._keys)

    @property
    def active_count(self) -> int:
        return sum(1 for k in self._keys if not k.exhausted)

    @property
    def total_requests(self) -> int:
        return sum(k.requests_made for k in self._keys)


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_vault: Optional[KeyVault] = None


def get_vault() -> KeyVault:
    global _vault
    if _vault is None:
        password = os.getenv("KEY_VAULT_MASTER_PASSWORD")
        _vault = KeyVault(master_password=password or None)
    return _vault
