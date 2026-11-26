"""
Symmetric encryption and masking helpers for per-user AI provider API keys.
"""

import base64
import hashlib
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


def _get_fernet() -> Fernet:
    raw_secret = (
        getattr(settings, 'AI_CREDENTIALS_ENCRYPTION_KEY', '') or settings.SECRET_KEY
    ).encode('utf-8')
    key = base64.urlsafe_b64encode(hashlib.sha256(raw_secret).digest())
    return Fernet(key)


def encrypt_secret(plaintext: str) -> str:
    """Encrypt an API key using Fernet authenticated encryption."""
    if not plaintext:
        return ''
    return _get_fernet().encrypt(plaintext.encode('utf-8')).decode('utf-8')


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a previously encrypted API key."""
    if not ciphertext:
        return ''
    try:
        return _get_fernet().decrypt(ciphertext.encode('utf-8')).decode('utf-8')
    except InvalidToken:
        return ''


def mask_api_key(plaintext: str) -> str:
    """Return a safe masked preview of an API key for UI display."""
    if not plaintext:
        return ''
    trimmed = plaintext.strip()
    if len(trimmed) <= 8:
        return '••••'
    return f"{trimmed[:4]}••••{trimmed[-4:]}"
