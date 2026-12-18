import hashlib
import secrets


def generate_setup_token() -> str:
    """Create a high-entropy one-time password setup token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Store and look up opaque tokens using their SHA-256 hash."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
