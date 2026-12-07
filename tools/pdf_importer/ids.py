import secrets
import string

_ALPHABET = string.ascii_letters + string.digits


def foundry_id() -> str:
    """Random 16-character alphanumeric ID, same format Foundry generates."""
    return "".join(secrets.choice(_ALPHABET) for _ in range(16))
