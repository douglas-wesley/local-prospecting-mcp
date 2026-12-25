"""Unit and integration tests for local_prospecting_mcp."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from local_prospecting_mcp.config import Settings
from local_prospecting_mcp.exporters import export_leads_to_csv, format_markdown_table
from local_prospecting_mcp.http_app import create_app
from local_prospecting_mcp.mcp_server import mcp
from local_prospecting_mcp.models import (
    DigitalPresenceStatus,
    LeadRecord,
    ProspectRequest,
)
from local_prospecting_mcp.places_client import PlacesAPIError, PlacesClient
from local_prospecting_mcp.service import ProspectingService
from local_prospecting_mcp.service_classifier import classify_lead
from local_prospecting_mcp.website_analyzer import analyze_website


def _sample_place(
    place_id: str,
    name: str,
    website: str | None = None,
    primary_type: str = "beauty_salon",
    reviews: int = 25,
) -> dict:
    payload: dict = {
        "id": place_id,
        "displayName": {"text": name},
        "formattedAddress": f"Rua Exemplo, 100 - Campinas, SP",
        "nationalPhoneNumber": "(19) 99999-0000",
        "googleMapsUri": f"https://maps.google.com/?cid={place_id}",
        "primaryType": primary_type,
        "types": [primary_type, "establishment"],
        "rating": 4.7,
        "userRatingCount": reviews,
        "businessStatus": "OPERATIONAL",
        "location": {"latitude": -22.9056, "longitude": -47.0608},
    }
    if website is not None:
        payload["websiteUri"] = website
    return payload


# ---------------------------------------------------------------------------
# PlacesClient tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_places_client_missing_api_key() -> None:
    client = PlacesClient(api_key="")
    with pytest.raises(PlacesAPIError, match="GOOGLE_MAPS_API_KEY"):
        await client.search_businesses("barbearia", "Campinas, SP")


@pytest.mark.asyncio
async def test_places_client_pagination_and_errors() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        body = json.loads(request.content.decode("utf-8"))
        assert request.headers["X-Goog-Api-Key"] == "fake-key"
        assert "barbearia em Campinas, SP" == body["textQuery"]

        if calls == 1:
            return httpx.Response(
                200,
                json={
                    "places": [_sample_place("p1", "Barbearia Alpha")],
                    "nextPageToken": "page-2",
                },
            )
        assert body["pageToken"] == "page-2"
        return httpx.Response(
            200,
            json={
                "places": [_sample_place("p2", "Barbearia Beta")],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        places_client = PlacesClient(api_key="fake-key", client=http_client)
        results = await places_client.search_businesses("barbearia", "Campinas, SP", max_results=25)

    assert len(results) == 2
    assert [r["id"] for r in results] == ["p1", "p2"]
    assert calls == 2


@pytest.mark.asyncio
async def test_places_client_custom_field_mask() -> None:
    captured_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.update(dict(request.headers))
        return httpx.Response(200, json={"places": [_sample_place("p1", "Loja X")]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        places_client = PlacesClient(api_key="fake-key", client=http_client)
        await places_client.search_text(
            query="loja em Campinas, SP",
            max_results=25,
            field_mask="places.id, places.displayName, places.websiteUri",
        )

    assert (
        captured_headers["x-goog-fieldmask"]
        == "places.id,places.displayName,places.websiteUri,nextPageToken"
    )


@pytest.mark.asyncio
async def test_places_client_403_error_message() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={"error": {"message": "Places API (New) has not been used in project"}},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        places_client = PlacesClient(api_key="fake-key", client=http_client)
        with pytest.raises(PlacesAPIError, match="Places API \\(New\\)"):
            await places_client.search_businesses("dentista", "São Paulo, SP")


# ---------------------------------------------------------------------------
# WebsiteAnalyzer tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_analyze_website_no_url() -> None:
    res = await analyze_website(None)
    assert res.presence_status == DigitalPresenceStatus.NO_WEBSITE


@pytest.mark.asyncio
async def test_analyze_website_instagram_direct() -> None:
    res = await analyze_website("https://www.instagram.com/barbeariatop/")
    assert res.presence_status == DigitalPresenceStatus.SOCIAL_ONLY
    assert res.instagram_url == "https://www.instagram.com/barbeariatop/"


@pytest.mark.asyncio
async def test_analyze_website_linktree_extracts_instagram() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text='<html><body><a href="https://instagram.com/lojaexemplo">Insta</a></body></html>',
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        res = await analyze_website("https://linktr.ee/lojaexemplo", client=client)

    assert res.presence_status == DigitalPresenceStatus.SOCIAL_ONLY
    assert res.instagram_url == "https://www.instagram.com/lojaexemplo/"


@pytest.mark.asyncio
async def test_analyze_website_offline_and_http_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "timeout" in str(request.url):
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(500, text="Internal Server Error")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        res_timeout = await analyze_website("https://timeout.example.com", client=client)
        res_500 = await analyze_website("https://broken.example.com", client=client)

    assert res_timeout.presence_status == DigitalPresenceStatus.SITE_OFFLINE_OR_BROKEN
    assert res_500.presence_status == DigitalPresenceStatus.SITE_OFFLINE_OR_BROKEN
    assert res_500.http_status == 500


@pytest.mark.asyncio
async def test_analyze_website_no_https_and_no_viewport_and_active() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "nohttps.example.com":
            return httpx.Response(200, text="<html><head><meta name='viewport' content='width=device-width'></head></html>")
        if host == "noviewport.example.com":
            return httpx.Response(200, text="<html><head><title>Old Site</title></head><body>Hello</body></html>")
        return httpx.Response(
            200,
            text=(
                "<html><head><meta name='viewport' content='width=device-width, initial-scale=1'></head>"
                "<body><a href='https://www.instagram.com/lojafull/'>IG</a>"
                "<script>window.shopify = true;</script><button>Adicionar ao carrinho</button></body></html>"
            ),
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        res_no_https = await analyze_website("http://nohttps.example.com", client=client)
        res_no_vp = await analyze_website("https://noviewport.example.com", client=client)
        res_ok = await analyze_website("https://fullstore.example.com", client=client)

    assert res_no_https.presence_status == DigitalPresenceStatus.NO_HTTPS
    assert res_no_vp.presence_status == DigitalPresenceStatus.BASIC_OR_OUTDATED
    assert res_ok.presence_status == DigitalPresenceStatus.HAS_WEBSITE
    assert res_ok.has_https is True
    assert res_ok.has_mobile_viewport is True
    assert res_ok.has_ecommerce_signals is True
    assert res_ok.instagram_url == "https://www.instagram.com/lojafull/"


# ---------------------------------------------------------------------------
# Classifier & Exporters tests
# ---------------------------------------------------------------------------


def test_classify_lead_recommendations_by_niche() -> None:
    barber_no_site = LeadRecord(
        place_id="1",
        name="Barbearia do Zé",
        address="Rua A, 10",
        review_count=15,
        presence_status=DigitalPresenceStatus.NO_WEBSITE,
    )
    classified_barber = classify_lead(barber_no_site, "barbearia")
    assert classified_barber.opportunity_score == 100
    assert "Sistema de Agendamento Online" in classified_barber.recommended_services

    store_active_no_ecom = LeadRecord(
        place_id="2",
        name="Moda Bela",
        address="Av B, 20",
        website_url="https://modabela.com.br",
        presence_status=DigitalPresenceStatus.HAS_WEBSITE,
        has_ecommerce_signals=False,
    )
    classified_store = classify_lead(store_active_no_ecom, "loja de roupas")
    assert classified_store.opportunity_score == 60
    assert "E-commerce / Loja Virtual" in classified_store.recommended_services


def test_exporters_markdown_and_csv(tmp_path: Path) -> None:
    leads = [
        LeadRecord(
            place_id="1",
            name="Clínica | Sorriso",
            phone="(11) 98888-7777",
            address="Av Paulista, 1000",
            presence_status=DigitalPresenceStatus.SOCIAL_ONLY,
            instagram_url="https://www.instagram.com/clinicasorriso/",
            recommended_services=["Landing Page Profissional", "Sistema de Agendamento Online"],
            opportunity_score=90,
            rating=4.9,
            review_count=42,
        )
    ]

    md = format_markdown_table(leads)
    assert "Clínica \\| Sorriso" in md
    assert "apenas_redes_sociais" in md

    csv_path = export_leads_to_csv(leads, "clínica odontológica", "São Paulo", tmp_path)
    assert csv_path.exists()
    raw_bytes = csv_path.read_bytes()
    assert raw_bytes.startswith(b"\xef\xbb\xbf")  # UTF-8-SIG BOM
    content = csv_path.read_text(encoding="utf-8-sig")
    assert "Clínica | Sorriso" in content
    assert "Landing Page Profissional; Sistema de Agendamento Online" in content


# ---------------------------------------------------------------------------
# End-to-end Service + FastAPI + MCP tests
# ---------------------------------------------------------------------------


def _build_mock_service(tmp_path: Path) -> ProspectingService:
    def places_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "places": [
                    _sample_place("id-1", "Salão Sem Site", website=None, reviews=30),
                    _sample_place(
                        "id-2",
                        "Salão Só Insta",
                        website="https://instagram.com/salaosoinsta",
                        reviews=12,
                    ),
                    _sample_place(
                        "id-3",
                        "Salão Completo",
                        website="https://salaocompleto.com.br",
                        reviews=50,
                    ),
                ]
            },
        )

    def site_handler(request: httpx.Request) -> httpx.Response:
        if "salaocompleto.com.br" in str(request.url):
            return httpx.Response(
                200,
                text="<html><head><meta name='viewport' content='width=device-width'></head></html>",
            )
        return httpx.Response(404)

    places_http = httpx.AsyncClient(transport=httpx.MockTransport(places_handler))
    sites_http = httpx.AsyncClient(transport=httpx.MockTransport(site_handler))
    settings = Settings(
        google_maps_api_key="test-google-key",
        prospecting_api_key="secret-123",
        exports_dir=tmp_path,
    )
    places_client = PlacesClient(api_key="test-google-key", client=places_http)
    return ProspectingService(settings=settings, places_client=places_client, http_client=sites_http)


@pytest.mark.asyncio
async def test_prospecting_service_end_to_end(tmp_path: Path) -> None:
    service = _build_mock_service(tmp_path)
    res = await service.prospect(
        ProspectRequest(
            niche="salão de beleza",
            location="Campinas, SP",
            only_opportunities=True,
            export_csv=True,
        )
    )

    assert res.total_found == 3
    assert res.opportunities_count == 2
    assert len(res.leads) == 2
    assert res.leads[0].name == "Salão Sem Site"
    assert res.leads[1].instagram_url == "https://www.instagram.com/salaosoinsta/"
    assert res.csv_path is not None and Path(res.csv_path).exists()


@pytest.mark.asyncio
async def test_fastapi_endpoints_auth_and_mcp_mount(tmp_path: Path) -> None:
    service = _build_mock_service(tmp_path)
    app = create_app(settings=service.settings, service=service)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:
            health = await client.get("/health")
            assert health.status_code == 200
            assert health.json()["google_api_key_configured"] is True

            # Missing API key should fail with 401
            unauth = await client.post(
                "/api/prospect",
                json={"niche": "salão de beleza", "location": "Campinas, SP"},
            )
            assert unauth.status_code == 401

            # Valid X-API-Key returns JSON leads
            ok_json = await client.post(
                "/api/prospect",
                headers={"X-API-Key": "secret-123"},
                json={"niche": "salão de beleza", "location": "Campinas, SP"},
            )
            assert ok_json.status_code == 200
            payload = ok_json.json()
            assert payload["total_found"] == 3
            assert payload["opportunities_count"] == 2

            # Bearer token also works for CSV download
            ok_csv = await client.post(
                "/api/prospect/csv",
                headers={"Authorization": "Bearer secret-123"},
                json={"niche": "salão de beleza", "location": "Campinas, SP", "only_opportunities": True},
            )
            assert ok_csv.status_code == 200
            assert "text/csv" in ok_csv.headers["content-type"]
            assert "Salão Sem Site" in ok_csv.text

            # Mounted Streamable HTTP MCP endpoint responds to initialize
            mcp_init = await client.post(
                "/mcp/",
                headers={
                    "Accept": "application/json, text/event-stream",
                    "Content-Type": "application/json",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "pytest", "version": "1.0"},
                    },
                },
            )
            assert mcp_init.status_code == 200
            assert "local-prospecting-mcp" in mcp_init.text


@pytest.mark.asyncio
async def test_mcp_tools_registered_and_callable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EXPORTS_DIR", str(tmp_path))
    tools = await mcp.list_tools()
    tool_names = {t.name for t in tools}
    assert tool_names == {
        "prospect_local_leads",
        "search_places",
        "analyze_business_website",
        "export_leads_csv",
    }

    export_result = await mcp.call_tool(
        "export_leads_csv",
        {
            "leads": [
                {
                    "place_id": "x1",
                    "name": "Loja Teste",
                    "address": "Rua 1",
                    "presence_status": "sem_site",
                    "recommended_services": ["Site Institucional"],
                    "opportunity_score": 90,
                }
            ],
            "filename_prefix": "teste",
        },
    )
    assert export_result is not None
