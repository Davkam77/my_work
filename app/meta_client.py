import hmac, hashlib, json, httpx
from typing import Any, Dict
from .config import settings

GRAPH_BASE = f"https://graph.facebook.com/{settings.META_GRAPH_VERSION}"

def verify_xhub_signature(raw_body: bytes, xhub_sig_256: str | None) -> bool:
    """Optional signature check (X-Hub-Signature-256). Only if APP_SECRET is set."""
    if not settings.META_APP_SECRET or not xhub_sig_256:
        return True
    try:
        expected = 'sha256=' + hmac.new(
            settings.META_APP_SECRET.encode('utf-8'),
            msg=raw_body,
            digestmod=hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, xhub_sig_256)
    except Exception:
        return False

async def send_text(recipient_id: str, text: str) -> Dict[str, Any]:
    """Send a plain text message to Messenger/IG via Page Access Token."""
    if not settings.META_PAGE_ACCESS_TOKEN:
        return {"ok": False, "error": "No PAGE_ACCESS_TOKEN set"}
    url = f"{GRAPH_BASE}/me/messages"
    payload = {
        "recipient": {"id": recipient_id},
        "messaging_type": "RESPONSE",
        "message": {"text": text[:2000]}
    }
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(url, params={"access_token": settings.META_PAGE_ACCESS_TOKEN}, json=payload)
        try:
            data = r.json()
        except Exception:
            data = {"status_code": r.status_code, "text": r.text}
        return {"ok": r.status_code in (200, 202), "response": data}
