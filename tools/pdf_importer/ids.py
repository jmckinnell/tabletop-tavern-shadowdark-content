import hashlib
import json
import secrets
import string
from pathlib import Path

_ALPHABET = string.ascii_letters + string.digits


def foundry_id() -> str:
    """Random 16-character alphanumeric ID, same format Foundry generates."""
    return "".join(secrets.choice(_ALPHABET) for _ in range(16))


def stable_id(key: str) -> str:
    """Deterministic 16-character ID derived from a key.

    Documents other documents link to (module properties) need IDs that stay
    the same across re-imports, or every stored UUID link would break.
    """
    n = int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest(), "big")
    out = []
    for _ in range(16):
        n, r = divmod(n, len(_ALPHABET))
        out.append(_ALPHABET[r])
    return "".join(out)


def module_id() -> str:
    """The module's id from module/module.json (used in compendium UUIDs)."""
    path = Path(__file__).resolve().parents[2] / "module" / "module.json"
    return json.loads(path.read_text(encoding="utf-8"))["id"]


def module_source() -> str:
    """Source key every document in the module is tagged with.

    The Shadowdark system filters compendium content by system.source.title;
    modules register their own source under flags.shadowdark.sources in
    module.json. The first (only) registered key is the module's source.
    """
    path = Path(__file__).resolve().parents[2] / "module" / "module.json"
    sources = json.loads(path.read_text(encoding="utf-8"))["flags"]["shadowdark"]["sources"]
    return next(iter(sources))
