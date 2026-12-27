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

An autonomous, 24/7 multi-source **Tech, AI, Cybersecurity & Startup Intelligence Portal**, **MCP Server**, **B2B Executive Report Engine**, and **Multi-Channel Publishing Pipeline** — built with FastAPI, SQLite, self-hosted/open-weight intelligence pipelines, and Cloudflare Workers.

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

- **13-Vertical Autonomous Tech Ingestion (`collectors.py`, `intelligence.py`, `timeline.py`):** Tracks 60+ curated sources across AI/ML, Silicon & Hardware, Cybersecurity/CISA Advisories, Cloud/DevOps, Space & DeepTech, CleanTech, Startups/VC, Web3, and regional EU/Asia tech — clustering stories into evolving **Story Arcs** (`/arcs`, `/arc/{id}`) with velocity tracking and contrarian signals.
- **Institutional Intelligence Hub (`/intel`, `/radar`, `/entity/{name}`, `/cve/{id}`):**
  - Live **Zero-Day & CVE Security Radar**, **AI Economics & VC Dealflow metrics**, **Lead-Time Telemetry**, and entity **Battlecards**.
  - On-demand **PDF Report Generation** (`report_generator.py`) for individual stories, competitor Battlecards, Dealflow, Security Advisories, and Daily Digests.
- **Native AI Agent & Developer API (`api.py`):**
  - Built-in **Model Context Protocol (MCP) Server** (`/mcp`, `/api/v1/mcp/tools`) so external AI agents can query structured tech intelligence directly.
  - Self-service **User Portal** (`/portal`) with Magic-Link authentication, API key management, bookmarks, custom watchlists, developer webhooks, and public JSON/RSS feeds (`/feed.json`, `/rss.xml`).
  - Agency white-label workspace & approval workflow engine (`agency_engine.py`) + optional Stripe subscription webhooks.
- **Multi-Channel Publishing Engine (`platforms/`):**
  - **Telegram Pro Bot** (`bot_service.py`) dispatching to 6 dedicated vertical channels with interactive commands and subscriber management.
  - **Procedural 2K Retina Visual Engine** (`procedural_visual.py`) generating 4:5 Instagram carousels, LinkedIn executive decks, Twitter/X threads, Slack alerts, and email digests.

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

## License & Intellectual Property

**Copyright © 2026 Ravi Chauhan — All Rights Reserved.**

This repository is **source-available for portfolio, technical, and hackathon review only**. No permission is granted to copy, redistribute, re-host, modify, or commercialize this codebase without prior written permission. All production databases, private datasets, and credentials remain strictly private and excluded from this repository. See [LICENSE](LICENSE) for full terms.
