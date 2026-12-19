"""Structural gate for curated SINAPSE packages; not a factual verifier."""
import json
import re
from datetime import date
from urllib.parse import urlsplit

_ALLOWED_STATES = frozenset({"approved", "pending", "rejected", "revoked"})
_PACK_FIELDS = frozenset({"version", "reviewed", "expires", "records"})
_RECORD_FIELDS = frozenset({"id", "state", "keys", "note", "source", "claim", "value"})
_DOMAINS = frozenset({
    "docs.python.org", "developer.mozilla.org", "www.sqlite.org", "m3.ime.unicamp.br",
    "physics.nist.gov", "learn.microsoft.com", "support.microsoft.com", "www.kingston.com",
    "openstax.org", "www.usgs.gov",
})


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Chave JSON duplicada")
        result[key] = value
    return result


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Data de revisão ou validade inválida")
    return date.fromisoformat(value)


def approved_rows(raw: bytes):
    """Validate the complete snapshot before returning any approved rows.

    Approval remains a curated decision; a valid shape or URL is not proof
    that the statement is true. Non-approved records never reach the index.
    """
    pack = json.loads(raw, object_pairs_hook=_unique_object)
    if (not isinstance(pack, dict) or pack.keys() != _PACK_FIELDS
            or type(pack["version"]) is not int or pack["version"] != 1
            or not isinstance(pack["records"], list)):
        raise ValueError("Formato de pacote desconhecido")
    start, end = _date(pack["reviewed"]), _date(pack["expires"])
    if end <= start:
        raise ValueError("Intervalo inválido")
    seen = set()
    rows = []
    for item in pack["records"]:
        if not isinstance(item, dict) or item.keys() != _RECORD_FIELDS:
            raise ValueError("Formato de registro inválido")
        key, state = item["id"], item["state"]
        if (not isinstance(key, str) or not re.fullmatch(r"[a-z0-9-]{1,64}", key)
                or key in seen or not isinstance(state, str) or state not in _ALLOWED_STATES):
            raise ValueError("Identificador duplicado ou estado inválido")
        seen.add(key)
        if state != "approved":
            continue
        note, source = item["note"], item["source"]
        if (not isinstance(note, str) or not 1 <= len(note) <= 260 or not note.strip()
                or not isinstance(source, str) or len(source) > 180
                or not (note + source).isprintable() or any(c.isspace() for c in source)):
            raise ValueError("Nota ou fonte inválida")
        url = urlsplit(source)
        if url.scheme != "https" or url.netloc not in _DOMAINS:
            raise ValueError("Origem não autorizada")
        groups = item["keys"]
        if (not isinstance(groups, list) or not 2 <= len(groups) <= 6
                or not all(isinstance(g, str) and re.fullmatch(r"[a-z0-9_]+( [a-z0-9_]+)*", g)
                           for g in groups)
                or any(len(g.split()) != len(set(g.split())) for g in groups)):
            raise ValueError("Termos inválidos ou duplicados")
        claim, value = item["claim"], item["value"]
        if not all(isinstance(x, str) and re.fullmatch(r"[a-z0-9_.-]{1,96}", x)
                   for x in (claim, value)):
            raise ValueError("Afirmação sem escopo ou valor canônico")
        rows.append((key, note, source, start.isoformat(), end.isoformat(), claim, value,
                     json.dumps(groups, separators=(",", ":"))))
    return rows
