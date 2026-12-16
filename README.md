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

# ExtrovertNerd Enterprise Tech Intelligence

Autonomous multi-source tech intelligence portal, Telegram Pro bot, and 24/7 synthesis pipeline.

## Hugging Face Spaces Setup (`Ravi486chauhan/NEW_gen_data`)

1. *(Recommended for persistent database across restarts)* Create a **Private Dataset** on Hugging Face (e.g. `Ravi486chauhan/extrovertnerd-vault`) and generate a **Write** Access Token (`https://huggingface.co/settings/tokens`).
2. Add the following inside **Space Settings -> Variables and secrets**:
   - **Secrets:**
     - `HF_TOKEN`: Your HF write token (for `tech_vault.db` backup/restore)
     - `HF_DATASET_REPO`: `Ravi486chauhan/extrovertnerd-vault`
     - `TELEGRAM_BOT_TOKEN` / `TELEGRAM_PRO_BOT_TOKEN`
     - `TELEGRAM_VIP_CHANNEL_ID`, `TELEGRAM_CHANNEL_AI`, `TELEGRAM_CHANNEL_SECURITY`, `TELEGRAM_CHANNEL_SPACE`, `TELEGRAM_CHANNEL_DEV`, `TELEGRAM_CHANNEL_STARTUPS`
     - `ADMIN_API_KEY`
     - *(Optional)* `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `META_ACCESS_TOKEN`, `LINKEDIN_ACCESS_TOKEN`, `TWITTER_BEARER_TOKEN`, `SLACK_WEBHOOK_URL`
   - **Variables:**
     - `ENV`: `production`
     - `PUBLIC_PORTAL_URL`: `https://extrovertnerd.ravichauhanbhai26.workers.dev`
     - `AUTONOMOUS_INTERVAL`: `60`
     - *(Optional)* `INDEXNOW_KEY`: Random 16-64 char alphanumeric key served at `/indexnow-key.txt`
     - *(Optional)* `GA_MEASUREMENT_ID`: Google Analytics 4 measurement ID (e.g. `G-XXXXXXXXXX`)
     - *(Optional Secret)* `CLOUDFLARE_PROXY_SECRET`: Shared secret matching `X-ExtrovertNerd-Proxy-Secret` from Cloudflare Worker
3. Push this repository to Hugging Face:
   ```bash
   git remote add hf https://huggingface.co/spaces/Ravi486chauhan/NEW_gen_data
   git push hf main
   ```
