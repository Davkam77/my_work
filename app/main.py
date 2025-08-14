from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import PlainTextResponse
from .config import settings
from .meta_client import verify_xhub_signature, send_text
from .nlp import (
    detect_lang,
    classify,
    classify_llm,      # Этап-1 (LLM)
    generate_reply,
    generate_via_llm,  # Этап-2 (LLM)
    KEY_TO_ID
)
import json
import re

app = FastAPI(title="Meta IG+Messenger Bot")

@app.get("/health")
async def health():
    return {"ok": True, "version": settings.META_GRAPH_VERSION}

# Webhook verification (GET)
@app.get("/webhook", response_class=PlainTextResponse)
async def verify(hub_mode: str | None = None,
                 hub_challenge: str | None = None,
                 hub_verify_token: str | None = None):
    if hub_mode == "subscribe" and hub_verify_token == settings.META_VERIFY_TOKEN:
        return hub_challenge or ""
    raise HTTPException(status_code=403, detail="Verification failed")

# Webhook receiver (POST)
@app.post("/webhook")
async def webhook(request: Request):
    raw = await request.body()
    # Optional signature check
    if not verify_xhub_signature(raw, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(status_code=403, detail="Bad signature")

    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Bad JSON")

    async def handle_incoming(sender_id: str, text: str):
        if not sender_id or not text:
            return

        # Language detect
        lang = detect_lang(text)

        # Stage A — classify (LLM if доступен, иначе локальный фолбэк)
        use_llm = (settings.LLM_PROVIDER == "openai" and bool(settings.OPENAI_API_KEY))
        if use_llm:
            intent, conf, intent_id = await classify_llm(text, lang_hint=lang)
        else:
            intent, conf = classify(text)
            intent_id = KEY_TO_ID.get(intent, 19)

        # Phone extraction → жёсткий роут
        phone = None
        m = re.search(r"(\+?\d[\d\s\-()]{6,})", text)
        if m:
            phone = re.sub(r"\D", "", m.group(1))
            intent = "collect_phone"

        # Stage B — generate reply (LLM приоритетно; collect_phone — шаблон)
        variables = {
            "client_name": "",
            "manager_name": settings.MANAGER_NAME,
            "phone": phone or "",
            "group_date": "скоро",
            "group_schedule": "будни/вечер",
            "intent_id": intent_id,
        }

        if use_llm and intent != "collect_phone":
            reply = await generate_via_llm(intent, lang, variables)
        else:
            reply = generate_reply(intent, lang, variables)

        await send_text(sender_id, reply)

    # Meta may send batches; handle both Messenger and IG styles
    object_type = (data or {}).get("object")  # 'page' or 'instagram'
    entries = (data or {}).get("entry", [])

    for entry in entries:
        # Messenger / IG via Messenger API: unified "messaging" array
        messaging = entry.get("messaging") or []
        for event in messaging:
            sender_id = (event.get("sender") or {}).get("id")
            message = event.get("message") or {}
            postback = event.get("postback") or {}
            text = message.get("text") or postback.get("title") or ""
            await handle_incoming(sender_id, text)

        # Instagram Graph Webhooks "changes" shape (IG DM)
        changes = entry.get("changes") or []
        for change in changes:
            value = change.get("value") or {}
            for msg in value.get("messages", []) or []:
                sender_id = (msg.get("from") or {}).get("id")
                text = msg.get("text") or ""
                await handle_incoming(sender_id, text)

    return {"ok": True}

