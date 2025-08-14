# app/nlp.py
from typing import Dict, Tuple, Any
import json, re, pathlib
from langdetect import detect
from rapidfuzz import fuzz
import httpx
from .config import settings


# ===== Загрузка каталога интентов (поддержка массива или словаря) =====
CATALOG_PATH = pathlib.Path(__file__).parent / "prompts" / "intents_ru_ro.json"

with open(CATALOG_PATH, "r", encoding="utf-8") as f:
    _raw = json.load(f)

# Формат 1: массив [{id,key,ru,ro}, ...]  — предпочтительный (твоя текущая версия)
if isinstance(_raw, list):
    INTENT_INDEX = [it["key"] for it in _raw]  # порядок = id
    CATALOG: Dict[str, Dict[str, str]] = {it["key"]: {"ru": it["ru"], "ro": it["ro"]} for it in _raw}
# Формат 2: словарь {key:{ru,ro}}
elif isinstance(_raw, dict):
    CATALOG = _raw
    INTENT_INDEX = list(CATALOG.keys())
else:
    raise ValueError("intents_ru_ro.json: неподдерживаемый формат")

ID_TO_KEY = {i + 1: k for i, k in enumerate(INTENT_INDEX)}
KEY_TO_ID = {k: i + 1 for i, k in enumerate(INTENT_INDEX)}

# ===== Детект языка =====
def detect_lang(text: str) -> str:
    try:
        lang = detect(text)
        if lang.startswith("ru"): return "ru"
        if lang.startswith("ro"): return "ro"
    except Exception:
        pass
    return settings.DEFAULT_LOCALE

# ===== Локальный (резервный) классификатор (keyword + fuzzy) =====
_KEYWORDS = {
    "price_general": ["сколько стоит", "цена", "стоимость", "прейс", "pric"],
    "start_dates": ["когда старт", "набор", "дата", "старт курса"],
    "tracks_list": ["направления", "какие курсы", "выбрать"],
    "program_scope": ["что входит", "программа", "модули"],
    "format_modes": ["онлайн", "офлайн", "записи", "формат"],
    "locations": ["где проходит", "филиал", "адрес", "район"],
    "specific_module": ["модуль", "блок", "конкретный модуль"],
    "price_short": ["сколько стоит", "стоимость"],
    "schedule_course": ["график", "расписание", "в какие дни"],
    "collect_phone": ["мой номер", "телефон", "+373", "+7", "+374", "+40"],
    "thank_you_followup": ["спасибо", "ок", "жду"],
    "needs_assessment": ["?"],
    "networks": ["сети", "сетевые", "network"],
    "graphic_design": ["графический", "photoshop", "illustrator"],
    "interior_design": ["интерьер", "дизайн интерьера"],
    "uiux": ["ui", "ux", "figma"],
    "kids_mca": ["ребёнок", "дет", "mca", "малая"],
    "kids_camp": ["лагерь", "camp"],
    "qa": ["qa", "тестир", "quality"],
    "dev_general": ["разработк", "developer", "программирован"],
    "web_dev": ["web", "веб", "frontend", "full-stack"],
    "objections": ["нет времени", "в переписке", "нужен прайс", "молчит"],
}

def _keyword_score(text: str, intent: str) -> int:
    best = 0
    for kw in _KEYWORDS.get(intent, []):
        best = max(best, fuzz.partial_ratio(text.lower(), kw))
    return best

def classify(text: str) -> Tuple[str, float]:
    """Резервная классификация: (intent_key, confidence 0..1)."""
    scores = {intent: _keyword_score(text, intent) for intent in CATALOG.keys()}
    intent, score = max(scores.items(), key=lambda kv: kv[1])
    conf = score / 100.0
    if conf < settings.CONF_THRESHOLD:
        return ("needs_assessment", conf)
    return (intent, conf)

# ===== Генерация ответа (шаблон + подстановка плейсхолдеров) =====
def generate_reply(intent: str, lang: str, variables: Dict[str, Any]) -> str:
    # Фолбэк: если нет нужного языка — взять RU, затем needs_assessment (RU/RO)
    tpl = (
        CATALOG.get(intent, {}).get(lang)
        or CATALOG.get(intent, {}).get("ru")
        or CATALOG.get("needs_assessment", {}).get(lang)
        or CATALOG.get("needs_assessment", {}).get("ru")
    )
    if not tpl:
        return "Спасибо! Давайте уточним пару деталей, чтобы подсказать точнее."

    def repl(m):
        key = m.group(1)
        return str(variables.get(key, f"{{{key}}}"))
    return re.sub(r"{(.*?)}", repl, tpl)

# ===== OpenAI (этап-1: выбор ID) =====
def _openai_headers() -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }

async def _openai_chat(messages: list[dict], model: str, temperature: float = 0.0) -> str:
    url = "https://api.openai.com/v1/chat/completions"
    payload = {"model": model, "messages": messages, "temperature": temperature}
    async with httpx.AsyncClient(timeout=25) as client:
        r = await client.post(url, headers=_openai_headers(), json=payload)
        r.raise_for_status()
        data = r.json()
        return data["choices"][0]["message"]["content"]

async def classify_llm(text: str, lang_hint: str | None = None) -> tuple[str, float, int]:
    """
    Этап-1 с OpenAI: вернуть (intent_key, confidence, intent_id).
    Если API недоступен/ошибка — фолбэк на локальную классификацию.
    """
    intents_table = [{"id": i + 1, "key": k} for i, k in enumerate(INTENT_INDEX)]
    sys = (
        "Ты маршрутизатор. Выбери ОДИН intent по смыслу текста пользователя из таблицы. "
        "Верни ТОЛЬКО JSON {\"id\":<1..20>,\"key\":\"<str>\",\"confidence\":<0..1>}. "
        "Если не уверен — используй id 12 (needs_assessment) с confidence <= 0.6."
    )
    usr = f"Text: {text}\nIntents: {json.dumps(intents_table, ensure_ascii=False)}"

    try:
        raw = await _openai_chat(
            [{"role": "system", "content": sys}, {"role": "user", "content": usr}],
            model=getattr(settings, "LLM_CLASSIFY_MODEL", settings.LLM_MODEL),
            temperature=0.0,
        )
        data = json.loads(raw)
        intent_id = int(data.get("id", 12))
        key = ID_TO_KEY.get(intent_id, "needs_assessment")
        conf = float(data.get("confidence", 0.5))
        return (key, conf, intent_id)
    except Exception:
        key, conf = classify(text)
        return (key, conf, KEY_TO_ID.get(key, 12))

# ===== OpenAI (этап-2: ответ по выбранному ID/языку) =====
async def generate_via_llm(intent_key: str, lang: str, variables: dict) -> str:
    """
    Этап-2: берём шаблон intent_key (если ro пуст — берём ru), просим LLM выдать чистый ответ на нужном языке.
    """
    tpl = (
        CATALOG.get(intent_key, {}).get(lang)
        or CATALOG.get(intent_key, {}).get("ru")
        or CATALOG.get("needs_assessment", {}).get(lang)
        or CATALOG.get("needs_assessment", {}).get("ru")
    ) or "Спасибо! Давайте уточним пару деталей, чтобы подсказать точнее."

    sys = (
        "Ты менеджер образовательной академии. Пиши вежливо, коротко, без канцелярита. "
        f"Язык ответа: {lang}. Сохраняй смысл шаблона; плейсхолдеры уже подставлены."
    )
    usr = json.dumps({"template": tpl, "variables": variables}, ensure_ascii=False)

    try:
        return await _openai_chat(
            [{"role": "system", "content": sys}, {"role": "user", "content": usr}],
            model=getattr(settings, "LLM_GENERATE_MODEL", settings.LLM_MODEL),
            temperature=0.2,
        )
    except Exception:
        return generate_reply(intent_key, lang, variables)
