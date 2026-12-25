"""Pydantic data models and enums for prospecting requests, leads, and audits."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class DigitalPresenceStatus(str, Enum):
    """Classification of a business's current digital/website presence."""

    NO_WEBSITE = "sem_site"
    SOCIAL_ONLY = "apenas_redes_sociais"
    SITE_OFFLINE_OR_BROKEN = "site_offline_ou_quebrado"
    NO_HTTPS = "sem_https"
    BASIC_OR_OUTDATED = "site_basico_ou_desatualizado"
    HAS_WEBSITE = "possui_site_ativo"
    UNCHECKED = "nao_verificado"


class WebsiteAuditResult(BaseModel):
    """Result of auditing a business website or social link."""

    original_url: str | None = None
    final_url: str | None = None
    presence_status: DigitalPresenceStatus
    http_status: int | None = None
    has_https: bool | None = None
    has_mobile_viewport: bool | None = None
    has_ecommerce_signals: bool = False
    instagram_url: str | None = None
    audit_notes: str = ""


class LeadRecord(BaseModel):
    """Structured lead data returned by Google Places and enriched by audit."""

    place_id: str
    name: str
    phone: str | None = None
    address: str
    location_lat: float | None = None
    location_lng: float | None = None
    google_maps_url: str | None = None
    primary_type: str | None = None
    business_types: list[str] = Field(default_factory=list)
    rating: float | None = None
    review_count: int | None = None
    business_status: str | None = None
    website_url: str | None = None
    instagram_url: str | None = None
    presence_status: DigitalPresenceStatus = DigitalPresenceStatus.UNCHECKED
    http_status: int | None = None
    has_https: bool | None = None
    has_mobile_viewport: bool | None = None
    has_ecommerce_signals: bool = False
    recommended_services: list[str] = Field(default_factory=list)
    opportunity_score: int = 0
    notes: str = ""


class ProspectRequest(BaseModel):
    """Input parameters for a local prospecting run."""

    niche: str = Field(..., min_length=2, description="Nicho/ramo alvo (ex: 'barbearia', 'clínica odontológica')")
    location: str = Field(..., min_length=2, description="Localização alvo (ex: 'Campinas, SP', 'Moema, São Paulo')")
    max_results: int = Field(default=20, ge=1, le=60)
    verify_websites: bool = True
    only_opportunities: bool = False
    export_csv: bool = False
    language_code: str = "pt-BR"
    region_code: str = "BR"
    field_mask: str | None = Field(
        default=None,
        description="FieldMask customizado para o header X-Goog-FieldMask da Google Places API (New).",
    )


class ProspectResponse(BaseModel):
    """Output payload containing enriched leads, markdown table, and optional CSV path."""

    query_used: str
    niche: str
    location: str
    total_found: int
    opportunities_count: int
    leads: list[LeadRecord]
    markdown_table: str
    csv_path: str | None = None
