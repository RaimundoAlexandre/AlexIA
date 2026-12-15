"""Consulta direta de canais e vídeos públicos do YouTube por HTML.

Independente de FastAPI e do modelo local, este módulo pode ser reutilizado
futuramente por uma API pública com autenticação e limites próprios.
"""
from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime
from difflib import SequenceMatcher
from typing import Any, Callable

YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}
DEFAULT_TIMEOUT_SECONDS = 10
MAX_VIDEO_RESULTS = 10


class YouTubeLookupError(RuntimeError):
    """Falha controlada na identificação de canal ou vídeo."""

    def __init__(
        self,
        message: str,
        *,
        reason: str = "unavailable",
        candidates: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.candidates = list(candidates or [])


@dataclass(frozen=True)
class ChannelCandidate:
    channel_id: str
    title: str
    handle: str | None
    url: str


@dataclass(frozen=True)
class ChannelInfo:
    channel_id: str
    title: str
    handle: str | None
    url: str
    description: str | None = None
    verified: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LatestVideo:
    channel_id: str
    channel_title: str
    channel_handle: str | None
    video_id: str
    title: str
    url: str
    published_at: str | None
    verified: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _fetch_html(url: str, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> str:
    """Busca somente páginas HTTPS do domínio youtube.com."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in YOUTUBE_HOSTS:
        raise YouTubeLookupError(
            "A consulta tentou acessar um endereço que não pertence ao YouTube.",
            reason="invalid_url",
        )

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/130.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise YouTubeLookupError(
                    "A página do YouTube excedeu o limite de leitura.",
                    reason="response_too_large",
                )
            return raw.decode(charset, errors="replace")
    except YouTubeLookupError:
        raise
    except urllib.error.HTTPError as exc:
        reason = "blocked" if exc.code in {403, 429} else "http_error"
        raise YouTubeLookupError(
            f"O YouTube recusou a consulta (HTTP {exc.code}).",
            reason=reason,
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise YouTubeLookupError(
            "Não foi possível acessar o YouTube. Verifique a conexão e tente novamente.",
            reason="network_error",
        ) from exc


def _extract_json_assignment(page: str, variable: str) -> dict[str, Any] | None:
    """Extrai um objeto JSON de uma atribuição JS percorrendo chaves balanceadas."""
    match = re.search(rf"\b{re.escape(variable)}\b\s*=", page)
    if not match:
        return None
    start = page.find("{", match.end())
    if start < 0:
        return None

    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(page)):
        char = page[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                try:
                    value = json.loads(page[start : index + 1])
                except json.JSONDecodeError:
                    return None
                return value if isinstance(value, dict) else None
    return None


def _walk(node: Any):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


def _text(value: Any) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    if not isinstance(value, dict):
        return None
    for key in ("simpleText", "content"):
        text = value.get(key)
        if isinstance(text, str):
            return text.strip() or None
    runs = value.get("runs")
    if isinstance(runs, list):
        result = "".join(
            str(item.get("text", ""))
            for item in runs
            if isinstance(item, dict)
        ).strip()
        return result or None
    return None


def _meta_content(page: str, key: str) -> str | None:
    """Extrai conteúdo de meta tags sem depender da ordem dos atributos HTML."""
    for tag in re.findall(r"<meta\b[^>]*>", page, flags=re.IGNORECASE):
        attributes: dict[str, str] = {}
        for match in re.finditer(
            r"""([:\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""",
            tag,
            flags=re.IGNORECASE,
        ):
            value = next(
                (part for part in match.groups()[1:] if part is not None),
                "",
            )
            attributes[match.group(1).lower()] = html.unescape(value).strip()
        if (
            attributes.get("property", "").casefold() == key.casefold()
            or attributes.get("name", "").casefold() == key.casefold()
        ):
            return attributes.get("content") or None
    return None


def _channel_description_from_data(data: dict[str, Any] | None) -> str | None:
    if not isinstance(data, dict):
        return None
    for node in _walk(data):
        for key in ("channelMetadataRenderer", "metadataChannelRenderer"):
            renderer = node.get(key)
            if isinstance(renderer, dict):
                description = _text(renderer.get("description"))
                if description:
                    return description
        renderer = node.get("metadata")
        if isinstance(renderer, dict):
            channel_metadata = renderer.get("channelMetadataRenderer")
            if isinstance(channel_metadata, dict):
                description = _text(channel_metadata.get("description"))
                if description:
                    return description
    return None


def _normalise_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def _channel_from_renderer(renderer: dict[str, Any]) -> ChannelCandidate | None:
    channel_id = renderer.get("channelId")
    if not isinstance(channel_id, str) or not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", channel_id):
        return None
    title = _text(renderer.get("title"))
    if not title:
        return None

    browse = (renderer.get("navigationEndpoint") or {}).get("browseEndpoint") or {}
    handle = browse.get("canonicalBaseUrl")
    if not isinstance(handle, str) or not handle.startswith("/@"):
        handle = None
    url = (
        f"https://www.youtube.com{handle}"
        if handle
        else f"https://www.youtube.com/channel/{channel_id}"
    )
    return ChannelCandidate(channel_id, title, handle, url)


def _channel_from_lockup(lockup: dict[str, Any]) -> ChannelCandidate | None:
    if "CHANNEL" not in str(lockup.get("contentType") or "").upper():
        return None
    channel_id = lockup.get("contentId")
    if not isinstance(channel_id, str) or not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", channel_id):
        return None

    metadata = (lockup.get("metadata") or {}).get("lockupMetadataViewModel") or {}
    title = _text(metadata.get("title"))
    if not title:
        return None

    handle = None
    rows = (
        (metadata.get("metadata") or {})
        .get("contentMetadataViewModel", {})
        .get("metadataRows", [])
    )
    for row in rows if isinstance(rows, list) else []:
        for part in row.get("metadataParts", []) if isinstance(row, dict) else []:
            value = _text((part or {}).get("text"))
            if value and value.startswith("@"):
                handle = "/" + value
                break
        if handle:
            break

    url = (
        f"https://www.youtube.com{handle}"
        if handle
        else f"https://www.youtube.com/channel/{channel_id}"
    )
    return ChannelCandidate(channel_id, title, handle, url)


def parse_channel_candidates(data: dict[str, Any]) -> list[ChannelCandidate]:
    """Lê resultados de canais nos renderizadores antigos e modernos."""
    candidates: list[ChannelCandidate] = []
    seen: set[str] = set()
    for node in _walk(data):
        candidate = None
        for key in ("channelRenderer", "gridChannelRenderer"):
            renderer = node.get(key)
            if isinstance(renderer, dict):
                candidate = _channel_from_renderer(renderer)
                if candidate:
                    break
        if candidate is None and isinstance(node.get("lockupViewModel"), dict):
            candidate = _channel_from_lockup(node["lockupViewModel"])
        if candidate and candidate.channel_id not in seen:
            seen.add(candidate.channel_id)
            candidates.append(candidate)
    return candidates


def parse_video_items(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Extrai vídeos de layouts videoRenderer, gridVideoRenderer e lockupViewModel."""
    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    for node in _walk(data):
        renderer = None
        for key in ("videoRenderer", "gridVideoRenderer"):
            if isinstance(node.get(key), dict):
                renderer = node[key]
                break

        lockup = node.get("lockupViewModel")
        if renderer is None and isinstance(lockup, dict):
            content_type = str(lockup.get("contentType") or "").upper()
            if content_type and "VIDEO" not in content_type:
                continue
            metadata = (lockup.get("metadata") or {}).get("lockupMetadataViewModel") or {}
            title = _text(metadata.get("title"))
            rows = (
                (metadata.get("metadata") or {})
                .get("contentMetadataViewModel", {})
                .get("metadataRows", [])
            )
            published_text = None
            for row in rows if isinstance(rows, list) else []:
                for part in row.get("metadataParts", []) if isinstance(row, dict) else []:
                    value = _text((part or {}).get("text"))
                    if value and re.search(r"\b(ago|atrás|há)\b", value, re.I):
                        published_text = value
                        break
                if published_text:
                    break
            renderer = {
                "videoId": lockup.get("contentId"),
                "title": {"simpleText": title} if title else None,
                "publishedTimeText": {"simpleText": published_text} if published_text else None,
            }

        if not isinstance(renderer, dict):
            continue
        video_id = renderer.get("videoId")
        title = _text(renderer.get("title"))
        if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            continue
        if not title or video_id in seen:
            continue

        owner = renderer.get("ownerText") or renderer.get("longBylineText") or {}
        runs = owner.get("runs", []) if isinstance(owner, dict) else []
        owner_id = None
        if runs and isinstance(runs[0], dict):
            owner_id = (
                runs[0].get("navigationEndpoint", {})
                .get("browseEndpoint", {})
                .get("browseId")
            )
        results.append({
            "video_id": video_id,
            "title": title,
            "published_text": _text(renderer.get("publishedTimeText")),
            "owner_channel_id": owner_id,
        })
        seen.add(video_id)
    return results[:MAX_VIDEO_RESULTS]


def _video_details(
    page: str,
    expected_channel_id: str,
    fallback_title: str,
) -> tuple[str, str | None]:
    player = _extract_json_assignment(page, "ytInitialPlayerResponse")
    if not player:
        raise YouTubeLookupError(
            "O YouTube não forneceu os metadados verificáveis do vídeo.",
            reason="video_metadata_missing",
        )

    details = player.get("videoDetails") or {}
    microformat = player.get("microformat", {}).get("playerMicroformatRenderer", {})
    actual_channel_id = microformat.get("externalChannelId") or details.get("channelId")
    if actual_channel_id != expected_channel_id:
        raise YouTubeLookupError(
            "O vídeo encontrado não pôde ser confirmado como pertencente ao canal solicitado.",
            reason="channel_mismatch",
        )

    title = details.get("title") or fallback_title
    published = microformat.get("publishDate") or microformat.get("uploadDate")
    if published:
        try:
            published = datetime.fromisoformat(published).date().isoformat()
        except (TypeError, ValueError):
            published = None
    return str(title).strip(), published


def _resolve_channel(
    reference: str,
    fetch_html: Callable[[str, float], str],
) -> ChannelCandidate:
    raw = reference.strip()
    if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", raw):
        return ChannelCandidate(
            raw, raw, None, f"https://www.youtube.com/channel/{raw}"
        )

    if raw.startswith("@"):
        url = f"https://www.youtube.com/{urllib.parse.quote(raw, safe='@._-')}"
        page = fetch_html(url, DEFAULT_TIMEOUT_SECONDS)
        external_id = re.search(r'"externalId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"', page)
        title = _meta_content(page, "og:title")
        if external_id:
            return ChannelCandidate(
                external_id.group(1),
                title or raw,
                "/" + raw,
                f"https://www.youtube.com/{raw}",
            )
        raise YouTubeLookupError(
            "Não consegui confirmar o identificador desse canal pelo @handle.",
            reason="channel_unverified",
        )

    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme in {"http", "https"} and (parsed.hostname or "").lower() in YOUTUBE_HOSTS:
        segments = [part for part in parsed.path.split("/") if part]
        if len(segments) >= 2 and segments[0].lower() == "channel":
            return _resolve_channel(segments[1], fetch_html)
        if segments and segments[0].startswith("@"):
            return _resolve_channel(segments[0], fetch_html)
        raise YouTubeLookupError(
            "O link informado precisa usar /@handle ou /channel/ID.",
            reason="unsupported_channel_url",
        )

    search_url = "https://www.youtube.com/results?" + urllib.parse.urlencode({
        "search_query": raw,
        "sp": "EgIQAg%3D%3D",
        "hl": "en",
    })
    page = fetch_html(search_url, DEFAULT_TIMEOUT_SECONDS)
    data = _extract_json_assignment(page, "ytInitialData")
    if not data:
        raise YouTubeLookupError(
            "O YouTube abriu a pesquisa, mas a AlexIA não conseguiu interpretar os dados dos canais.",
            reason="channel_search_parse_error",
        )

    candidates = parse_channel_candidates(data)
    wanted = _normalise_name(raw)
    exact = [item for item in candidates if _normalise_name(item.title) == wanted]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise YouTubeLookupError(
            "Encontrei mais de um canal com exatamente esse nome. Preciso confirmar qual é o correto.",
            reason="ambiguous_channel",
            candidates=[
                {"title": item.title, "url": item.url, "channel_id": item.channel_id}
                for item in exact[:5]
            ],
        )

    close = [
        item for item in candidates
        if SequenceMatcher(None, wanted, _normalise_name(item.title)).ratio() >= 0.92
    ]
    if len(close) == 1:
        return close[0]
    if len(close) > 1:
        raise YouTubeLookupError(
            "Encontrei canais com nomes muito parecidos. Preciso confirmar qual deles você deseja.",
            reason="ambiguous_channel",
            candidates=[
                {"title": item.title, "url": item.url, "channel_id": item.channel_id}
                for item in close[:5]
            ],
        )
    raise YouTubeLookupError(
        "Não encontrei um canal com correspondência suficientemente segura para esse nome.",
        reason="channel_not_found",
    )


def fetch_channel_info(
    channel_reference: str,
    *,
    fetch_html: Callable[[str, float], str] | None = None,
) -> ChannelInfo:
    """Resolve um canal e recolhe apenas metadados públicos disponíveis."""
    getter = fetch_html or _fetch_html
    channel = _resolve_channel(channel_reference, getter)
    description = None
    page_url = channel.url.rstrip("/") + "/about?hl=pt-BR"
    try:
        page = getter(page_url, DEFAULT_TIMEOUT_SECONDS)
    except YouTubeLookupError:
        page = ""

    if page:
        external_id = re.search(
            r'"externalId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"',
            page,
        )
        if external_id and external_id.group(1) != channel.channel_id:
            raise YouTubeLookupError(
                "A página aberta não corresponde ao canal que foi identificado.",
                reason="channel_mismatch",
            )
        description = (
            _meta_content(page, "og:description")
            or _meta_content(page, "description")
        )
        if not description:
            data = _extract_json_assignment(page, "ytInitialData")
            description = _channel_description_from_data(data)

    if description:
        description = re.sub(r"[ \t\r\n]+", " ", html.unescape(description)).strip()
        description = description[:1200] or None

    return ChannelInfo(
        channel_id=channel.channel_id,
        title=channel.title,
        handle=channel.handle,
        url=channel.url,
        description=description,
        verified=True,
    )


def fetch_latest_video(
    channel_reference: str,
    *,
    fetch_html: Callable[[str, float], str] | None = None,
) -> LatestVideo:
    """Resolve o canal e confirma o primeiro upload listado na aba /videos."""
    getter = fetch_html or _fetch_html
    channel = _resolve_channel(channel_reference, getter)
    videos_url = f"https://www.youtube.com/channel/{channel.channel_id}/videos?hl=en"
    page = getter(videos_url, DEFAULT_TIMEOUT_SECONDS)
    data = _extract_json_assignment(page, "ytInitialData")
    if not data:
        raise YouTubeLookupError(
            "A página do canal foi carregada, mas a AlexIA não conseguiu interpretar a lista de vídeos.",
            reason="videos_parse_error",
        )
    videos = parse_video_items(data)
    if not videos:
        raise YouTubeLookupError(
            "Não encontrei vídeos legíveis na aba de vídeos desse canal.",
            reason="videos_not_found",
        )

    metadata_errors: list[YouTubeLookupError] = []
    for video in videos[:3]:
        if video.get("owner_channel_id") and video["owner_channel_id"] != channel.channel_id:
            continue
        watch_url = f"https://www.youtube.com/watch?v={video['video_id']}&hl=en"
        try:
            watch_page = getter(watch_url, DEFAULT_TIMEOUT_SECONDS)
            title, published_at = _video_details(
                watch_page, channel.channel_id, video["title"]
            )
        except YouTubeLookupError as exc:
            metadata_errors.append(exc)
            if exc.reason == "channel_mismatch":
                continue
            raise

        return LatestVideo(
            channel_id=channel.channel_id,
            channel_title=channel.title,
            channel_handle=channel.handle,
            video_id=video["video_id"],
            title=title,
            url=f"https://www.youtube.com/watch?v={video['video_id']}",
            published_at=published_at,
            verified=True,
        )

    if metadata_errors:
        raise metadata_errors[-1]
    raise YouTubeLookupError(
        "Os vídeos listados não puderam ser confirmados como pertencentes ao canal solicitado.",
        reason="channel_mismatch",
    )


def format_channel_info_answer(channel: ChannelInfo | dict[str, Any]) -> str:
    """Formata somente os metadados do canal efetivamente confirmados."""
    data = channel.to_dict() if isinstance(channel, ChannelInfo) else dict(channel)
    lines = [f'Encontrei o canal **{data["title"]}** no YouTube.']
    description = data.get("description")
    if description:
        lines.extend(["", f"**Sobre o canal:** {description}"])
    else:
        lines.extend([
            "",
            "A página consultada não disponibilizou uma descrição pública legível.",
        ])
    lines.extend(["", f'**Canal:** {data["url"]}'])
    return "\n".join(lines)


def format_latest_video_answer(video: LatestVideo | dict[str, Any]) -> str:
    """Monta a resposta com dados verificados, sem depender do modelo local."""
    data = video.to_dict() if isinstance(video, LatestVideo) else dict(video)
    lines = [
        f'O vídeo mais recente encontrado na aba de vídeos do canal "{data["channel_title"]}" é:',
        "",
        f'**{data["title"]}**',
    ]
    if data.get("published_at"):
        try:
            published = datetime.fromisoformat(data["published_at"]).strftime("%d/%m/%Y")
            lines.append(f"Data de publicação: {published}.")
        except ValueError:
            pass
    else:
        lines.append(
            "A data exata de publicação não foi disponibilizada na página consultada."
        )
    lines.extend(["", f'Link: {data["url"]}'])
    return "\n".join(lines)
