"""MCP server exposing local prospecting, website auditing, and CSV export tools."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from local_prospecting_mcp.config import get_settings
from local_prospecting_mcp.exporters import export_leads_to_csv
from local_prospecting_mcp.models import LeadRecord, ProspectRequest
from local_prospecting_mcp.places_client import DEFAULT_FIELD_MASK, PlacesClient
from local_prospecting_mcp.service import ProspectingService
from local_prospecting_mcp.service_classifier import classify_lead
from local_prospecting_mcp.website_analyzer import analyze_website

mcp = MCPServer(
    "local-prospecting-mcp",
    instructions=(
        "Servidor MCP para prospecção de clientes locais via Google Places API (New), "
        "auditoria leve de site/Instagram e sugestão de serviços terceirizáveis."
    ),
)


@mcp.tool()
async def prospect_local_leads(
    niche: str,
    location: str,
    max_results: int = 20,
    verify_websites: bool = True,
    only_opportunities: bool = False,
    export_csv: bool = False,
    field_mask: str = DEFAULT_FIELD_MASK,
) -> dict[str, Any]:
    """Busca empresas locais por nicho e localização, audita presença digital e sugere serviços.

    Args:
        niche: Ramo ou nicho alvo (ex: "barbearia", "clínica odontológica", "loja de roupas").
        location: Cidade, bairro ou região (ex: "Campinas, SP", "Moema, São Paulo").
        max_results: Quantidade máxima de resultados (1 a 60, padrão 20).
        verify_websites: Se True, verifica HTTP/HTTPS, responsividade mobile e extrai Instagram.
        only_opportunities: Se True, retorna apenas leads com opportunity_score >= 60.
        export_csv: Se True, salva um arquivo CSV pronto para Google Sheets em exports/.
        field_mask: Campos retornados pela Google Places API (header X-Goog-FieldMask).
    """
    settings = get_settings()
    service = ProspectingService(settings=settings)
    request = ProspectRequest(
        niche=niche,
        location=location,
        max_results=max_results,
        verify_websites=verify_websites,
        only_opportunities=only_opportunities,
        export_csv=export_csv,
        field_mask=field_mask,
    )
    response = await service.prospect(request)
    return response.model_dump(mode="json")


@mcp.tool()
async def search_places(
    query: str,
    field_mask: str = DEFAULT_FIELD_MASK,
    max_results: int = 20,
) -> dict[str, Any]:
    """Executa uma busca textual direta na Google Places API (New) com X-Goog-FieldMask customizável.

    Args:
        query: Consulta de texto livre (ex: "barbearia em Campinas, SP").
        field_mask: Lista separada por vírgula dos campos desejados (header X-Goog-FieldMask).
        max_results: Quantidade máxima de resultados (1 a 60, padrão 20).
    """
    settings = get_settings()
    client = PlacesClient(
        api_key=settings.google_maps_api_key,
        timeout=settings.http_timeout_seconds,
    )
    places = await client.search_text(
        query=query,
        max_results=max_results,
        field_mask=field_mask,
    )
    return {
        "query": query,
        "field_mask_used": field_mask,
        "total_found": len(places),
        "places": places,
    }


@mcp.tool()
async def analyze_business_website(url: str, niche: str = "") -> dict[str, Any]:
    """Audita um site ou link social de empresa para identificar ausência de site, Instagram e serviços sugeridos.

    Args:
        url: URL do site, Instagram ou Linktree da empresa.
        niche: Nicho opcional para refinar as sugestões de serviço (ex: "pizzaria", "salão de beleza").
    """
    settings = get_settings()
    audit = await analyze_website(url, timeout=settings.http_timeout_seconds)
    dummy_lead = LeadRecord(
        place_id="manual-audit",
        name=url,
        address="",
        website_url=url,
        instagram_url=audit.instagram_url,
        presence_status=audit.presence_status,
        http_status=audit.http_status,
        has_https=audit.has_https,
        has_mobile_viewport=audit.has_mobile_viewport,
        has_ecommerce_signals=audit.has_ecommerce_signals,
        notes=audit.audit_notes,
    )
    classified = classify_lead(dummy_lead, niche=niche or "negócio local")
    return {
        "audit": audit.model_dump(mode="json"),
        "recommended_services": classified.recommended_services,
        "opportunity_score": classified.opportunity_score,
        "notes": classified.notes,
    }


@mcp.tool()
async def export_leads_csv(
    leads: list[dict[str, Any]],
    filename_prefix: str = "leads",
) -> dict[str, Any]:
    """Exporta uma lista de leads estruturados para arquivo CSV (UTF-8-SIG) compatível com Google Sheets.

    Args:
        leads: Lista de objetos de lead (no formato retornado por `prospect_local_leads`).
        filename_prefix: Prefixo usado no nome do arquivo CSV gerado.
    """
    settings = get_settings()
    parsed_leads = [LeadRecord.model_validate(item) for item in leads]
    path = export_leads_to_csv(
        parsed_leads,
        niche=filename_prefix,
        location="export",
        output_dir=settings.exports_dir,
    )
    return {
        "exported_count": len(parsed_leads),
        "csv_path": str(path),
    }


def run_stdio() -> None:
    """Run the MCP server using stdio transport."""
    mcp.run(transport="stdio")
