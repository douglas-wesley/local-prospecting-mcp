# Local Prospecting MCP + Make.com (Integromat)

Hybrid system for automated local client prospecting using **Google Places API (New)**, lightweight digital presence audit (own website, Instagram, HTTPS, mobile responsiveness and e-commerce signals), automatic classification of outsourceable services and export in JSON, Markdown and CSV (ready for Google Sheets).

It works in **three ways**:
1. **Local MCP (`stdio`)**: for agents such as Antigravity, Claude Desktop and Cursor.
2. **Remote MCP (Streamable HTTP)**: mounted on `/mcp` for agents and compatible platforms.
3. **REST API / Webhook for Make.com (Integromat)**: endpoints `POST /api/prospect` and `POST /api/prospect/csv`.

---

## Architecture

```text
Prompt / Webhook (niche + location)
        │
        ▼
Google Places API (New) — places:searchText
        │
        ▼
Website & Social Analyzer (lightweight HTTP, up to 100 KB)
  ├── No website registered        -> sem_site
  ├── Only Instagram/Linktree      -> apenas_redes_sociais (+ @instagram extraction)
  ├── Offline site / HTTP error    -> site_offline_ou_quebrado
  ├── No HTTPS                     -> sem_https
  ├── No mobile viewport           -> site_basico_ou_desatualizado
  └── Complete site                -> possui_site_ativo (+ e-commerce detection)
        │
        ▼
Service Classifier & Score (0–100)
  ├── Institutional Website / Lead Capture Landing Page
  ├── E-commerce / Online Store (retail)
  ├── Online Scheduling System (clinics, salons, barbershops)
  └── Digital Menu / Own Delivery (food)
        │
        ▼
Structured Output (JSON + Markdown Table + CSV UTF-8-SIG)
```

---

## 1. Prerequisites on Google Cloud

1. Access the [Google Cloud Console](https://console.cloud.google.com/).
2. Select the project linked to your current key.
3. In **APIs & Services > Library**, enable the **Places API (New)** *(note: it is the "New" version, endpoint `places.googleapis.com/v1`)*.
4. Confirm that billing is active on the project and that the key allows calls to the Places API (New).

---

## 2. Installation and Configuration

```bash
cd <your-repo-path>/local-prospecting-mcp
cp .env.example .env
```

Edit the `.env` and enter your key:

```env
GOOGLE_MAPS_API_KEY=AIza...sua_chave...
PROSPECTING_API_KEY=
HTTP_TIMEOUT_SECONDS=8
MAX_CONCURRENT_CHECKS=5
EXPORTS_DIR=exports
```

> **Security tip:** If you expose the HTTP server on the internet (e.g. via ngrok, VPS or Railway) for Make.com access, set a strong value in `PROSPECTING_API_KEY`.

---

## 3. How to Use

### Mode A: Local MCP (`stdio`) for AI Agents

```bash
.venv/bin/python -m local_prospecting_mcp stdio
```

Example configuration for Antigravity / Claude Desktop / Cursor (`mcp_config.json`):

```json
{
  "mcpServers": {
    "local-prospecting": {
      "command": "<your-repo-path>/local-prospecting-mcp/.venv/bin/python",
      "args": ["-m", "local_prospecting_mcp", "stdio"],
      "env": {
        "GOOGLE_MAPS_API_KEY": "SUA_CHAVE_AQUI"
      }
    }
  }
}
```

#### Available MCP Tools
- `prospect_local_leads(niche, location, max_results=20, verify_websites=True, only_opportunities=False, export_csv=False)`
- `analyze_business_website(url, niche="")`
- `export_leads_csv(leads, filename_prefix="leads")`

Example prompts for the agent:
- *"Search for 20 barbershops in Campinas, SP, check which ones don't have a website or only use Instagram and generate the table with suggested services."*
- *"Prospect dental clinics in Moema, São Paulo, filtering only opportunities with score >= 60 and export a CSV."*

---

### Mode B: Hybrid HTTP Server (Make.com API + MCP Streamable HTTP)

```bash
.venv/bin/python -m local_prospecting_mcp http --host 0.0.0.0 --port 8000
```

Available endpoints:
- `GET /health` — service status and verification if the Google key is configured.
- `POST /api/prospect` — returns full JSON with `leads`, `markdown_table`, `total_found` and `opportunities_count`.
- `POST /api/prospect/csv` — returns the `.csv` file directly for download.
- `ALL /mcp` — MCP Streamable HTTP endpoint.

If `PROSPECTING_API_KEY` is set in `.env`, send it in the header:
- `X-API-Key: SUA_CHAVE` or `Authorization: Bearer SUA_CHAVE`.

---

## 4. Make.com (Integromat) Integration for Google Sheets

To automate sending captured leads to a Google Sheets spreadsheet:

1. **Module 1 — HTTP > Make a request**
   - **URL:** `https://YOUR_DOMAIN_OR_NGROK/api/prospect`
   - **Method:** `POST`
   - **Headers:** `Content-Type: application/json` (and `X-API-Key`, if configured)
   - **Body type:** `Raw` (`JSON (application/json)`)
   - **Request content:**
     ```json
     {
       "niche": "dental clinic",
       "location": "Campinas, SP",
       "max_results": 20,
       "verify_websites": true,
       "only_opportunities": true
     }
     ```
   - Check **Parse response: Yes**.

2. **Module 2 — Flow Control > Iterator**
   - **Array:** `{{1.data.leads}}`

3. **Module 3 — Google Sheets > Add a Row**
   - Map the fields returned by the Iterator:
     - **Name:** `{{2.name}}`
     - **Phone:** `{{2.phone}}`
     - **Address:** `{{2.address}}`
     - **Digital Status:** `{{2.presence_status}}`
     - **Website:** `{{2.website_url}}`
     - **Instagram:** `{{2.instagram_url}}`
     - **Suggested Services:** `{{join(2.recommended_services; ", ")}}`
     - **Score:** `{{2.opportunity_score}}`
     - **Google Maps:** `{{2.google_maps_url}}`
     - **Notes:** `{{2.notes}}`

---

## 5. Automated Tests

```bash
.venv/bin/pytest -v
```
