---
title: ExtrovertNerd Tech Intelligence
emoji: ⚡
colorFrom: indigo
colorTo: gray
sdk: gradio
sdk_version: 6.33.0
python_version: '3.12'
app_file: app.py
pinned: false
---

# ExtrovertNerd — Autonomous Enterprise Tech Intelligence Platform

**Live Demo:** [extrovertnerd.ravichauhanbhai26.workers.dev](https://extrovertnerd.ravichauhanbhai26.workers.dev)

An autonomous, 24/7 multi-source **Tech, AI, Cybersecurity & Startup Intelligence Portal**, **native MCP Server**, **B2B Executive PDF Report Engine**, and **Multi-Channel Publishing Pipeline** — built with FastAPI, SQLite, self-hosted intelligence workflows, and Cloudflare Workers.

---

## Why This Exists

Tech builders, security teams, and founders are buried under fragmented feeds, noisy newsletters, and slow reporting. **ExtrovertNerd** turns 60+ raw global tech/security/VC feeds into structured intelligence, developer APIs, and distribution-ready briefs automatically:
1. **End-to-End Autonomous Pipeline:** Collects, deduplicates, scores velocity, clusters stories into evolving **Story Arcs**, extracts entities/CVEs, and detects second-order ripple effects without manual curation.
2. **Built for Both Humans and AI Agents:** Serves a fast editorial web portal (`/`, `/intel`, `/arcs`, `/radar`, `/cve/{id}`), on-demand **PDF Executive Reports**, AND a native **Model Context Protocol (MCP) Server** (`/mcp`) for external AI agents.
3. **One Engine, Every Distribution Channel:** Automatically formats and dispatches high-signal stories to Telegram Pro channels, 4:5 Retina Instagram carousels, LinkedIn executive decks, X threads, Slack, and newsletters.

---

## System Architecture

```text
  [60+ Curated Global Tech, AI, Cyber, Space & VC Feeds + Google Trends]
                                    │
                                    ▼
       ┌────────────────────────────────────────────────────────────┐
       │      ExtrovertNerd Autonomous Intelligence Pipeline        │
       │  • Multi-Genre Collectors (13 Verticals) & Deduplication   │
       │  • Story Clustering, Velocity & Chronological Story Arcs   │
       │  • Entity Extraction, Ripple Engine & Zero-Day CVE Radar   │
       │  • SQLite Vault + Integrity-Guarded Private HF Sync        │
       └───────┬──────────────────────────┬─────────────────────────┘
               │                          │
               ▼                          ▼
  ┌─────────────────────────┐  ┌────────────────────────────────────┐
  │  Web Portal & SaaS API  │  │  Autonomous Multi-Channel Dispatch │
  │  • Editorial Desk (/)   │  │  • Telegram Pro Bot (6 Channels)   │
  │  • Intel Hub (/intel)   │  │  • 4:5 Retina Instagram Carousels  │
  │  • Story Arcs & Radar   │  │  • LinkedIn Decks & X Threads      │
  │  • Entity & CVE Pages   │  │  • Executive PDF Reports           │
  │  • Self-Service Portal  │  │  • Daily Newsletters & Slack       │
  │  • Native MCP Server    │  └────────────────────────────────────┘
  └────────────┬────────────┘
               │ Edge Proxy + Caching
               ▼
   [Cloudflare Worker: extrovertnerd.ravichauhanbhai26.workers.dev]
```

---

## Key Capabilities

- **13-Vertical Autonomous Tech Ingestion (`collectors.py`, `intelligence.py`, `timeline.py`):** Tracks 60+ curated sources across AI/ML, Silicon & Hardware, Cybersecurity/CISA Advisories, Cloud/DevOps, Space & DeepTech, CleanTech, Startups/VC, Web3, and regional EU/Asia tech — linking stories into chronological **Story Arcs** (`/arcs`, `/arc/{id}`) with contrarian signal detection and lead-time telemetry.
- **Institutional Intelligence Hub (`/intel`, `/radar`, `/entity/{name}`, `/cve/{id}`):**
  - Live **Zero-Day & CVE Security Radar**, **AI Economics & VC Dealflow metrics**, and entity **Battlecards**.
  - On-demand **PDF Report Generation** (`report_generator.py`) for individual stories, competitor Battlecards, VC Dealflow, Security Advisories, and Daily Digests.
- **Native AI Agent & SaaS Developer Layer (`api.py`, `auth_manager.py`, `agency_engine.py`):**
  - Built-in **Model Context Protocol (MCP) Server** (`/mcp`, `/api/v1/mcp/tools`) exposing structured search and intelligence tools to AI agents.
  - Self-service **User Portal** (`/portal`) with Magic-Link authentication, API key management, bookmarks, custom watchlists, developer webhooks, Stripe billing webhooks, and Agency white-label approval workflows.
  - Public syndication feeds (`/feed.json`, `/rss.xml`, `/sitemap.xml`, IndexNow).
- **Multi-Channel Publishing Engine (`platforms/`):**
  - **Telegram Pro Bot** (`bot_service.py`) dispatching across 6 dedicated vertical channels with interactive commands and subscriber management.
  - **Procedural 2K Retina Visual Engine** (`procedural_visual.py`) generating 2160×2700 → 1080×1350 4:5 Instagram carousels, LinkedIn executive decks, Twitter/X threads, Slack alerts, and email digests.

---

## Engineering & Security Guardrails

| Guardrail | Implementation |
|---|---|
| **Fail-Closed Auth & Billing** | Admin/webhook endpoints enforce secret verification and fail closed (`503`) when secrets are unset; Magic-Link portal auth uses signed tokens. |
| **Input & Path Safety** | SQL wildcard/path-traversal guards on dynamic report/PDF routes (`security.py`) and strict public proxy header checks. |
| **Resilient Persistence** | SQLite vault synced to a strictly private Hugging Face Dataset (`hf_vault_sync.py`) with integrity checks and zero local secrets in git. |
| **Automated Test Coverage** | Isolated test suites covering SaaS billing/auth, dispatchers, clustering, timeline arcs, and API security (`LOCAL_TEST_MODE=true`). |

---

## Local Setup & Environment

1. Create a virtual environment and install dependencies:
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and configure any optional tokens/secrets (never commit `.env`):
   - `HF_TOKEN`, `HF_DATASET_REPO` (optional private Hugging Face Dataset persistence)
   - `ADMIN_API_KEY`, `CLOUDFLARE_PROXY_SECRET`, `ENV=production`, `PUBLIC_PORTAL_URL`
   - Optional integrations: `TELEGRAM_BOT_TOKEN`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `META_ACCESS_TOKEN`, `LINKEDIN_ACCESS_TOKEN`, `SLACK_WEBHOOK_URL`
3. Run locally:
   ```bash
   .venv/bin/uvicorn api:app --host 127.0.0.1 --port 8000 --reload
   ```

---

## Related Projects in This Ecosystem
- **[Causal Lab (`MarketAnalysis`)](https://github.com/hamravichauhan/MarketAnalysis)** — Maps ExtrovertNerd + Meridian signals and SEC/NSE filings to 150 global stocks with a forward SHA-256 track record ([Live Demo](https://causal-lab.ravichauhanbhai26.workers.dev))
- **[Meridian (`meridian-geo`)](https://github.com/hamravichauhan/meridian-geo)** — Independent geopolitical intelligence & official data briefs with Number & Quote Lock ([Live Demo](https://meridian-geo.ravichauhanbhai26.workers.dev))

---

## License & Intellectual Property

**Copyright © 2026 Ravi Chauhan — All Rights Reserved.**

This repository is **source-available for portfolio, technical, and hackathon review only**. No permission is granted to copy, redistribute, re-host, modify, or commercialize this codebase without prior written permission. All production databases, private datasets, and credentials remain strictly private and excluded from this repository. See [LICENSE](LICENSE) for full terms.
