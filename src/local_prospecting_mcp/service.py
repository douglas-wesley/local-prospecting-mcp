"""Orchestration service combining Google Places, website audit, classification, and export."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from local_prospecting_mcp.config import Settings, get_settings
from local_prospecting_mcp.exporters import export_leads_to_csv, format_markdown_table
from local_prospecting_mcp.models import (
    DigitalPresenceStatus,
    LeadRecord,
    ProspectRequest,
    ProspectResponse,
)
from local_prospecting_mcp.places_client import PlacesClient
from local_prospecting_mcp.service_classifier import classify_lead
from local_prospecting_mcp.website_analyzer import analyze_website


def _place_to_lead(place: dict[str, Any]) -> LeadRecord:
    display_name = place.get("displayName") or {}
    name = display_name.get("text") if isinstance(display_name, dict) else str(display_name or "")
    location_obj = place.get("location") or {}
    phone = place.get("nationalPhoneNumber") or place.get("internationalPhoneNumber")

    return LeadRecord(
        place_id=place.get("id", ""),
        name=name or "Sem nome",
        phone=phone,
        address=place.get("formattedAddress", ""),
        location_lat=location_obj.get("latitude"),
        location_lng=location_obj.get("longitude"),
        google_maps_url=place.get("googleMapsUri"),
        primary_type=place.get("primaryType"),
        business_types=list(place.get("types") or []),
        rating=place.get("rating"),
        review_count=place.get("userRatingCount"),
        business_status=place.get("businessStatus"),
        website_url=place.get("websiteUri"),
        presence_status=(
            DigitalPresenceStatus.NO_WEBSITE
            if not place.get("websiteUri")
            else DigitalPresenceStatus.UNCHECKED
        ),
    )


class ProspectingService:
    """High-level local prospecting workflow."""

    def __init__(
        self,
        settings: Settings | None = None,
        places_client: PlacesClient | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.places_client = places_client or PlacesClient(
            api_key=self.settings.google_maps_api_key,
            timeout=self.settings.http_timeout_seconds,
        )
        self.http_client = http_client

    async def prospect(self, req: ProspectRequest) -> ProspectResponse:
        """Search local businesses, audit their digital presence, classify opportunities, and format output."""
        raw_places = await self.places_client.search_businesses(
            niche=req.niche,
            location=req.location,
            max_results=req.max_results,
            language_code=req.language_code,
            region_code=req.region_code,
            field_mask=req.field_mask,
        )

        leads = [_place_to_lead(place) for place in raw_places]

        if req.verify_websites and leads:
            leads = await self._audit_leads(leads)

        classified = [classify_lead(lead, req.niche) for lead in leads]
        classified.sort(
            key=lambda item: (item.opportunity_score, item.review_count or 0),
            reverse=True,
        )

        opportunities_count = sum(1 for item in classified if item.opportunity_score >= 60)
        final_leads = (
            [item for item in classified if item.opportunity_score >= 60]
            if req.only_opportunities
            else classified
        )

        csv_path: str | None = None
        if req.export_csv:
            saved_path = export_leads_to_csv(
                final_leads,
                niche=req.niche,
                location=req.location,
                output_dir=self.settings.exports_dir,
            )
            csv_path = str(saved_path)

        return ProspectResponse(
            query_used=f"{req.niche.strip()} em {req.location.strip()}",
            niche=req.niche,
            location=req.location,
            total_found=len(classified),
            opportunities_count=opportunities_count,
            leads=final_leads,
            markdown_table=format_markdown_table(final_leads),
            csv_path=csv_path,
        )

    async def _audit_leads(self, leads: list[LeadRecord]) -> list[LeadRecord]:
        semaphore = asyncio.Semaphore(self.settings.max_concurrent_checks)
        owns_client = self.http_client is None
        client = self.http_client or httpx.AsyncClient(timeout=self.settings.http_timeout_seconds)

        async def _audit_one(lead: LeadRecord) -> LeadRecord:
            async with semaphore:
                audit = await analyze_website(
                    lead.website_url,
                    client=client,
                    timeout=self.settings.http_timeout_seconds,
                )
            return lead.model_copy(
                update={
                    "presence_status": audit.presence_status,
                    "http_status": audit.http_status,
                    "has_https": audit.has_https,
                    "has_mobile_viewport": audit.has_mobile_viewport,
                    "has_ecommerce_signals": audit.has_ecommerce_signals,
                    "instagram_url": audit.instagram_url or lead.instagram_url,
                    "notes": audit.audit_notes,
                }
            )

        try:
            return list(await asyncio.gather(*(_audit_one(lead) for lead in leads)))
        finally:
            if owns_client:
                await client.aclose()
