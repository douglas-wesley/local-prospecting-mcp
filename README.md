# Local Prospecting MCP + Make.com (Integromat)

Sistema híbrido para prospecção automatizada de clientes locais usando **Google Places API (New)**, auditoria leve de presença digital (site próprio, Instagram, HTTPS, responsividade mobile e sinais de e-commerce), classificação automática de serviços terceirizáveis e exportação em JSON, Markdown e CSV (pronto para Google Sheets).

Funciona de **três formas**:
1. **MCP Local (`stdio`)**: para agentes como Antigravity, Claude Desktop e Cursor.
2. **MCP Remoto (`Streamable HTTP`)**: montado em `/mcp` para agentes e plataformas compatíveis.
3. **API REST / Webhook para Make.com (Integromat)**: endpoints `POST /api/prospect` e `POST /api/prospect/csv`.

---

## Arquitetura

```text
Prompt / Webhook (nicho + localização)
        │
        ▼
Google Places API (New) — places:searchText
        │
        ▼
Website & Social Analyzer (HTTP leve, até 100 KB)
  ├── Sem site cadastrado        -> sem_site
  ├── Apenas Instagram/Linktree  -> apenas_redes_sociais (+ extração de @instagram)
  ├── Site offline / erro HTTP   -> site_offline_ou_quebrado
  ├── Sem HTTPS                  -> sem_https
  ├── Sem viewport mobile        -> site_basico_ou_desatualizado
  └── Site completo              -> possui_site_ativo (+ detecção de e-commerce)
        │
        ▼
Classificador de Serviços & Score (0–100)
  ├── Site Institucional / Landing Page de Captação
  ├── E-commerce / Loja Virtual (varejo)
  ├── Sistema de Agendamento Online (clínicas, salões, barbearias)
  └── Cardápio Digital / Delivery Próprio (alimentação)
        │
        ▼
Saída Estruturada (JSON + Tabela Markdown + CSV UTF-8-SIG)
```

---

## 1. Pré-requisitos no Google Cloud

1. Acesse o [Google Cloud Console](https://console.cloud.google.com/).
2. Selecione o projeto vinculado à sua chave atual.
3. Em **APIs e Serviços > Biblioteca**, ative a **Places API (New)** *(atenção: é a versão "New", endpoint `places.googleapis.com/v1`)*.
4. Confirme que o faturamento (Billing) está ativo no projeto e que a chave permite chamadas para a Places API (New).

---

## 2. Instalação e Configuração

```bash
cd <caminho-do-repositorio>/local-prospecting-mcp
cp .env.example .env
```

Edite o `.env` e informe sua chave:

```env
GOOGLE_MAPS_API_KEY=AIza...sua_chave...
PROSPECTING_API_KEY=
HTTP_TIMEOUT_SECONDS=8
MAX_CONCURRENT_CHECKS=5
EXPORTS_DIR=exports
```

> **Dica de segurança:** Se for expor o servidor HTTP na internet (ex.: via ngrok, VPS ou Railway) para o Make.com acessar, defina um valor forte em `PROSPECTING_API_KEY`.

---

## 3. Como Usar

### Modo A: MCP Local (`stdio`) para Agentes de IA

```bash
.venv/bin/python -m local_prospecting_mcp stdio
```

Exemplo de configuração para Antigravity / Claude Desktop / Cursor (`mcp_config.json`):

```json
{
  "mcpServers": {
    "local-prospecting": {
      "command": "<caminho-do-repositorio>/local-prospecting-mcp/.venv/bin/python",
      "args": ["-m", "local_prospecting_mcp", "stdio"],
      "env": {
        "GOOGLE_MAPS_API_KEY": "SUA_CHAVE_AQUI"
      }
    }
  }
}
```

#### Tools MCP disponíveis
- `prospect_local_leads(niche, location, max_results=20, verify_websites=True, only_opportunities=False, export_csv=False)`
- `analyze_business_website(url, niche="")`
- `export_leads_csv(leads, filename_prefix="leads")`

Exemplos de prompts para o agente:
- *"Busque 20 barbearias em Campinas, SP, verifique quais não têm site ou só usam Instagram e gere a tabela com os serviços sugeridos."*
- *"Prospecte clínicas odontológicas em Moema, São Paulo, filtrando apenas oportunidades com score >= 60 e exporte um CSV."*

---

### Modo B: Servidor Híbrido HTTP (API Make.com + MCP Streamable HTTP)

```bash
.venv/bin/python -m local_prospecting_mcp http --host 0.0.0.0 --port 8000
```

Endpoints disponíveis:
- `GET /health` — status do serviço e verificação se a chave do Google está configurada.
- `POST /api/prospect` — retorna JSON completo com `leads`, `markdown_table`, `total_found` e `opportunities_count`.
- `POST /api/prospect/csv` — retorna o arquivo `.csv` diretamente para download.
- `ALL /mcp` — endpoint MCP Streamable HTTP.

Se `PROSPECTING_API_KEY` estiver configurada no `.env`, envie no cabeçalho:
- `X-API-Key: SUA_CHAVE` ou `Authorization: Bearer SUA_CHAVE`.

---

## 4. Integração no Make.com (Integromat) para Google Sheets

Para automatizar o envio dos leads captados para uma planilha do Google Sheets:

1. **Módulo 1 — HTTP > Make a request**
   - **URL:** `https://SEU_DOMINIO_OU_NGROK/api/prospect`
   - **Method:** `POST`
   - **Headers:** `Content-Type: application/json` (e `X-API-Key`, se configurada)
   - **Body type:** `Raw` (`JSON (application/json)`)
   - **Request content:**
     ```json
     {
       "niche": "clínica odontológica",
       "location": "Campinas, SP",
       "max_results": 20,
       "verify_websites": true,
       "only_opportunities": true
     }
     ```
   - Marque **Parse response: Yes**.

2. **Módulo 2 — Flow Control > Iterator**
   - **Array:** `{{1.data.leads}}`

3. **Módulo 3 — Google Sheets > Add a Row**
   - Mapeie os campos retornados pelo Iterator:
     - **Nome:** `{{2.name}}`
     - **Telefone:** `{{2.phone}}`
     - **Endereço:** `{{2.address}}`
     - **Status Digital:** `{{2.presence_status}}`
     - **Site:** `{{2.website_url}}`
     - **Instagram:** `{{2.instagram_url}}`
     - **Serviços Sugeridos:** `{{join(2.recommended_services; ", ")}}`
     - **Score:** `{{2.opportunity_score}}`
     - **Google Maps:** `{{2.google_maps_url}}`
     - **Observações:** `{{2.notes}}`

---

## 5. Testes Automatizados

```bash
.venv/bin/pytest -v
```
