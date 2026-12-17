web: ENABLE_BOT_SERVICE=false ENABLE_AUTONOMOUS_DAEMON=false uvicorn api:app --host 0.0.0.0 --port ${PORT:-8000}
bot: python bot_service.py
worker: python autonomous_engine.py --interval 60
