"""
Hugging Face Spaces (Gradio / ZeroGPU SDK) entrypoint for ExtrovertNerd Tech Intelligence.
Imports `spaces` first, disables Gradio SSR mode so it does not pre-bind port 7860,
restores the persisted SQLite vault from HF Dataset (if configured),
mounts a lightweight Gradio control panel at /gradio onto the main FastAPI portal (/),
and starts Uvicorn on the Space-assigned port.
"""

import os
import inspect

os.environ["GRADIO_SSR_MODE"] = "false"

try:
    import spaces
except ImportError:
    class _LocalSpacesShim:
        @staticmethod
        def GPU(fn=None, **_kwargs):
            return fn if fn is not None else (lambda f: f)
    spaces = _LocalSpacesShim()

# Restore persisted tech_vault.db before api.py initializes SQLite tables
try:
    from hf_vault_sync import restore_vault_from_hf
    restore_vault_from_hf()
except Exception as sync_err:
    print(f"[HF BOOT] Vault restore notice: {sync_err}")

import gradio as gr
import uvicorn

from api import app as fastapi_app
from vault import get_vault_stats
import ai_analyst  # Ensure ZeroGPU registers @spaces.GPU handlers at startup


def _status_snapshot() -> str:
    stats = get_vault_stats()
    return (
        f"Status: ONLINE\n"
        f"Total Stories: {stats.get('total_stories', 0)}\n"
        f"Categories: {stats.get('by_category', {})}"
    )


@spaces.GPU
def _gpu_health_check() -> str:
    return _status_snapshot()


with gr.Blocks(title="ExtrovertNerd Engine Console") as gradio_console:
    gr.Markdown("## ExtrovertNerd Tech Intelligence — Engine Console")
    gr.Markdown("Main web portal is served at `/` and REST API at `/api/v1/*`.")
    status_box = gr.Textbox(label="Vault Telemetry", value=_status_snapshot, lines=4)
    refresh_btn = gr.Button("Refresh Vault Stats")
    refresh_btn.click(fn=_gpu_health_check, outputs=status_box)


# Keep '/' serving templates/index.html; mount Gradio at '/gradio' so ZeroGPU detects @spaces.GPU on startup
_is_real_spaces = not isinstance(spaces, type) and getattr(spaces, "__name__", "") == "spaces"
if _is_real_spaces or os.getenv("ENABLE_GRADIO_UI", "true").lower() == "true":
    mount_kwargs = {"path": "/gradio"}
    if "ssr_mode" in inspect.signature(gr.mount_gradio_app).parameters:
        mount_kwargs["ssr_mode"] = False
    app = gr.mount_gradio_app(fastapi_app, gradio_console, **mount_kwargs)
else:
    app = fastapi_app


if __name__ == "__main__":
    port = int(os.getenv("GRADIO_SERVER_PORT") or os.getenv("PORT") or "7860")
    print(
        f"[HF BOOT] Binding Uvicorn on 0.0.0.0:{port} "
        f"(GRADIO_SERVER_PORT={os.getenv('GRADIO_SERVER_PORT')}, PORT={os.getenv('PORT')})"
    )
    uvicorn.run(app, host="0.0.0.0", port=port, reload=False)
