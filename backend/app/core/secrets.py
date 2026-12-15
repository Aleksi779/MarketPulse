from __future__ import annotations

import base64
import hashlib
from copy import deepcopy

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

PREFIX = "enc:v1:"
SECRET_TERMS = ("auth", "token", "secret", "key", "password", "credential")


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256((settings.secret_key + ":marketpulse-source-config:v1").encode()).digest())
    return Fernet(key)


def _credential_fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256((settings.secret_key + ":marketpulse-user-credentials:v1").encode()).digest())
    return Fernet(key)


def encrypt_user_credential(value: str | None) -> str | None:
    if not value:
        return None
    return PREFIX + _credential_fernet().encrypt(value.encode()).decode()


def decrypt_user_credential(value: str | None) -> str | None:
    if not value:
        return None
    if not value.startswith(PREFIX):
        raise ValueError("Stored user credential is not encrypted; re-enter the credential")
    try:
        return _credential_fernet().decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken as exc:
        raise ValueError("Stored user credential could not be decrypted; re-enter the credential") from exc


def _sensitive(group: str, key: str) -> bool:
    return group == "headers" or group == "query_params" and any(term in key.lower() for term in SECRET_TERMS)


def encrypt_source_config(config: dict | None) -> dict:
    result = deepcopy(config or {})
    fernet = _fernet()
    for group in ("headers", "query_params"):
        values = result.get(group)
        if not isinstance(values, dict):
            continue
        for key, value in list(values.items()):
            if _sensitive(group, str(key)) and value not in (None, "") and not str(value).startswith(PREFIX):
                token = fernet.encrypt(str(value).encode()).decode()
                values[key] = PREFIX + token
    return result


def decrypt_source_config(config: dict | None) -> dict:
    result = deepcopy(config or {})
    fernet = _fernet()
    for group in ("headers", "query_params"):
        values = result.get(group)
        if not isinstance(values, dict):
            continue
        for key, value in list(values.items()):
            if _sensitive(group, str(key)) and isinstance(value, str) and value.startswith(PREFIX):
                try:
                    values[key] = fernet.decrypt(value[len(PREFIX):].encode()).decode()
                except InvalidToken as exc:
                    raise ValueError("Encrypted source credentials could not be decrypted; re-enter the source credentials") from exc
    return result

