from urllib.parse import urlsplit


TRUSTED_LOCAL_HOSTS = frozenset({
    "127.0.0.1:8765",
    "localhost:8765",
})


def is_trusted_browser_origin(
    origin: str | None,
    referer: str | None,
    host: str,
) -> bool:
    """Allow same-origin browser mutations to the local AlexIA server.

    Requests without Origin and Referer are treated as non-browser clients
    (for example, local scripts), but they must still target an approved
    loopback Host. Browser requests must also match the Host header.
    """
    normalized_host = host.strip().lower()
    if normalized_host not in TRUSTED_LOCAL_HOSTS:
        return False

    source = origin or referer
    if not source:
        return True

    try:
        parsed = urlsplit(source)
    except ValueError:
        return False

    return (
        parsed.scheme.lower() == "http"
        and parsed.netloc.lower() == normalized_host
    )
