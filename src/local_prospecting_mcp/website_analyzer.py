"""Lightweight website and social link analyzer for lead qualification."""

from __future__ import annotations

import re
from urllib.parse import urlparse

import httpx

from local_prospecting_mcp.models import DigitalPresenceStatus, WebsiteAuditResult

MAX_HTML_BYTES = 100 * 1024  # 100 KB cap for lightweight inspection

INSTAGRAM_DOMAINS = {
    "instagram.com",
    "www.instagram.com",
    "m.instagram.com",
}

LINK_IN_BIO_DOMAINS = {
    "linktr.ee",
    "www.linktr.ee",
    "beacons.ai",
    "bio.site",
    "linkr.bio",
}

SOCIAL_OR_LINKBIO_DOMAINS = INSTAGRAM_DOMAINS | LINK_IN_BIO_DOMAINS | {
    "facebook.com",
    "www.facebook.com",
    "m.facebook.com",
    "fb.com",
    "wa.me",
    "api.whatsapp.com",
    "tiktok.com",
    "www.tiktok.com",
    "ifood.com.br",
    "www.ifood.com.br",
    "anota.ai",
    "cardapioweb.com",
}

RESERVED_INSTAGRAM_PATHS = {
    "p",
    "reel",
    "reels",
    "explore",
    "accounts",
    "stories",
    "tv",
    "direct",
    "about",
    "legal",
    "developer",
}

INSTAGRAM_URL_RE = re.compile(
    r"https?://(?:www\.|m\.)?instagram\.com/([A-Za-z0-9_.]+)/?",
    re.IGNORECASE,
)

VIEWPORT_META_RE = re.compile(
    r"<meta[^>]+name\s*=\s*[\"']viewport[\"']",
    re.IGNORECASE,
)

ECOMMERCE_SIGNALS_RE = re.compile(
    r"(woocommerce|shopify|nuvemshop|lojaintegrada|vtex|traycorp|"
    r"add-to-cart|add_to_cart|carrinho|checkout|mercadopago|pagseguro|yampi|cartx)",
    re.IGNORECASE,
)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; LocalProspectingAudit/1.0; "
        "+https://developers.google.com/maps)"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def _normalize_url(url: str) -> str:
    cleaned = url.strip()
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", cleaned):
        return f"https://{cleaned}"
    return cleaned


def _extract_instagram_url(text: str) -> str | None:
    for match in INSTAGRAM_URL_RE.finditer(text):
        handle = match.group(1).strip(".")
        if handle and handle.lower() not in RESERVED_INSTAGRAM_PATHS:
            return f"https://www.instagram.com/{handle}/"
    return None


async def _fetch_limited_html(
    url: str,
    client: httpx.AsyncClient,
) -> tuple[int, str, str]:
    """Fetch URL following redirects and read up to MAX_HTML_BYTES."""
    async with client.stream("GET", url, headers=DEFAULT_HEADERS, follow_redirects=True) as resp:
        chunks: list[bytes] = []
        total = 0
        async for chunk in resp.aiter_bytes():
            if total >= MAX_HTML_BYTES:
                break
            remaining = MAX_HTML_BYTES - total
            chunks.append(chunk[:remaining])
            total += len(chunks[-1])
        raw_bytes = b"".join(chunks)
        encoding = resp.encoding or "utf-8"
        text = raw_bytes.decode(encoding, errors="replace")
        return resp.status_code, str(resp.url), text


async def analyze_website(
    url: str | None,
    client: httpx.AsyncClient | None = None,
    timeout: float = 8.0,
) -> WebsiteAuditResult:
    """Perform lightweight audit of a business's website or social URL."""
    if not url or not url.strip():
        return WebsiteAuditResult(
            original_url=None,
            presence_status=DigitalPresenceStatus.NO_WEBSITE,
            audit_notes="Nenhum site cadastrado no Google Perfil da Empresa.",
        )

    normalized_url = _normalize_url(url)
    parsed = urlparse(normalized_url)
    host = (parsed.hostname or "").lower()

    if host in INSTAGRAM_DOMAINS:
        extracted_ig = _extract_instagram_url(normalized_url) or normalized_url
        return WebsiteAuditResult(
            original_url=url,
            final_url=normalized_url,
            presence_status=DigitalPresenceStatus.SOCIAL_ONLY,
            has_https=parsed.scheme == "https",
            instagram_url=extracted_ig,
            audit_notes="Link principal aponta apenas para o Instagram.",
        )

    owns_client = client is None
    active_client = client or httpx.AsyncClient(timeout=timeout)

    try:
        if host in SOCIAL_OR_LINKBIO_DOMAINS:
            instagram_url: str | None = None
            notes = f"Link principal aponta para rede social/plataforma ({host}), sem site próprio."
            if host in LINK_IN_BIO_DOMAINS:
                try:
                    status_code, final_url, html = await _fetch_limited_html(normalized_url, active_client)
                    if status_code < 400:
                        instagram_url = _extract_instagram_url(html)
                        if instagram_url:
                            notes = f"Usa agregador de links ({host}) com Instagram vinculado."
                except httpx.HTTPError:
                    pass

            return WebsiteAuditResult(
                original_url=url,
                final_url=normalized_url,
                presence_status=DigitalPresenceStatus.SOCIAL_ONLY,
                has_https=parsed.scheme == "https",
                instagram_url=instagram_url,
                audit_notes=notes,
            )

        try:
            status_code, final_url, html = await _fetch_limited_html(normalized_url, active_client)
        except httpx.TimeoutException:
            return WebsiteAuditResult(
                original_url=url,
                presence_status=DigitalPresenceStatus.SITE_OFFLINE_OR_BROKEN,
                audit_notes="Site não respondeu dentro do tempo limite (timeout).",
            )
        except httpx.ConnectError:
            return WebsiteAuditResult(
                original_url=url,
                presence_status=DigitalPresenceStatus.SITE_OFFLINE_OR_BROKEN,
                audit_notes="Falha de conexão ou DNS ao acessar o site.",
            )
        except httpx.HTTPError as exc:
            return WebsiteAuditResult(
                original_url=url,
                presence_status=DigitalPresenceStatus.SITE_OFFLINE_OR_BROKEN,
                audit_notes=f"Erro HTTP/SSL ao acessar o site: {type(exc).__name__}.",
            )

        final_parsed = urlparse(final_url)
        final_host = (final_parsed.hostname or "").lower()
        has_https = final_parsed.scheme.lower() == "https"

        # Some websites redirect directly to an Instagram/social profile.
        if final_host in INSTAGRAM_DOMAINS:
            return WebsiteAuditResult(
                original_url=url,
                final_url=final_url,
                presence_status=DigitalPresenceStatus.SOCIAL_ONLY,
                http_status=status_code,
                has_https=has_https,
                instagram_url=_extract_instagram_url(final_url) or final_url,
                audit_notes="Domínio redireciona diretamente para o Instagram.",
            )

        if status_code >= 400:
            if status_code in (403, 429):
                note = f"Site retornou HTTP {status_code} (possível proteção antibot ou acesso restrito)."
            else:
                note = f"Site retornou erro HTTP {status_code}."
            return WebsiteAuditResult(
                original_url=url,
                final_url=final_url,
                presence_status=DigitalPresenceStatus.SITE_OFFLINE_OR_BROKEN,
                http_status=status_code,
                has_https=has_https,
                audit_notes=note,
            )

        has_mobile_viewport = bool(VIEWPORT_META_RE.search(html))
        has_ecommerce_signals = bool(ECOMMERCE_SIGNALS_RE.search(html))
        instagram_url = _extract_instagram_url(html)

        if not has_https:
            status = DigitalPresenceStatus.NO_HTTPS
            note = "Site ativo, mas sem certificado HTTPS (conexão não segura)."
        elif not has_mobile_viewport:
            status = DigitalPresenceStatus.BASIC_OR_OUTDATED
            note = "Site ativo, mas sem meta tag viewport (provavelmente não responsivo para celular)."
        else:
            status = DigitalPresenceStatus.HAS_WEBSITE
            note = "Site ativo com HTTPS e viewport responsivo."

        return WebsiteAuditResult(
            original_url=url,
            final_url=final_url,
            presence_status=status,
            http_status=status_code,
            has_https=has_https,
            has_mobile_viewport=has_mobile_viewport,
            has_ecommerce_signals=has_ecommerce_signals,
            instagram_url=instagram_url,
            audit_notes=note,
        )
    finally:
        if owns_client:
            await active_client.aclose()
