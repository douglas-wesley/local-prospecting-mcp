"""Hybrid FastAPI application serving Make.com REST endpoints and Streamable HTTP MCP."""

from __future__ import annotations

import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Response, status

from local_prospecting_mcp.config import Settings, get_settings
from local_prospecting_mcp.exporters import leads_to_csv_string
from local_prospecting_mcp.mcp_server import mcp
from local_prospecting_mcp.models import ProspectRequest, ProspectResponse
from local_prospecting_mcp.places_client import PlacesAPIError
from local_prospecting_mcp.service import ProspectingService


def create_app(
    settings: Settings | None = None,
    service: ProspectingService | None = None,
    host: str = "127.0.0.1",
) -> FastAPI:
    """Create the hybrid FastAPI app with `/api/*` endpoints and `/mcp` Streamable HTTP."""
    active_settings = settings or get_settings()
    active_service = service or ProspectingService(settings=active_settings)

    # streamable_http_app() must be constructed before accessing mcp.session_manager
    mcp_http_app = mcp.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        host=host,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with mcp.session_manager.run():
            yield

    app = FastAPI(
        title="Local Prospecting MCP & Make.com API",
        version="0.1.0",
        description=(
            "API híbrida para prospecção local via Google Places API (New), "
            "auditoria de sites/Instagram e integração com Make.com e agentes MCP."
        ),
        lifespan=lifespan,
    )

    async def require_api_key(
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> None:
        expected = active_settings.prospecting_api_key
        if not expected:
            return

        provided = x_api_key
        if not provided and authorization:
            scheme, _, token = authorization.partition(" ")
            if scheme.lower() == "bearer":
                provided = token.strip()

        if not provided or not secrets.compare_digest(provided, expected):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="API key inválida ou ausente. Envie X-API-Key ou Authorization: Bearer <chave>.",
            )

    @app.get("/health")
    async def health() -> dict[str, object]:
        return {
            "status": "ok",
            "service": "local-prospecting-mcp",
            "google_api_key_configured": bool(active_settings.google_maps_api_key),
            "http_auth_enabled": bool(active_settings.prospecting_api_key),
        }

    @app.post(
        "/api/prospect",
        response_model=ProspectResponse,
        dependencies=[Depends(require_api_key)],
    )
    async def api_prospect(request: ProspectRequest) -> ProspectResponse:
        try:
            return await active_service.prospect(request)
        except PlacesAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc

    @app.post(
        "/api/prospect/csv",
        dependencies=[Depends(require_api_key)],
    )
    async def api_prospect_csv(request: ProspectRequest) -> Response:
        try:
            result = await active_service.prospect(request)
        except PlacesAPIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc

        csv_text = leads_to_csv_string(result.leads)
        csv_bytes = csv_text.encode("utf-8-sig")
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=leads.csv"},
        )

    app.mount("/mcp", mcp_http_app)
    return app
