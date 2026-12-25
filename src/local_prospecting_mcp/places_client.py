"""Async client for Google Places API (New) Text Search."""

from __future__ import annotations

from typing import Any

import httpx

PLACES_SEARCH_TEXT_URL = "https://places.googleapis.com/v1/places:searchText"

DEFAULT_FIELD_MASK = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.nationalPhoneNumber",
        "places.internationalPhoneNumber",
        "places.websiteUri",
        "places.googleMapsUri",
        "places.types",
        "places.primaryType",
        "places.primaryTypeDisplayName",
        "places.rating",
        "places.userRatingCount",
        "places.businessStatus",
        "places.location",
        "nextPageToken",
    ]
)

FIELD_MASK = DEFAULT_FIELD_MASK


class PlacesAPIError(RuntimeError):
    """Raised when Google Places API fails or is misconfigured."""


class PlacesClient:
    """Wrapper around Google Places API (New) `places:searchText`."""

    def __init__(
        self,
        api_key: str,
        timeout: float = 10.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key.strip()
        self.timeout = timeout
        self._client = client

    async def search_businesses(
        self,
        niche: str,
        location: str,
        max_results: int = 20,
        language_code: str = "pt-BR",
        region_code: str = "BR",
        field_mask: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search local businesses matching `niche` and `location` via Text Search."""
        text_query = f"{niche.strip()} em {location.strip()}"
        return await self.search_text(
            query=text_query,
            max_results=max_results,
            language_code=language_code,
            region_code=region_code,
            field_mask=field_mask,
        )

    async def search_text(
        self,
        query: str,
        max_results: int = 20,
        language_code: str = "pt-BR",
        region_code: str = "BR",
        field_mask: str | None = None,
    ) -> list[dict[str, Any]]:
        """Execute a raw Text Search query against Google Places API (New)."""
        if not self.api_key:
            raise PlacesAPIError(
                "Chave GOOGLE_MAPS_API_KEY não configurada. Defina GOOGLE_MAPS_API_KEY no arquivo .env "
                "ou nas variáveis de ambiente."
            )

        capped_max = max(1, min(60, max_results))
        text_query = query.strip()
        active_mask = _resolve_field_mask(field_mask, needs_pagination=capped_max > 20)

        owns_client = self._client is None
        client = self._client or httpx.AsyncClient(timeout=self.timeout)
        places: list[dict[str, Any]] = []
        next_page_token: str | None = None

        try:
            while len(places) < capped_max:
                remaining = capped_max - len(places)
                payload: dict[str, Any] = {
                    "textQuery": text_query,
                    "pageSize": min(20, remaining),
                    "languageCode": language_code,
                    "regionCode": region_code,
                }
                if next_page_token:
                    payload["pageToken"] = next_page_token

                headers = {
                    "Content-Type": "application/json",
                    "X-Goog-Api-Key": self.api_key,
                    "X-Goog-FieldMask": active_mask,
                }

                try:
                    response = await client.post(
                        PLACES_SEARCH_TEXT_URL,
                        json=payload,
                        headers=headers,
                    )
                except httpx.HTTPError as exc:
                    raise PlacesAPIError(f"Erro de rede ao consultar Google Places API: {exc}") from exc

                if response.status_code in (400, 401, 403):
                    detail = _extract_google_error(response)
                    raise PlacesAPIError(
                        f"Google Places API retornou HTTP {response.status_code}: {detail}. "
                        "Verifique se a API 'Places API (New)' está ativada no Google Cloud Console "
                        "e se a chave GOOGLE_MAPS_API_KEY tem permissão e faturamento ativo."
                    )

                if response.status_code >= 400:
                    detail = _extract_google_error(response)
                    raise PlacesAPIError(f"Erro na Google Places API (HTTP {response.status_code}): {detail}")

                data = response.json()
                batch = data.get("places") or []
                places.extend(batch)

                next_page_token = data.get("nextPageToken")
                if not next_page_token or not batch:
                    break

            return places[:capped_max]
        finally:
            if owns_client:
                await client.aclose()


def _resolve_field_mask(field_mask: str | None, *, needs_pagination: bool) -> str:
    """Normalize a custom FieldMask and ensure `nextPageToken` is present when paginating."""
    if not field_mask or not field_mask.strip():
        return DEFAULT_FIELD_MASK

    fields = [item.strip() for item in field_mask.split(",") if item.strip()]
    if not fields:
        return DEFAULT_FIELD_MASK
    if needs_pagination and "nextPageToken" not in fields:
        fields.append("nextPageToken")
    return ",".join(fields)


def _extract_google_error(response: httpx.Response) -> str:
    """Extract a readable error message from a Google API JSON response."""
    try:
        body = response.json()
        if isinstance(body, dict) and "error" in body:
            err = body["error"]
            if isinstance(err, dict):
                return err.get("message") or str(err)
            return str(err)
        return response.text[:300]
    except Exception:
        return response.text[:300]
