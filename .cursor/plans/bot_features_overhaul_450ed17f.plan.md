---
name: Bot Features Overhaul
overview: "Комплексная доработка мини-игры «Р», Telegram Business, модерации и инфраструктуры: исправление багов (найм, автоответчик, -смс), новая система улучшений и налогов, автоудаление сообщений, бэкап БД, GRAM-обмен и расширение Business-функций."
todos:
  - id: fix-hire-display
    content: "Исправить найм ур.2: полное списание 75k + явное отображение зарплаты vs стоимости найма"
    status: completed
  - id: fix-business-autoreply
    content: "Реализовать UI автоответчика Business: cat:autoreply, add/edit/delete triggers, fix night freq FSM"
    status: completed
  - id: fix-sms-delete
    content: Middleware трекинга сообщений + исправление -смс (reply N msgs, max 100)
    status: completed
  - id: work-upgrades
    content: "Система р улучшения: БД upgrades_json, inline-меню, все 4 категории улучшений"
    status: completed
  - id: work-economy-tax
    content: Налоги 10%/15%, команда р казна, КД -1ч за уровень работы
    status: completed
  - id: work-autodelete-mining
    content: Автоудаление сообщений Р через 24ч + команда р майнинг-заглушка
    status: completed
  - id: db-backup
    content: Ежедневный zip data/ в ЛС bot_admin_ids через scheduler
    status: completed
  - id: business-mute-stats
    content: "Business: .молчать/.говори, новый antispam, статистика ЛС, inline-кнопки в тексте"
    status: completed
  - id: business-nft
    content: "Business категория NFT/Stars: цены, профит, история подарков"
    status: completed
  - id: automod-ai
    content: "AI+regex automod: маты-обфускация, все ссылки, спам+мут+удаление"
    status: completed
  - id: gram-exchange
    content: Обменять gram [₽] с API-курсом TON + профит в gram
    status: completed
  - id: premium-emoji-audit
    content: Аудит e() по боту + fix channel comments entities/premium
    status: completed
isProject: false
---

# План доработки Fresko Helper Bot

## Текущее состояние (ключевые находки)


| Область            | Статус                                                                                                     |
| ------------------ | ---------------------------------------------------------------------------------------------------------- |
| Мини-игра «Р»      | Работа/бизнес/казино есть; **нет** улучшений, налогов, `р майнинг`, автоудаления                           |
| Найм ур. 2         | `hire_cost = 75_000`, зарплата за смену **5_000–25_000** — пользователь путает стоимость найма с доходом   |
| КД работы          | Фиксированный 24ч для всех уровней (`[work_game.py](bot/services/work_game.py)`)                           |
| Казна              | Только для ограбления; команды `р казна` нет                                                               |
| Business автоответ | Кнопка `tg:cat:autoreply` **не обрабатывается**; добавление триггеров недоступно из UI                     |
| Business антиспам  | Блок-лист + `blockUser`; часть callback-кнопок не реализована                                              |
| `-смс`             | Лимит 50; трекинг только в `[chat.py](bot/handlers/chat.py)` — команды «Р» **не попадают** в `message_log` |
| Бэкап БД           | Отсутствует                                                                                                |
| GRAM               | Только ₽/$; TON/GRAM нет                                                                                   |
| NFT/Stars          | Не реализовано (API есть в aiogram 3.13+)                                                                  |


---

## Фаза 1 — Критические исправления

### 1.1 Найм на работу (ур. 2) + отображение зарплаты

**Файлы:** `[bot/handlers/work_game.py](bot/handlers/work_game.py)`, `[bot/services/work_game.py](bot/services/work_game.py)`, `[bot/database.py](bot/database.py)`

- Аудит `work_hire()`: убедиться, что списывается полный `job.hire_cost` (75_000 для ур. 2).
- Запретить повторный найм на ту же работу; при найме показывать:
  - «Списано: **75.000 ₽**»
  - «Зарплата за смену: **5.000–25.000 ₽**» (отдельно от стоимости найма)
- В меню работ и профиле явно разделить **стоимость найма** и **диапазон заработка**.
- Логировать транзакцию найма (до/после баланса) для отладки.

### 1.2 Автоответчик Telegram Business

**Файл:** `[bot/handlers/business.py](bot/handlers/business.py)`

**Корень проблемы:** в `tg_callbacks()` нет ветки `cat == "autoreply"` (строки 414–451).

Добавить полноценный UI:

- Экран автоответа: вкл/выкл, список триггеров, кнопки «Добавить», «Удалить», «Изменить ответ».
- FSM: отдельные состояния для слова и ответа (исправить конфликт `night_text` ↔ частота).
- Исправить баг частоты ночного режима: при нажатии «Частота» число попадает в `na["text"]` вместо `na["frequency"]` — добавить `TgStates.night_freq` и отдельный handler.
- Отправка через `prepare_message_content()` + `send_formatted_message()` для premium-эмодзи.
- Реализовать недостающие callback: `tg:asp:limit:val`, `tg:asp:window`, `tg:asp:warn_cnt`, `tg:asp:blocked`.

### 13 Команда `-смс`

**Файлы:** `[bot/services/moderation.py](bot/services/moderation.py)`, `[bot/middlewares/chat_db.py](bot/middlewares/chat_db.py)` (новый middleware или расширение)

- Перенести `track_chat_message()` в middleware для **всех** групповых сообщений (включая «Р», «К», мод-команды).
- Трекать не только text, но и caption (медиа).
- Увеличить `SMS_DELETE_MAX` с 50 до **100**.
- Исправить логику с reply:
  - Запрашивать ровно `N` сообщений пользователя из `message_log`.
  - Reply-сообщение включать **дополнительно**, не уменьшая N.
- Без reply: удалять N последних сообщений чата (текущая логика, но с полным трекингом).

```mermaid
flowchart LR
    msg[GroupMessage] --> mw[MessageTrackMiddleware]
    mw --> log[message_log]
    sms["-смс N reply"] --> fetch["get_user_message_ids N"]
    fetch --> del[delete_message batch]
```



---

## Фаза 2 — Мини-игра «Р»: экономика и улучшения

### 2.1 Схема БД для улучшений

**Файлы:** `[bot/db_paths.py](bot/db_paths.py)`, `[bot/database.py](bot/database.py)`

Добавить в `work_players`:

```sql
upgrades_json TEXT DEFAULT '{}'
business_slots INTEGER DEFAULT 1
gram_cents INTEGER DEFAULT 0
rub_spent_on_gram INTEGER DEFAULT 0
```

`upgrades_json` хранит счётчики:

- `work_income_lvl` (0–6, +5% за уровень)
- `work_cd_reduces` (0–3, −30 мин)
- `illegal_stealth` (0–3)
- `illegal_cd_reduces` (0–12)
- `casino_no_limit` (bool)

### 2.2 КД работы по уровню

**Файл:** `[bot/services/work_game.py](bot/services/work_game.py)`

```python
effective_cd = 24*3600 - job_level*3600 - upgrades_cd_reduce
```

- Ур. 1 → 23ч, ур. 2 → 22ч, … ур. 7 → 17ч (+ улучшения −30мин × до 3).

### 2.3 Команда `р улучшения`

**Файл:** `[bot/handlers/work_game.py](bot/handlers/work_game.py)`

Inline-кнопки: **Бизнес | Работа | Казино | Нелегал**


| Категория | Улучшение              | Цена                                | Макс                      |
| --------- | ---------------------- | ----------------------------------- | ------------------------- |
| Бизнес    | +1 слот                | 25M / 500M                          | 2 покупки (итого 3 слота) |
| Работа    | +5% доход              | 1M → 35M → 80M → 150M → 300M → 500M | 6                         |
| Работа    | −30 мин КД             | 5M                                  | 3                         |
| Казино    | снять лимит 3 игр/день | 1M                                  | 1                         |
| Нелегал   | −шанс поимки           | 500K / 2M / 5M                      | 3                         |
| Нелегал   | −1ч КД ограбления      | 500K + n×750K                       | 12                        |


- Бизнес-слоты: новая таблица `work_owned_businesses` для нескольких preset-бизнесов; custom-бизнес учитывается отдельно.
- Нелегал: базовый шанс поимки 30%, каждое улучшение −5% (до 15%).

### 2.4 Налоги и казна

**Файлы:** `[bot/services/work_economy.py](bot/services/work_economy.py)`, `[bot/handlers/work_game.py](bot/handlers/work_game.py)`

- **Работа/бизнес:** 10% от gross → `work_chat_meta.treasury`.
- **Казино выигрыш:** 15% gross → казна; игрок получает **85%** payout (на 15% меньше).
- Новая команда `**р казна`** — показ баланса казны.
- В сообщениях о заработке показывать «начислено X (налог Y → казна)».

### 2.5 Автоудаление сообщений «Р» (24ч)

- Таблица `work_game_messages (chat_id, message_id, created_at)`.
- При каждой команде «Р»/«К» и ответе бота — запись ID.
- Scheduler в `[bot/services/scheduler.py](bot/services/scheduler.py)`: каждые 10 мин удалять сообщения старше 24ч.

### 2.6 Прочее по «Р»

- `**р майнинг**` → заглушка: «Мне было лень доделать эту функцию поэтому доделаю потом».
- **GRAM-обмен** (см. фазу 4).

---

## Фаза 3 — Telegram Business

### 3.1 Антиспам (новая логика)

**Файл:** `[bot/handlers/business.py](bot/handlers/business.py)`

- Убрать `blockUser` и блок-лист как основной механизм.
- При превышении лимита: **удалять** сообщения спама, выдавать предупреждение.
- После N предупреждений — продолжать удалять все сообщения пользователя (soft-mute через in-memory `muted_peers` + persist в `settings_json`).
- Сохранять удалённые тексты в буфер для `.говори`.

### 3.2 `.молчать` / `.говори`

- Обработка **до** `return` для owner-сообщений (строка 756).
- `.молчать` (owner пишет в DM клиента): удалить команду → «Пользователь замучен» → все сообщения этого user_id удаляются.
- `.говори`: «Пользователь размучен» + отправить TXT со всеми удалёнными сообщениями.
- Хранить: `muted_users: {peer_id: {muted_at, deleted_messages[]}}` в settings_json.

### 3.3 Статистика Business

Новая категория в `/tg` панели:

- Сообщений от пользователя за неделю
- Слов, полученных в ЛС (inbound word count)
- Слов, написанных owner в ЛС (outbound — трекать owner messages отдельно)

Таблица `business_dm_stats (owner_id, peer_id, day_key, inbound_msgs, inbound_words, outbound_words)`.

### 3.4 Inline-кнопки в тексте

Синтаксис owner-сообщения:

```
Привет()текст кнопки()https://ссылка()
```

- Удалить исходное сообщение owner.
- Отправить «Привет» с inline URL-кнопкой через `business_connection_id`.

### 3.5 NFT-подарки и Stars

Новая категория «NFT / Stars» в `/tg`:

- `get_business_account_gifts()` — текущие подарки и цена в GRAM/TON.
- При получении gift-сообщения — запись в `business_gift_history`:
  - `gift_id`, `from_user`, `received_at`, `price_gram_at_receive`, `current_price_gram`, `profit_pct`
- История передач: кто подарил → кому owner отдал.
- Требует прав `can_view_gifts_and_stars` при подключении Business (документировать в `/tg`).

---

## Фаза 4 — Модерация, CMS, инфраструктура

### 4.1 Автомодерация с ИИ

**Файлы:** `[bot/services/auto_moderation.py](bot/services/auto_moderation.py)`, новый `[bot/services/ai_moderation.py](bot/services/ai_moderation.py)`, `[bot/config.py](bot/config.py)`

- Env: `OPENAI_API_KEY`, `AI_MODERATION_ENABLED=1`.
- Pipeline: regex (быстро) → при сомнении / обфускации (`Bлять`, leet) → LLM yes/no «contains profanity/spam/link».
- Расширить детект ссылок: `t.me`, `telegram.me`, `@channel`, `discord.gg`, IP, punycode, `[dot]`.
- Спам: при срабатывании — удалить **все** сообщения из bucket + мут.
- Fallback без API: улучшенная нормализация + расширенный словарь.

### 4.2 Комментарии канала (premium + форматирование)

**Файлы:** `[bot/handlers/bot_admin.py](bot/handlers/bot_admin.py)`, `[bot/handlers/chat.py](bot/handlers/chat.py)`

- При сохранении текста: принимать forwarded message с entities (bold, italic, premium emoji).
- При отправке: `entities_from_json()` + `parse_mode=None` (уже частично есть — проверить merge bold/italic с premium).
- Добавить preview после сохранения.

### 4.3 Premium emoji по всему боту

**Файл:** `[bot/emoji_registry.py](bot/emoji_registry.py)`

- Аудит всех handlers: заменить «голые» Unicode-эмодзи на `e('...')`.
- Дополнить `EMOJI_IDS` для игровых эмодзи (💼, 🎰, 🏢, ⏳, 👔 и др.).
- Приоритет: тексты мини-игры «Р», Business-панель, мод-панель.

### 4.4 GRAM-валюта и API-курс

**Файлы:** новый `[bot/services/gram_rate.py](bot/services/gram_rate.py)`, `[bot/handlers/work_game.py](bot/handlers/work_game.py)`

- Курс TON/GRAM через CoinGecko API (`the-open-network`) с кешем 5 мин.
- Команды: `Обменять gram [сумма в ₽]`, отображение GRAM в `профит`.
- Поля `gram_cents`, `rub_spent_on_gram` в `work_players`.
- Scheduler: обновление курса каждый час.

### 4.5 Бэкап БД (каждые 24ч)

**Файлы:** новый `[bot/services/db_backup.py](bot/services/db_backup.py)`, `[bot/services/scheduler.py](bot/services/scheduler.py)`

- Zip всей папки `[data/](data/)` (global.db, admin.db, chats/*.db).
- Отправка в ЛС всем `config.bot_admin_ids`.
- Имя файла: `backup_YYYY-MM-DD_HH-MM.zip`.
- Первый бэкап через 24ч после старта; хранить marker `last_backup_ts` в global.db.

---

## Архитектура потока улучшений «Р»

```mermaid
flowchart TD
    cmd["р улучшения"] --> menu[InlineMenu]
    menu --> biz[Бизнес слоты]
    menu --> job[Работа +5% / -30мин]
    menu --> cas[Казино лимит]
    menu --> ill[Нелегал stealth / -1ч]
    biz --> db[(work_players.upgrades_json)]
    job --> db
    cas --> db
    ill --> db
    work["р / к"] --> tax[10% or 15% tax]
    tax --> treasury[(work_chat_meta.treasury)]
```



---

## Зависимости

Добавить в `[requirements.txt](requirements.txt)`:

- `aiohttp` (уже используется в business.py)
- `openai` или прямой HTTP к OpenAI API (опционально)

Env (`.env.example`):

```
OPENAI_API_KEY=
AI_MODERATION_ENABLED=0
GRAM_RATE_API=coingecko
```

---

## Порядок реализации (рекомендуемый)

1. Критические баги: Business autoreply UI, night freq, `-смс` middleware, найм UX
2. Экономика «Р»: upgrades JSON + UI + налоги + казна + КД по уровню
3. Автоудаление «Р» + бэкап БД
4. Business: antispam rework, mute commands, stats, inline buttons
5. NFT/gifts + GRAM exchange
6. AI automod + premium emoji audit + channel comments polish
7. `р майнинг` stub

---

## Риски и ограничения

- **NFT/Stars:** требует актуальных Business-прав бота; часть API может быть недоступна без Premium.
- **ИИ-модерация:** без `OPENAI_API_KEY` работает только улучшенный regex-fallback.
- **Premium emoji:** нужны валидные custom_emoji_id; иначе Telegram вернёт `DOCUMENT_INVALID`.
- **GRAM API:** CoinGecko rate-limits; нужен кеш и fallback на последний известный курс.

