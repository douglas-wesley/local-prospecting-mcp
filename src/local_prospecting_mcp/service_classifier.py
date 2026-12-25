"""Service recommendation and opportunity scoring classifier for local leads."""

from __future__ import annotations

from local_prospecting_mcp.models import DigitalPresenceStatus, LeadRecord

RETAIL_KEYWORDS = (
    "loja",
    "roupa",
    "moda",
    "calçado",
    "calcado",
    "pet",
    "cosmético",
    "cosmetico",
    "farmácia",
    "farmacia",
    "móveis",
    "moveis",
    "floricultura",
    "joalheria",
    "store",
    "shop",
    "clothing",
    "retail",
    "bakery",
    "padaria",
    "doceria",
    "confeitaria",
    "supermercado",
    "ótica",
    "otica",
)

BOOKING_KEYWORDS = (
    "clínica",
    "clinica",
    "dentista",
    "odonto",
    "médico",
    "medico",
    "salão",
    "salao",
    "barbearia",
    "estética",
    "estetica",
    "psicólogo",
    "psicologo",
    "fisioterapia",
    "podologia",
    "podólogo",
    "podologo",
    "quiropraxia",
    "quiropraxista",
    "osteopatia",
    "veterinár",
    "veterinar",
    "academia",
    "pilates",
    "spa",
    "beauty",
    "dentist",
    "doctor",
    "hair_care",
    "gym",
)

FOOD_KEYWORDS = (
    "restaurante",
    "pizzaria",
    "hamburgueria",
    "lanchonete",
    "açaí",
    "acai",
    "sushi",
    "cafeteria",
    "restaurant",
    "meal_delivery",
    "cafe",
)


def _detect_niche_category(niche: str, primary_type: str | None, business_types: list[str]) -> str:
    combined = " ".join(
        [niche, primary_type or "", *business_types]
    ).lower()

    if any(kw in combined for kw in FOOD_KEYWORDS):
        return "food"
    if any(kw in combined for kw in BOOKING_KEYWORDS):
        return "booking"
    if any(kw in combined for kw in RETAIL_KEYWORDS):
        return "retail"
    return "general"


def _niche_addon_service(category: str) -> str | None:
    if category == "retail":
        return "E-commerce / Loja Virtual"
    if category == "booking":
        return "Sistema de Agendamento Online"
    if category == "food":
        return "Cardápio Digital / Delivery Próprio"
    return None


def classify_lead(lead: LeadRecord, niche: str) -> LeadRecord:
    """Populate `recommended_services`, `opportunity_score`, and `notes` on a lead."""
    category = _detect_niche_category(niche, lead.primary_type, lead.business_types)
    addon = _niche_addon_service(category)
    reviews = lead.review_count or 0
    high_review_bonus = 10 if reviews >= 10 else 0

    status = lead.presence_status
    services: list[str] = []
    score = 0
    extra_notes: list[str] = []
    if lead.notes:
        extra_notes.append(lead.notes)

    if status == DigitalPresenceStatus.NO_WEBSITE:
        score = min(100, 90 + high_review_bonus)
        services = ["Site Institucional", "Landing Page de Captação"]
        if addon:
            services.append(addon)
        extra_notes.append("Alta prioridade: empresa consolidada no Maps sem site cadastrado.")
    elif status == DigitalPresenceStatus.SOCIAL_ONLY:
        score = min(100, 80 + high_review_bonus)
        services = ["Landing Page Profissional", "Site Institucional"]
        if addon:
            services.append(addon)
        extra_notes.append("Usa apenas rede social/link-in-bio; ótima oportunidade para site próprio.")
    elif status == DigitalPresenceStatus.SITE_OFFLINE_OR_BROKEN:
        score = 85
        services = ["Novo Site / Recuperação de Presença Digital", "Landing Page"]
        if addon:
            services.append(addon)
        extra_notes.append("Site cadastrado está fora do ar ou com erro.")
    elif status == DigitalPresenceStatus.NO_HTTPS:
        score = 72
        services = ["Migração para HTTPS + Redesign", "Landing Page de Conversão"]
        if addon and not lead.has_ecommerce_signals:
            services.append(addon)
    elif status == DigitalPresenceStatus.BASIC_OR_OUTDATED:
        score = 68
        services = ["Redesign Responsivo (Mobile)", "Landing Page de Conversão"]
        if addon and not lead.has_ecommerce_signals:
            services.append(addon)
    elif status == DigitalPresenceStatus.HAS_WEBSITE:
        score = 30
        if category in ("retail", "food") and not lead.has_ecommerce_signals:
            score += 30
            if category == "retail":
                services = ["E-commerce / Loja Virtual", "Landing Page de Ofertas"]
                extra_notes.append("Possui site institucional, mas sem sinais de loja virtual.")
            else:
                services = ["Cardápio Digital / Pedidos Online", "Landing Page de Delivery"]
                extra_notes.append("Possui site, mas sem sinais de pedidos/delivery próprio.")
        else:
            services = [
                "Landing Page de Conversão",
                "Automação de Pré-triagem com IA",
            ]
    else:  # UNCHECKED
        if not lead.website_url:
            score = 50
            services = ["Site Institucional", "Landing Page"]
            if addon:
                services.append(addon)
            extra_notes.append("Sem site no Maps (verificação HTTP não executada).")
        else:
            score = 25
            services = ["Auditoria de Site / Landing Page"]

    # Deduplicate while preserving order
    deduped_services = list(dict.fromkeys(services))

    return lead.model_copy(
        update={
            "recommended_services": deduped_services,
            "opportunity_score": max(0, min(100, score)),
            "notes": " ".join(extra_notes).strip(),
        }
    )
