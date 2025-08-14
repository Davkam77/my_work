✅ Prod Checklist (Meta + токены + проверка отправки)
A. Подготовка в Meta for Developers

Создай приложение App type: Business.
Dashboard → Create App → Business.

Добавь продукт Messenger (Instagram Messaging).
Add product → Messenger; для IG — Instagram Graph API (или Instagram Messaging, если отдельно).

Свяжи Instagram Business/Creator с Facebook Page.
В Instagram: Settings → Account → Sharing to other apps → Facebook Page.

B. Разрешения и токены

В Graph API Explorer:

Выбери своё приложение (вверху).

Поставь permissions:
instagram_basic, instagram_manage_messages,
pages_manage_metadata, pages_show_list
(по надобности ещё pages_read_engagement).

Получи короткий user access token.

Обменяй короткий на long‑lived user token (60d):

GET https://graph.facebook.com/v23.0/oauth/access_token
  ?grant_type=fb_exchange_token
  &client_id={APP_ID}
  &client_secret={APP_SECRET}
  &fb_exchange_token={SHORT_TOKEN}


Получи Page Access Token:

GET https://graph.facebook.com/v23.0/me/accounts?access_token={LONG_LIVED_USER_TOKEN}


В ответе выбери нужную страницу → возьми access_token (это Page Access Token).
Сохрани также id страницы (это META_PAGE_ID).

Получи Instagram Business ID (если нужен для IG DM):

GET https://graph.facebook.com/v23.0/{META_PAGE_ID}
    ?fields=instagram_business_account
    &access_token={PAGE_ACCESS_TOKEN}


Извлеки instagram_business_account.id → это META_IG_BUSINESS_ID.

C. Webhooks

В .env задай:

META_VERIFY_TOKEN=changeme-verify-token   # или свой
META_APP_ID=...
META_APP_SECRET=...
META_PAGE_ID=...
META_IG_BUSINESS_ID=...
META_PAGE_ACCESS_TOKEN=...
META_GRAPH_VERSION=v23.0


(Опционально) OPENAI_API_KEY для 2-этапного LLM.

Перезапусти сервер и открой публичный HTTPS (ngrok/Render/Railway/VM+Nginx).

В Meta → Webhooks:

Verify URL: https://<твой-домен>/webhook

Verify Token: тот же, что в .env.

Подписки:
Page → messages, messaging_postbacks
Instagram → messages

Нажми Verify & Save (должен вернуть challenge).

D. Быстрый боевой тест отправки

Отправь себе сообщение в Messenger/IG (со своей Page/IG business). Бот должен ответить.

Или простая проверка через Graph (Messenger):

POST https://graph.facebook.com/v23.0/me/messages
  ?access_token={PAGE_ACCESS_TOKEN}
{
  "recipient": {"id": "<PSID_ПОЛЬЗОВАТЕЛЯ>"},
  "message": {"text": "Test ping"}
}


(PSID можно получить из входящего webhook-event — поле sender.id.)

⚠️ Для боевого использования вне роли разработчиков может потребоваться App Review на permissions. Для теста в ролях (Developers/Testers) — не нужно.

README — Meta IG + Messenger Bot (FastAPI)

Production‑ready каркас бота для Facebook Messenger и Instagram Direct на FastAPI с 2‑этапным AI-анализом:

Webhook verify + receive

2‑stage AI: классификация 20 интентов → генерация ответа

Авто‑детект языка (ru/ro), плейсхолдеры, настройки через .env

Безопасно из коробки (никаких токенов в коде)

1) Quickstart
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8113 --reload


Проверка локально:

http://localhost:8113/health  → {"ok":true,"version":"v23.0"}

2) Архитектура
app/
  main.py           # FastAPI: /health, /webhook, /__debug/simulate
  config.py         # настройки из .env (pydantic-settings)
  meta_client.py    # X-Hub подпись (опц.), отправка в Graph API me/messages
  nlp.py            # загрузка intents, классификация (LLM/локально), генерация
  prompts/
    intents_ru_ro.json   # 20 интентов: [{id,key,ru,ro}, ...]
.env.example
requirements.txt


Поток сообщений: Meta → /webhook → detect RU/RO → Этап‑1 (LLM/локально) → (если есть телефон → жёсткий роут collect_phone) → Этап‑2 (LLM/локально) → ответ (в проде уходит в Graph API).

3) Конфигурация .env
# ===== Meta / Graph =====
META_APP_ID=
META_APP_SECRET=
META_VERIFY_TOKEN=changeme-verify-token
META_PAGE_ID=
META_IG_BUSINESS_ID=
META_PAGE_ACCESS_TOKEN=
META_GRAPH_VERSION=v23.0

# ===== LLM (опционально) =====
LLM_PROVIDER=openai           # openai|none
OPENAI_API_KEY=
LLM_CLASSIFY_MODEL=gpt-4o-mini
LLM_GENERATE_MODEL=gpt-4o-mini

# ===== Бизнес-настройки =====
DEFAULT_LOCALE=ru
MANAGER_NAME=Имя менеджера
CONF_THRESHOLD=0.6

# ===== Сервер =====
HOST=0.0.0.0
PORT=8113


Без OPENAI_API_KEY — локальная классификация/генерация (шаблоны).

С OPENAI_API_KEY — 2‑этапный LLM (ID из 20 → генерация на RU/RO).

4) Интенты (20 штук)

app/prompts/intents_ru_ro.json (массив):

[
  { "id": 1, "key": "price_general", "ru": "…", "ro": "…" },
  { "id": 2, "key": "start_dates",   "ru": "…", "ro": "…" },
  ...
  { "id": 20,"key": "dev_general",   "ru": "…", "ro": "…" }
]


Плейсхолдеры: {client_name}, {manager_name}, {phone}, {group_date}, {group_schedule}.
Если ro пуст — берём ru, и LLM формирует ответ на румынском.

5) Локальное тестирование без токенов

Держи сервер в первом терминале. Во втором:

Разово для кириллицы в PowerShell:

[Console]::InputEncoding  = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Health
curl.exe "http://localhost:8113/health"

Verify webhook (GET)
curl.exe "http://localhost:8113/webhook?hub_mode=subscribe&hub_verify_token=changeme-verify-token&hub_challenge=12345"
# → 12345

Debug-симуляция ответа бота (рекомендуется)
# RU
$payload = @{ text = "Сколько стоит обучение?" } | ConvertTo-Json -Compress
Invoke-RestMethod -Uri "http://localhost:8113/__debug/simulate" -Method Post -ContentType "application/json; charset=utf-8" -Body $payload

# RO
$payload = @{ text = "Bună, mă interesează prețul" } | ConvertTo-Json -Compress
Invoke-RestMethod -Uri "http://localhost:8113/__debug/simulate" -Method Post -ContentType "application/json; charset=utf-8" -Body $payload

# Телефон
$payload = @{ text = "Мой номер +373 78 123 456" } | ConvertTo-Json -Compress
Invoke-RestMethod -Uri "http://localhost:8113/__debug/simulate" -Method Post -ContentType "application/json; charset=utf-8" -Body $payload


Ожидаешь JSON с lang, intent, intent_id, reply.

POST /webhook (боевой парсер JSON)
@'
{
  "object": "page",
  "entry": [
    {
      "id": "PAGE_ID",
      "time": 1690000000,
      "messaging": [
        {
          "sender":    { "id": "USER_1" },
          "recipient": { "id": "PAGE_ID" },
          "timestamp": 1690000001,
          "message":   { "mid": "m_1", "text": "Сколько стоит обучение?" }
        }
      ]
    }
  ]
}
'@ | Set-Content -Path payload_webhook.json -Encoding UTF8

curl.exe -X POST "http://localhost:8113/webhook" -H "Content-Type: application/json" --data-binary "@payload_webhook.json"
# → {"ok": true}


Ответ пользователю в FB/IG ты не увидишь без META_PAGE_ACCESS_TOKEN — это ожидаемо.

6) Настройка в Meta (боевой сценарий)

Привяжи IG Business/Creator к FB Page (в Instagram Settings).

Получи Page Access Token (см. чек-лист выше).

Включи Webhooks на публичном домене:

Verify URL: https://<домен>/webhook

Verify Token: как в .env

Подписки: Page → messages, messaging_postbacks; Instagram → messages.

Добавь в роли тестовые аккаунты, чтобы тестить без App Review.

Отправь тестовое сообщение в Page/IG — бот ответит.

7) Отправка через Graph (ручная проверка)

Messenger:

curl -X POST "https://graph.facebook.com/v23.0/me/messages?access_token=$PAGE_ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "recipient": { "id": "PSID_ПОЛЬЗОВАТЕЛЯ" },
    "message":   { "text": "Test ping" }
  }'


Instagram (Messaging через Graph): формат зависит от версии API и включенных возможностей. В проде мы отправляем из кода (meta_client.send_text) одинаково — API сам роутит по PSID/IGSID.

8) Эксплуатация

Локально:

uvicorn app.main:app --host 0.0.0.0 --port 8113 --reload


Прод:

Любой 24/7-хостинг (VM/Docker/Render/Fly/Railway).

HTTPS обязателен.

Логи — в stdout/лог-платформы. Добавь дополнительное логирование ответов Graph API при желании.

9) Кастомизация

Тексты → app/prompts/intents_ru_ro.json.

Имя менеджера → .env: MANAGER_NAME.

Порог уверенности → .env: CONF_THRESHOLD.

Новые интенты: добавь объект в массив (увеличь id), перезапуск — индекс пересоберётся.

Телефон: регулярка в main.py (подхватывает международные форматы, можно расширить).

10) Трoubleshooting

ModuleNotFoundError: pydantic_settings → pip install -r requirements.txt.

{"detail":"Bad JSON"} при POST → шли JSON как файл (--data-binary "@file.json") или через Invoke-RestMethod + ConvertTo-Json.

«Крокозябры» в PowerShell → выставь UTF‑8 (см. команды выше) либо выводи в файл Out-File -Encoding utf8.

Verify Webhook 403 → verify token в URL ≠ .env; перезапусти сервер; убери скобки/кириллицу.

Нет ответа в чат в проде → проверь PAGE_ACCESS_TOKEN, подписки, окно 24ч и ошибки Graph API.

LLM не работает → проверь OPENAI_API_KEY, модели, интернет‑доступ сервера.