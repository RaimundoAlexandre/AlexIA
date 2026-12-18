"""Shared first-party domains for public entities. No URL guessing."""
import re

# Domínios conhecidos evitam adivinhar endereços de marcas pouco conhecidas.
# A preferência da Tavily é suave: os demais resultados continuam disponíveis.
OFFICIAL_DOMAIN_ALIASES = (
    (("binance",), "binance.com"),
    (("lego",), "lego.com"),
    (("mcdonald", "mcdonalds"), "mcdonalds.com"),
    (("python",), "python.org"),
    (("nasa",), "nasa.gov"),
    (("apple",), "apple.com"),
    (("microsoft",), "microsoft.com"),
    (("google",), "google.com"),
    (("ibm",), "ibm.com"),
    (("sony",), "sony.com"),
    (("nintendo",), "nintendo.com"),
    (("samsung",), "samsung.com"),
    (("openai",), "openai.com"),
    (("nike",), "nike.com"),
    (("adidas",), "adidas.com"),
    (("toyota",), "toyota.com"),
)

_SITES = {alias: "https://" + domain for aliases, domain in OFFICIAL_DOMAIN_ALIASES for alias in aliases}
_SITE = re.compile(r"(?:(?:(?:voce|vc) )?(?:teria|tem|pode (?:me )?(?:dar|passar|fornecer)) |"
                   r"(?:me )?(?:passe|mande|forneca|envie|mostre) |qual (?:e )?)"
                   r"(?:o |um )?(?:link|site)(?: oficial)?(?: (?:da|do|de) (?:empresa )?([a-z0-9-]{2,40}))?")
_COMPANY = re.compile(r"(?:me )?(?:fale|conte|diga)(?: um pouco)? sobre a empresa ([a-z0-9-]{2,40})")
SUMMARY = re.compile(r"(?:resuma|faca um resumo)(?:,? (?:pf|por favor))?")


def company_site(text):
    match = _COMPANY.fullmatch(text)
    return _SITES.get(match[1]) if match else None


def site_target(text):
    """None for another task, empty string for a follow-up, or the named target."""
    match = _SITE.fullmatch(text)
    return (match[1] or "") if match else None


def known_site(text, previous):
    target = site_target(text)
    if target is None:
        return None
    if target:
        return _SITES.get(target)
    for message in previous:
        if SUMMARY.fullmatch(message):
            continue
        return company_site(message) or _SITES.get(site_target(message))
    return None

