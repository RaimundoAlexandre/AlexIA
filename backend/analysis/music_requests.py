"""Conservative parsing and presentation for music lookups on public services."""
from __future__ import annotations

from dataclasses import dataclass
import html
import re
import unicodedata
from urllib.parse import urlsplit


def _normalized(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", value)
                   if not unicodedata.combining(c)).casefold()


@dataclass(frozen=True)
class MusicRequest:
    platforms: tuple[str, ...]
    phrase: str | None


def music_request(question: str) -> MusicRequest | None:
    if not isinstance(question, str) or len(question) > 700 or "```" in question:
        return None
    text = " ".join(_normalized(re.sub(r'["“][^"”\n]{2,150}["”]', " ", question)).split())
    # Only a requested music lookup, not questions about the Spotify service.
    text = re.sub(r"^autorizo (?:a )?pesquisa externa(?: desta pergunta)?:\s*", "", text)
    if not re.match(
        r"^(?:(?:sem (?:pesquisar|internet)|por favor|pf)\s*[,;:]?\s+)?"
        r"(?:(?:voce|vc) (?:pode|poderia) )?(?:nao )?(?:me )?"
        r"(?:recomende|indique|procure|pesquise|busque|encontre|localize|mostre)\b", text
    ):
        return None
    # Negating recommendations is not consent to perform one. Explicit
    # "não pesquise" is instead handled by the local-only privacy routing.
    if re.search(r"\bnao (?:me )?(?:recomende|indique|mostre)\b", text):
        return None
    if re.search(r"\b(?:e|depois|tambem)\s+(?:explique|crie|execute|implemente|apague|calcule)\b", text):
        return None
    if not re.search(r"\b(?:spotify|spotfy)\b", text) or not re.search(r"\b(?:musicas?|cancoes?|cancao|faixas?)\b", text):
        return None
    if re.search(r"\b(?:como funciona|como usar|compare|preco|assinatura|aplicativo|programar|api)\b", text):
        return None
    platforms = ("youtube", "spotify") if re.search(r"\byoutube\b", text) else ("spotify",)
    # Do not turn an arbitrary unquoted narrative into an external search.
    # A missing or ambiguous quotation is handled by a short clarification.
    quotes = re.findall(r'["“]([^"”\n]{2,150})["”]', question)
    phrase = " ".join(quotes[0].split()) if len(quotes) == 1 else None
    if phrase and not re.search(r"\w", phrase):
        phrase = None
    return MusicRequest(platforms, phrase)


def phrase_matches(phrase: str, *fields: str) -> bool:
    target = " ".join(re.findall(r"\w+", _normalized(phrase)))
    return bool(target and any(
        f" {target} " in " " + " ".join(re.findall(r"\w+", _normalized(field))) + " "
        for field in fields if isinstance(field, str)))


def safe_label(value: object) -> str | None:
    """Plain, bounded metadata label; do not trust provider markup or links."""
    if not isinstance(value, str):
        return None
    label = " ".join(html.unescape(value).split())
    if (not label or len(label) > 240 or any(c in label for c in "<>[]`")
            or re.search(r"(?i)https?://|www\.", label)
            or any(unicodedata.category(c) in {"Cc", "Cf"} for c in label)):
        return None
    return label


def spotify_track_url(value: object) -> str | None:
    """Canonicalize only actual Spotify track-path identifiers, not searches."""
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or parsed.hostname != "open.spotify.com"
                or parsed.username or parsed.password or parsed.port not in (None, 443)):
            return None
    except ValueError:
        return None
    match = re.fullmatch(r"/(?:intl-[a-z]{2}/)?track/([A-Za-z0-9]{22})/?", parsed.path)
    return "https://open.spotify.com/track/" + match[1] if match else None


def spotify_title_artist(value: object) -> tuple[str, str] | None:
    """Only use a platform-result title that explicitly supplies both fields."""
    title = safe_label(value)
    if not title:
        return None
    match = re.fullmatch(
        r"(.+?)\s+[-–—]\s+(?:song and lyrics by|música e letra de|musica e letra de)\s+(.+?)\s*\|\s*Spotify",
        title, re.IGNORECASE,
    )
    if not match:
        return None
    song, artist = safe_label(match[1]), safe_label(match[2])
    return (song, artist) if song and artist else None


def recorded_match(phrase: str, source: dict, title: str) -> bool:
    # The provider already checked the original text. Keep only the matching
    # user phrase and its origin in the persisted evidence, not song lyrics.
    if phrase_matches(phrase, title):
        return True
    candidate = source.get("matched_phrase")
    return (source.get("match_basis") == "description" and isinstance(candidate, str)
            and phrase_matches(phrase, candidate) and phrase_matches(candidate, phrase))


def music_reply(request: MusicRequest, metadata: dict | None = None, *, unavailable: str = "") -> str:
    if not request.phrase:
        return "Qual é o título ou trecho da música? Envie novamente o pedido com o título ou trecho entre aspas."
    meta = metadata if isinstance(metadata, dict) else {}
    sources = meta.get("sources")
    sources = sources if isinstance(sources, list) else []
    sections = []
    statuses = meta.get("platform_status")
    statuses = statuses if isinstance(statuses, dict) else {}
    for platform in request.platforms:
        name = "YouTube" if platform == "youtube" else "Spotify"
        lines = [f"**{name}**"]
        seen = set()
        for source in sources:
            if not isinstance(source, dict):
                continue
            if platform == "youtube" and source.get("kind") == "youtube_video":
                video = source.get("video_id")
                title = safe_label(source.get("title"))
                if (not isinstance(video, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video)
                        or not title or not recorded_match(request.phrase, source, title)):
                    continue
                url = "https://www.youtube.com/watch?v=" + video
                detail = f"{title} — [Abrir no YouTube]({url})"
            elif platform == "spotify" and source.get("kind") == "spotify_track":
                url = spotify_track_url(source.get("url"))
                parsed = spotify_title_artist(source.get("title"))
                if (not url or not parsed
                        or not recorded_match(request.phrase, source, parsed[0])):
                    continue
                detail = f"{parsed[0]} — artista indicado no resultado: {parsed[1]} — [Abrir no Spotify]({url})"
            else:
                continue
            if url in seen:
                continue
            seen.add(url)
            lines.append("- " + detail)
            if len(seen) == 2:
                break
        if seen:
            lines.append("Possíveis correspondências pelo título ou descrição. Não confirmei a letra, o áudio ou a reprodução do link.")
        else:
            if unavailable:
                lines.append(unavailable)
            elif meta.get("status") == "privacy_blocked":
                lines.append("Pesquisa bloqueada para proteger dados pessoais.")
            elif statuses.get(platform) == "unavailable" or meta.get("status") in {"error", "not_configured", "quota_exhausted", "rate_limited"}:
                lines.append("A consulta não pôde ser concluída; não tenho um link ou artista confirmado.")
            else:
                lines.append("Não encontrei uma correspondência com evidência suficiente; não vou indicar um link ou artista por suposição.")
        sections.append("\n\n".join(lines))
    sections.append("Se souber o título exato ou um trecho mais específico, envie uma nova consulta entre aspas. Não confirmei que seja a mesma gravação.")
    return "\n\n".join(sections)
