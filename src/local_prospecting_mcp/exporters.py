"""Markdown table and CSV exporters for prospected leads."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from local_prospecting_mcp.models import LeadRecord

CSV_HEADERS = [
    "nome",
    "telefone",
    "localizacao",
    "status_digital",
    "site",
    "instagram",
    "servicos_sugeridos",
    "score_oportunidade",
    "avaliacao",
    "qtd_avaliacoes",
    "google_maps_url",
    "observacoes",
]


def _escape_md(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").strip()


def format_markdown_table(leads: list[LeadRecord]) -> str:
    """Render leads as a clean GitHub-flavored Markdown table."""
    if not leads:
        return "Nenhum lead encontrado para os critérios informados."

    lines = [
        "| Nome | Telefone | Localização | Status Digital | Site / Instagram | Serviços Sugeridos | Score |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for lead in leads:
        site_or_ig = lead.website_url or lead.instagram_url or "—"
        if lead.website_url and lead.instagram_url and lead.website_url != lead.instagram_url:
            site_or_ig = f"{lead.website_url} / {lead.instagram_url}"
        services = ", ".join(lead.recommended_services) if lead.recommended_services else "—"
        row = [
            _escape_md(lead.name),
            _escape_md(lead.phone or "—"),
            _escape_md(lead.address),
            _escape_md(lead.presence_status.value),
            _escape_md(site_or_ig),
            _escape_md(services),
            str(lead.opportunity_score),
        ]
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def leads_to_csv_string(leads: list[LeadRecord]) -> str:
    """Serialize leads into a CSV string ready for Google Sheets / Excel."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_HEADERS)
    for lead in leads:
        writer.writerow(
            [
                lead.name,
                lead.phone or "",
                lead.address,
                lead.presence_status.value,
                lead.website_url or "",
                lead.instagram_url or "",
                "; ".join(lead.recommended_services),
                lead.opportunity_score,
                lead.rating if lead.rating is not None else "",
                lead.review_count if lead.review_count is not None else "",
                lead.google_maps_url or "",
                lead.notes,
            ]
        )
    return buffer.getvalue()


def _slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", normalized.lower()).strip("_")
    return slug or "consulta"


def export_leads_to_csv(
    leads: list[LeadRecord],
    niche: str,
    location: str,
    output_dir: Path,
) -> Path:
    """Write leads to a UTF-8-SIG CSV file and return its Path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"leads_{_slugify(niche)}_{_slugify(location)}_{timestamp}.csv"
    path = output_dir / filename
    csv_content = leads_to_csv_string(leads)
    path.write_text(csv_content, encoding="utf-8-sig")
    return path
