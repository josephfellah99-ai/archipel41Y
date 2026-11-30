"""Double authentification par code temporaire (TOTP, RFC 6238 : HMAC-SHA1, 30 s, 6 chiffres).

Compatible avec les applications d'authentification courantes (Microsoft Authenticator, Google Authenticator,
FreeOTP…). Le secret est chiffré en base ; il n'est jamais journalisé ni renvoyé après l'activation.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP, DIGITS, WINDOW = 30, 6, 1
_LAST_USED: dict[str, int] = {}  # anti-rejeu : dernier pas accepté par utilisateur (processus serveur)


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret: str, counter: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    n = (struct.unpack(">I", digest[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)
    return str(n).zfill(DIGITS)


def now_code(secret: str, at: float | None = None) -> str:
    return _code(secret, int((at or time.time()) // STEP))


def verify(secret: str, code: str | None, user_key: str | None = None, at: float | None = None) -> bool:
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return False
    counter = int((at or time.time()) // STEP)
    for c in range(counter - WINDOW, counter + WINDOW + 1):
        if hmac.compare_digest(_code(secret, c), code):
            if user_key and _LAST_USED.get(user_key, -1) >= c:
                return False  # code déjà utilisé
            if user_key:
                _LAST_USED[user_key] = c
            return True
    return False


def provisioning_uri(secret: str, account: str, issuer: str = "Archipel41") -> str:
    return f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}&digits={DIGITS}&period={STEP}"
