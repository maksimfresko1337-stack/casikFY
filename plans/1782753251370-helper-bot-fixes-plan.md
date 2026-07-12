# Bot Overhaul Implementation Plan

Date: 2026-07-01
Target repo: `C:\Users\maksi\Downloads\archive-2026-06-29T195409Z\helper`

---

## Overview

Massive multi-area refactor covering admin UI, economy, games, moderation, database, and UX.

---

## 1a. PvP Robbery Callback Signature Bug

**Files:** `bot/handlers/work_game.py`, `bot/services/confirm_service.py`

### 1a.1 Error
```
TypeError: _execute_pvp_robbery() takes 2 positional arguments but 3 were given
```

### 1a.2 Root cause
- `confirm_service.py` calls registered handlers as `await handler(c, payload, state)`.
- `_execute_pvp_robbery` is registered with `register_confirm("pvp_robbery", _execute_pvp_robbery)`.
- Its signature does not accept `(c, payload, state)` → mismatch.

### 1a.3 Fix
- Update `_execute_pvp_robbery` signature to accept `(c: CallbackQuery, payload: dict, state: FSMContext)` and adjust internals to use `payload["chat_id"]` / `payload["user_id"]` instead of state lookup, or read them from state inside the handler.
- Alternatively, change `confirm_service.py` to call `await handler(c, state)` and pass payload via state, but that breaks other confirm handlers. Keep confirm_service uniform and fix the target function signature.

---

## 1. `/admin` Panel Redesign & Text Formatting

**Files:** `bot/handlers/bot_admin.py`, `bot/texts.py`, `bot/cms_keyboards.py`

### 1.1 Monitoring screen update
- Replace old `✨ Админ-панель / 🔷 Сводка` text with new concise stats block using `<b>`, `<i>`, `<blockquote>`.
- Show ONLY:
  - `<b>Пользователей в боте:</b>` total count of users who ever interacted with the bot.
  - `<b>Чатов где бот админ:</b>` count from `all_approved()` or `business_cache` active chats.
  - `<b>Пользователей не удаливших бота:</b>` count of users who haven't blocked/removed the bot (check via `get_chat_member` status or absence of `blocked` flag in DB).
  - `<b>Подписано на канал -1002631923148:</b>` percentage of total users who are subscribed to the channel (use `get_chat_member` on the channel or a cached subscription table).
- Use premium emojis via `e()`.

### 1.2 Monthly activity broadcast
- New background scheduler job every 30 days.
- Broadcast message to all known users: "Привет! Нажми на кнопку ниже, чтобы подтвердить активность."
- Inline button: "✅ Я активен" → increments `activity_counter` for that user and shows confirmation.
- Track `last_broadcast_ts` and `last_activity_confirm_ts` per user in `bot_runtime` or `user_profiles`.
- Track `broadcast_sent_count` and `broadcast_replied_count` globally for admin stats.
- Purpose: measure reachability and clean inactive users over time.
- Do NOT remove users automatically; this is only for metrics unless user adds a later cleanup rule.

### 1.3 Periodic "Learn about bot functions" broadcast
- Every 3 days, send a broadcast to ALL chats where bot is admin (not just pinned chats).
- Message text includes: original "войти в бота" prompt + new line "Узнать функции бота по кнопке ниже!"
- Inline button: "📖 Функции бота" → opens URL with bot functions description (owner provides URL).
- Track `last_functions_broadcast_ts` globally.
- Track `functions_broadcast_sent_count` and `functions_broadcast_click_count` for analytics.
- Button URL can be: owner's website, Telegram post, or a dedicated bot commands page.
- Send as bot message in each chat (respect chat type, don't send to users directly).

---

## 2. Channel Comments → `/amoder` Only

**Files:** `bot/handlers/amoder.py`, `bot/config.py`, `bot/services/...` (comments handlers)

### 2.1 Remove from `/admin`
- Delete any "Комментарии канала" category/buttons from `/admin` panel keyboards and handlers.
- Keep channel comments functionality only in `/amoder`.

### 2.2 Configurable channel ID
- Use `COMMENTS_CHANNEL_ID` env var from `config.py`.
- Admin specifies channel ID in `/amoder` settings.

### 2.3 Settings location
- In `/amoder` → category "Комментарии канала".
- Buttons: "Включить ответы", "Выключить", "Установить канал".
- If multiple channels are needed, add a dropdown.

### 2.4 Remove hardcoded pin logic
- Search `pinned` or `comments` references in handlers and services.
- Replace with channel ID lookup from chat settings / global config.

---

## 3. `/admin` User Chats — "All Chats" Search

**Files:** `bot/handlers/admin_users.py`, `bot/keyboards.py`

### 3.1 "Все чаты" button
- Already partially implemented (`badm:usr_all_chats` exists).
- Make it a prominent button in the chats selection keyboard.
- When pressed: ask for tag or user ID.

### 3.2 Search handler
- Resolve `@username` / tag via `db.find_user_by_username`.
- Resolve user_id via `db.get_member` across all approved chats.
- Show list of chats where user is found, with chat names.
- Clicking chat opens user detail in that chat.

---

## 3.5 Promo Code Creation — Activation Count

**Files:** `bot/handlers/game_admin.py`, `bot/handlers/work_game.py`, `bot/services/games_settings.py`

### 3.5.1 Activation count input
- During promo code creation, allow admin to specify number of activations.
- Store `max_activations` in promo table.
- Track `used_count` per promo.
- When `used_count >= max_activations`, promo becomes inactive.
- Display remaining activations in promo list.

---

## 4. Username/Tag Resolution Everywhere

**Files:** all handlers with `update_user`, `find_user`, admin commands

### 4.1 Central resolver
- Create/extend `bot.utils.user_resolve` with `resolve_any(text)` → returns user_id.
- Accepts: integer, `@username`, Telegram tag (custom title), display name partial.

### 4.2 Apply resolver
- Replace direct `int(text)` args in:
  - `admin_users.py` user lookup
  - `chat.py` mod commands (`+admin`, `+pref`)
  - `panel.py` tag management
  - `work_game.py` robbery targets
  - `business.py` gift recipients
- Keep backward compatibility for plain integers.

---

## 5. `/admin` Text Updates (Bold, Italic, Quote)

**Files:** `bot/handlers/bot_admin.py`, `bot/cms_keyboards.py`

### 5.1 Consistent formatting
- Scan all `message.edit_text` / `message.reply` in `bot_admin.py`.
- Section headers → `<b>...</b>` + emoji prefix.
- Descriptions → `<i>...</i>`.
- Inline notes → `<blockquote>...</blockquote>`.
- Use `html_ui` helpers (`section`, `quote`, `val`, `ce`) instead of raw HTML where possible.

---

## 6. "Buy Bot / Functions" Page Cleanup

**Files:** `bot/texts.py`

### 6.1 `buy_bot_html()` / `functions_html()`
- Remove "free key", referral, variant blocks from the **buy page** (keep them in `/start` if needed).
- Keep only core systems:
  - Types/Admin panels
  - Ticket system
  - Economy + mini-games
  - Moderation & protection
  - CMS
  - Telegram Business
- Use `<b>`, `<i>`, `<blockquote>` for emphasis.
- Add link to contact owner.

---

## 7. `/amoder` Access Settings Category

**Files:** `bot/handlers/amoder.py`, `bot/keyboards.py`, `bot/services/access_settings.py`, `bot/services/mod_levels.py`

### 7.1 New "Настройки доступа" category
- Add top-level button in `amoder_main_kb`.
- Sub-items (with toggles/levels):
  - Кто админ (who is admin) — display list, ability to set mod level
  - Антирейд — disable / move to `/moder` / keep in `/amoder`
  - Антиспам — same
  - Автомодерация — same
  - Ночной режим — same
  - Правила — same
  - and other existing `/amoder` features
- Use "next" pagination (`Далее` button) if > 8 items.

### 7.2 Per-command min level
- Add DB table or extend chat settings: `access_rules` JSON with `{callback_prefix: min_level}`.
- Default `/amoder` commands require level 6.
- Allow creator to lower/raise per feature.

### 7.3 Move/disable targets
- For each feature, show options:
  - 🔒 Выключить
  - 📋 В /moder
  - 🛠 В /amoder
- Persist choice in chat settings.

---

## 7.6 Chat Autoreply in `/amoder`

**Files:** `bot/handlers/settings_admin.py`, `bot/keyboards.py`, `bot/database.py`

### 7.6.1 New settings section
- Add "Автоответ" button to `settings_kb` in `/amoder`.
- Opens `adm:autoreply` panel.

### 7.6.2 Trigger/response management
- Admin inputs trigger word (keyword to match in chat messages).
- Admin inputs response text (bot replies when trigger is detected).
- List existing triggers with edit/delete buttons.
- Max triggers per chat: configurable (default 50).

### 7.6.3 Frequency/cooldown
- Per-trigger cooldown: admin sets seconds between replies (e.g., every 30s, 1min).
- Global cooldown: bot won't reply more than N times per minute per chat.

### 7.6.4 Matching behavior
- Exact word match or contains match (configurable per trigger).
- Case-insensitive.
- Optional: ignore if message is from bot itself or admins.

### 7.6.5 Storage
- Extend chat `settings` JSON with `autoreply` block:
  ```json
  {
    "enabled": true,
    "triggers": [
      {"word": "привет", "response": "И тебе привет!", "cooldown": 30, "mode": "contains"}
    ],
    "global_cooldown": 10
  }
  ```

---

## 8. Premium Emojis Everywhere

**Files:** `bot/emoji_registry.py`, `bot/utils/inline_btn.py`, `bot/cms_keyboards.py`, `bot/keyboards.py`, `bot/texts.py`, all `bot/handlers/*.py`

### 8.1 Audit `EMOJI_IDS`
- Iterate all `ibtn()` calls in the codebase.
- Ensure every `emoji_key` used in `ibtn(text, data, key)` exists in `EMOJI_IDS`.
- Replace placeholder ID `5253752975997803460` with real custom-emoji IDs or mark them as `TODO` (admin should add real IDs from @stickers).

### 8.2 Add missing emoji keys
- Missing from current `EMOJI_IDS` but used in code: scan all handlers for emoji characters not in the dict.
- Add entries with real IDs: `📎`, `➡️`, `🔽`, `🔄`, `🔙`, `🔚`, `🔝`, `🔜`, `🏅`, `🏷`, `🎟`, `💎`, `🎁`, `📄`, `🔑`, `🔗`, `🔔`, `🌍`, `🕒`, `⏱`, `⏰`, `🐌`, `🚨`, `📁`, `📈`, `🎪`, `🗑`, `🟢`, `⚪`, `🚪`, `💰`, `⛔`, `🚫`, `🔇`, `🔊`, `💱`, `💼`, `🏢`, `🏛`, `⏳`, `👔`, `⬆️`, `🎮`, `⛏`, `🕶`, `🛒`, `💸`, `🏃`, `🚔`, `🤝`, `🏪`, `🔓`, `✉️`, `🔁`, `🔴`, `📤`, `🔘`, `◀️`, `▶️`, `🔼`, `🔽`, `➡️`, `⬅️`.

### 8.3 Convert direct `InlineKeyboardButton` to `ibtn()`
- Grep `InlineKeyboardButton(` across all files.
- Replace with `ibtn(text, data, emoji_key)` where applicable.
- Keep URL buttons as `ibtn_url()`.

### 8.4 Text messages premium wrap
- All user-facing messages that contain emoji characters should wrap them with `e("emoji_char")` so Telegram sends `<tg-emoji>` tags in HTML parse mode.
- Focus on `texts.py`, `bot_admin.py`, `amoder.py`, `moder.py`, `work_game.py`, `business.py`, `chat.py`.

### 8.5 Emoji registry naming convention
- Keep `EMOJI_IDS` keys as the actual character (e.g., `"⭐": "id"`) for direct mapping.
- Maintain `e()` function as the wrapper for message text.

---

## 9. Mini-game R & Lin Text Redesign

**Files:** `bot/texts.py`, `bot/services/user_stats.py`, `bot/handlers/work_game.py`

### 9.1 R game texts
- Work result, robbery, casino, profile: compact layout.
- Use `<b>...</b>`, `<i>...</i>`, `<blockquote>...</blockquote>`.
- Group related info visually.

### 9.2 Lin game texts
- Same formatting pass.
- Reduce line count by ~30-40% without losing info.

---

## 10. Welcome Text + Add Bot Button

**Files:** `bot/texts.py`, `bot/handlers/start.py`, `bot/handlers/chat.py`

### 10.1 Update `welcome_html()`
- New design with formatted blocks.
- Added "Добавить бота в чат" button → links to `config.add_bot_url` or `https://t.me/{bot_username}?startgroup=invite`.

### 10.2 Start handler
- Ensure button callback `/start inline` works.
- If `add_bot_url` not set, use `https://t.me/{bot_username}?startgroup=add`.

---

## 11. GUKVIKS Toggle Command (Chat `-1002459850215`)

**Files:** `bot/handlers/chat.py`

### 11.1 Implementation exists
- Already reviewed: `_handle_gukviks` handles `-гуkviks` / `+гуkviks` in the specific chat.
- Verify it works correctly; fix any bugs.

### 11.2 Robustness
- Use exact comparison (case-insensitive already).
- Add logging for mute/unmute actions.

---

## 12. Auto-moderation: Links & Mats → Admin-Only

**Files:** `bot/services/auto_moderation.py`, `bot/middlewares/chat_filter.py`, `bot/handlers/amoder.py`

### 12.1 Remove from auto-mod
- Remove `_detect_links` and `_detect_mats` from auto-moderation pipeline.
- They currently auto-delete + warn/mute.

### 12.2 Move to admin commands
- Add `/mats` or `/links` command for moderators.
- Or `/amoder` → "Слова и ссылки" manual review panel.
- Admins see reports, apply warns/mutes manually.
- Admins always have immunity (remove immunity check or add it explicitly if missing).

---

## 13. `+admin` / `+pref` Commands

**Files:** `bot/handlers/chat.py`, `bot/services/mod_levels.py`

### 13.1 Reply or tag input
- Accept command in reply to a user message OR with an argument (`@username` / tag / ID).
- `+admin` → set mod level 6.
- `+pref` → set mod level 1 (no permissions, just title).
- `-admin` / `-pref` → remove level.

### 13.2 Validation
- Require caller to be level 6+ or creator.
- Apply only if target is in chat.
- Use Telegram `promote_chat_member` for actual admin rights when needed.

---

## 14. `/panel` & `/moder` Links to Commands Website

**Files:** `bot/handlers/panel.py`, `bot/handlers/moder.py`, `bot/services/panel_links.py`, `bot/texts.py`

### 14.1 Commands link
- Add top/bottom button in both panels: "📖 Все команды" → `config.commands_url`.
- Replace old text with brief intro + link.

### 14.2 Panel text cleanup
- Trim verbose descriptions.
- Use `html_ui` formatting.

---

## 15. R Robbery System Fix

**Files:** `bot/handlers/work_game.py`, `bot/services/work_economy.py`

### 15.1 `-відмова` / `+згода` buttons not working
- Review callback handler registration and state clearing.
- Ensure callbacks check `ensure_callback_owner`.
- Fix state transition so "Да" starts robbery and "Нет" cancels cleanly.

### 15.2 Percentage & cooldowns
- Change stolen amount to 25% of victim balance (from current 50%).
- Global robbery cooldown: 7 days.
- Per-user cooldown (if someone was robbed, they cannot be robbed again for 3 days).
- Store `last_robbed_at` per `(chat_id, victim_id)`.

---

## 16. Auto-Delete ALL Mini-game R Messages

**Files:** `bot/services/work_autodelete.py`, `bot/handlers/work_game.py`, `bot/handlers/amoder.py`, `bot/services/scheduler.py`, `bot/database.py`

### 16.1 Expand tracking to ALL R-game messages
- Currently `track_work_messages` tracks only some command outputs.
- Ensure ALL messages sent by bot for mini-game "R" are tracked:
  - Work results
  - Casino results
  - Robbery status
  - Profile views
  - Exchange confirmations
  - Mining updates
  - Business notifications
  - Robbery PvP messages
- Wrap ALL `message.reply`, `message.answer`, `callback_query.answer` with `edit_text` in `work_game.py` through `work_reply` / `work_edit` helpers.
- For callback queries that send new messages (not edits), also track the new message.
- Add a helper `track_game_message(chat_id, message_id)` that can be called from any handler.

### 16.2 Hourly cleanup
- Scheduler runs every 60 minutes.
- Deletes all tracked game messages older than 1 hour.
- Works in all bound chats where bot is admin.

### 16.3 Toggle in `/amoder`
- Add button "Удаление игровых сообщений" → on/off per chat.
- Persist state in chat settings (`auto_delete_games` bool).
- If disabled, skip delete loop for that chat.

---

## 17. Dynamic Dollar Rate

**Files:** `bot/services/work_economy.py`, `bot/services/gram_rate.py`

### 17.1 Fix exchange rate
- `get_rate(chat_id)` returns cached `meta.exchange_rate`.
- Implement background fetch from `https://api.coingecko.com/api/v3/simple/price?ids=usd&vs_currencies=rub` (or similar stable API).
- Cache per 10 minutes, fallback to `BASE_RATE`.
- Add `tick_exchange_rate` scheduler job.
- Show last update timestamp in `/panel` economy section.

---

## 18. `Р профиль` Reply Command

**Files:** `bot/handlers/chat.py`

### 18.1 Implementation
- If message is reply to another user AND text contains `р профиль` (or `р проф`).
- Delegate to `user_stats` / `work_economy` to build economy profile HTML.
- Show: job, business, balance, treasury, USD, BTC, mining stats.

---

## 19. Tax System Overhaul — No Real Deductions

**Files:** `bot/services/economy_taxes.py`, `bot/services/work_economy.py`, `bot/texts.py`

### 19.1 Remove all real taxes
- `CASINO_WIN_TAX_PCT` stays as *displayed* tax to treasury, BUT player balance is NOT debited.
- `WORK_TAX_PCT` → 0, remove texts mentioning taxes.
- `PURCHASE_TAX_PCT` → 0.

### 19.2 Treasury gets everything
- Work earnings: already paid from treasury to player, keep that or reverse (player earns, treasury gains tax). Since player earns from treasury, this is already "all to treasury" indirectly. Keep internal mechanic simple: player salary is printed from treasury.
- Casino losses: 100% to treasury.
- Casino wins: 100% of bet goes to treasury, player receives (payout - display_tax_amount), but internal account should reflect no deduction. To simplify: player receives payout, treasury receives payout + (display tax amount). This creates a slight inflation. Alternative: player receives payout minus displayed tax, treasury gets full payout, and we label it as "15% to treasury". User wants: "с человека снимали всего 15% от выигрыша... А в казну шло 100% всего выигрыша (указывай что 15% в казну)". This means:
  - Player wins 1000.
  - Player receives 850.
  - Treasury receives 1000.
  - Text says: "Вы выиграли 1000, 15% (150) ушло в казну".
- Purchases: 50% of purchase price goes to treasury silently (no notification to user).

### 19.3 Remove tax texts
- Grep `налог`, `tax` in `texts.py`, `work_game.py`.
- Remove or replace with treasury references.

---

## 20. Casino x5 + x30 Jackpot & Stats

**Files:** `bot/services/work_economy.py`, `bot/texts.py`, `bot/handlers/work_game.py`

### 20.1 Multipliers
- Add `5.0x` with small chance (e.g., weight 2).
- Add `30.0x` jackpot with very small chance (weight 0.5 or 0.1).
- Adjust `WIN_MULTIPLIERS` and `LOSS_MULTIPLIERS` to make losses frequent (~65-70%).

### 20.2 Stats tracking
- Per-chat table `casino_stats`: `chat_id`, `user_id`, `total_won`, `total_lost`, `biggest_win`, `biggest_loss`, `games_played` (or store global per-chat aggregate).

### 20.3 Command `К старта` (reply)
- Build formatted stats block:
  - Всего выиграно / проиграно / доведено (not sure what доведено means, assuming "deposited" or "bet")
  - Самая большая ставка / выигрыш / проигрыш
  - Шанс победы в следующей игре (based on RTP / personal luck?)
- Shown in reply to user.

---

## 20.5 Casino Ownership & Shareholder System

**Files:** `bot/services/work_economy.py`, `bot/database.py`, `bot/handlers/work_game.py`, `bot/services/work_game.py`

### 20.5.1 Casino balance mechanics
- 100% of all casino winnings go to casino balance (not to player directly).
- Player receives payout from casino balance.
- Track `casino_balance` per chat.

### 20.5.2 Owner-only menu
- Only the purchaser (owner) can open casino management menu via "К профиль" after purchase.
- Menu shows:
  - Баланс казино
  - Сумма выигрышей (total won)
  - Сумма проигрышей (total lost)
  - Кнопка "Вывести баланс" (input amount)
  - Кнопка "Пополнить баланс" (input amount)

### 20.5.3 Withdrawal pending timeout
- Track `withdrawal_pending_balance` and `withdrawal_pending_since` per casino.
- If `withdrawal_pending_balance > 0` and `now - withdrawal_pending_since > 1 day`:
  - Auto-deduct 1,000,000 from treasury to casino balance.
  - If owner still doesn't replenish after this, casino transfers to government.
  - Government auto-replenishes casino with 50,000,000.
  - If treasury > 300,000,000, replenishment comes from treasury instead of system.

### 20.5.4 Shareholder system
- Owner can sell shares (30% of winnings per share).
- Track `casino_shares` table: `chat_id`, `user_id`, `share_pct`.
- Each share = 30% of winnings distributed to shareholder's "К профиль" balance.
- If owner is removed/sanctioned, shares remain with shareholders.
- Shareholders see their earnings in their K profile.
- Shareholders can only withdraw their own earnings (not the whole casino balance).

### 20.5.5 K profile for casino
- Add casino stats to user profile:
  - Your casino balance (if owner)
  - Your share earnings (if shareholder)
  - Withdraw button for available amount

---

## 21. Treasury Rich Tax

**Files:** `bot/services/economy_taxes.py`, `bot/services/scheduler.py`, `bot/services/work_economy.py`

### 21.1 Conditions
- If treasury < 500,000.
- Target: users with balance > 1,000,000.
- Every 14 days, one-time deduction of 250,000 per rich user.
- Track `last_wealth_tax_ts` per user in `bot_runtime` or user table.

---

## 22. Casino Cooldown

**Files:** `bot/services/economy_taxes.py`, `bot/handlers/work_game.py`

### 22.1 Set cooldown
- `CASINO_GAME_COOLDOWN_SEC = 3`.
- Enforce in `play_casino`: reject if last play < 3s ago.
- Reply with remaining seconds.

---

## 23. Poor Bonus

**Files:** `bot/services/economy_taxes.py`, `bot/services/scheduler.py`, `bot/database.py`

### 23.1 Conditions
- Balance < 50,000.
- Has worked at least once (`work_last_ts` or `exp_level > 0`).
- Once every 2 days: 45,000 bonus from treasury.
- Track `last_poor_bonus_ts` per user.
- Deduct from treasury when paid.

---

## 24. Exp System

**Files:** `bot/services/work_exp.py`, `bot/handlers/work_game.py`, `bot/services/work_economy.py`

### 24.1 Triggers
- +1 exp per work completion.
- +1 exp per robbery (any).
- +1 exp per 3 casino wins (store `casino_wins_since_last_exp`).
- +1 exp per 5 casino losses.

### 24.2 Storage
- Add `exp` and `level` columns to `work_profiles` table (if not present).
- Display in profile commands.

---

## 25. Work Prices & Earnings Overhaul

**Files:** `bot/services/work_game.py`, `bot/services/work_economy.py`, `bot/texts.py`, `bot/database.py`

### 25.1 New job config
```python
JOBS = [
    (1, "Уборщик", 0, 15_000, 30_000),
    (2, "Шлюха", 80_000, 45_000, 80_000),
    (3, "Программист", 405_000, 125_000, 245_555),
    (4, "Геодезист", 1_900_000, 300_000, 530_500),
    (5, "Стример", 8_000_000, 750_000, 1_000_000),
    (6, "веб камщица(гуквикс)", 20_000_000, 2_000_000, 8_000_000),
    (7, ".", 100_000_000, 20_000_000, 35_000_000),
    (8, "Основатель чата", 500_000_000, 75_000_000, 100_000_000),
]
```
- Level 1 is government job (paid from treasury).
- Update `hire_cost` for each level.

### 25.2 Apply to DB
- Run migration to update existing users if needed (or leave old job data intact, new purchases use new prices).

---

## 26. Channel Connection Statistics

**Files:** `bot/handlers/channels_cms.py`, `bot/database.py`

### 26.1 Referral tracking
- When a user joins via channel link, store `channel_id`, `referral_link`, `join_ts`.
- Table `channel_joins`: `chat_id`, `channel_id`, `link_id`, `user_id`, `join_ts`.

### 26.2 Stats
- `/admin` → channel stats:
  - Today: joins from each link.
  - 7 days: total per link.
  - Chart image if possible.

---

## 27. Database Fix & Expansion

**Files:** `bot/database.py`, `bot/db_admin.py`

### 27.1 Investigate shrinkage
- Check `VACUUM` or `DELETE` statements that might be cleaning data unintentionally.
- Review `db_connect.py` for connection reset logic.
- Ensure `aiosqlite` connections are not shared across threads improperly.

### 27.2 Schema expansion
- Add `user_profiles` table (global): `user_id`, `first_name`, `username`, `first_seen`, `last_seen`, `banned` bool.
- Add per-chat `chat_players` JSON/extended columns for economy data (already exists but verify).
- Add `casino_stats` table.
- Add `channel_joins` table.
- Add `mod_actions` audit table.

---

## 28. Code Optimization

**Files:** all services and handlers

### 28.1 Button press optimization
- Reduce `await` chains where possible (parallelize independent DB calls with `asyncio.gather`).
- Ensure callback handlers are `async` and non-blocking.
- Avoid repeated `bot.get_chat` calls in loops; cache titles.

### 28.2 Database optimizations
- Use WAL mode: `PRAGMA journal_mode=WAL`.
- Add indexes on frequently queried columns (`user_id`, `chat_id`, `ts`).
- Batch inserts in bulk operations.

### 28.3 Misc
- Remove `sleep` calls from handlers.
- Use `send_message` with `disable_web_page_preview` explicitly where needed.
- Lint/format pass (`ruff`, `black`).

---

## 29. Gift Notifications with Links & Prices

**Files:** `bot/services/business_gifts.py`, `bot/handlers/business.py`, `bot/handlers/chat.py`

### 29.1 Notification text
- When a gift is received, include:
  - Link to giver: `tg://user?id={from_user_id}` or `https://t.me/{username}`.
  - NFT/gift link (from `gift.link` or API).
  - Price in USD (`${price_usd}`) and TON (`{price_ton:.2f} GRAM`).

---

## 30. Games Management Table in `/admin`

**Files:** `bot/handlers/bot_admin.py`, `bot/texts.py`, `bot/cms_keyboards.py`

### 30.1 Current issue
- `ibtn(ch[:30], ...)` crashes because `ch` is `int`.
- Replace with a table-style text:
  ```
  Чаты:
  • [name] (id: -100...)
  • ...
  ```
- Show chat name instead of ID in buttons.

### 30.2 Input flow
- Buttons for each chat + "Другой" for manual input.
- Show selected chat prominently.

---

## 31. Fix Business Slot Purchase

**Files:** `bot/services/work_upgrades.py`, `bot/handlers/work_game.py`

### 31.1 Bug
- "максимум" error when buying business slot.
- Likely slot count check uses wrong bound.

### 31.2 Fix
- Verify `BIZ_SLOT_PRICES` logic.
- Ensure `owned_business_slots` does not exceed max slots for tier.
- Fix the cap check.

---

## 32. Separate Tax Config File

**Files:** new `bot/services/economy_taxes.py` (already exists), `bot/services/__init__.py`

### 32.1 Structure
- All percentages in one place.
- Named constants:
  - `PURCHASE_TO_TREASURY_PCT = 50` (50% of any purchase goes to treasury silently, no user notification)
  - `CASINO_WIN_TAX_DISPLAY_PCT = 15` (shown as tax to treasury, deducted from player payout)
  - `CASINO_LOSS_TO_TREASURY_PCT = 100`
  - `ROBBERY_PCT = 25`
  - `WEALTH_TAX_*`
  - `POOR_BONUS_*`

---

## 33. `+admin` / `+pref` Commands in Chat

**Files:** `bot/handlers/chat.py`, `bot/services/mod_levels.py`

### 33.1 Commands
- `+admin <user>` → set level 6 (full mod rights).
- `+pref <user>` → set level 1 (title only, no permissions).
- `-admin` / `-pref` → remove level.
- Work with reply or argument.

### 33.2 Telegram promotion
- Use `bot.promote_chat_member` with appropriate flags for level 6.
- Level 1: custom title only.

---

## 34. Validation & Testing Strategy

### 34.1 Manual test matrix
| Feature | Test |
|---|---|
| `/admin` formatting | Bold/italic/quote rendered correctly |
| `все чаты` search | Finds user across chats by tag/ID |
| Username resolution | `@user`, tag, ID all work for `+admin`, robbery, etc. |
| Casino x5/x30 | Hit rarely, stats update |
| Casino cooldown | Second press within 3s rejected |
| Poor bonus | Balance <50k, worked once, gets 45k every 2 days |
| Rich tax | Treasury <500k, rich user -250k once/14d |
| Robbery 25% | Stolen amount = 25% of victim balance |
| Work prices | New prices apply correctly |
| DB schema | All tables present after init |
| Auto-delete toggle | On/off in `/amoder` respected |
| Casino ownership | Only owner can open menu, balance/withdraw/deposit works |
| Casino shareholders | 30% share payout to K profile, withdrawal of own earnings |
| Promo activations | Max activations enforced, list shows remaining count |
| Purchase treasury | 50% of purchase silently credited to treasury |

### 34.2 Static checks
- `grep -n "message\\.bot" bot/handlers/*.py` → none in callbacks.
- `ruff check bot/` → no errors.
- `python -c "import bot; print('OK')"` → imports clean.

---

## 35. Rollout Order

**Session priority:**
1. **Database fix & expansion** — foundation, prevents data loss.
2. **Tax system overhaul + separate config** — economy core.
3. **Work prices + exp system** — visible value.
4. **Casino rewrite (stats, x5/x30, cooldown, chances)** — high visibility.
5. **Casino ownership & shareholder system** — new ownership model, withdrawals, K profile.
6. **Robbery fixes (buttons, %, cooldowns)** — bugs in active feature.
7. **Auto-moderation link/mat removal → admin-only** — moderation.
8. **Admin panel redesign + button emojis** — UX polish.
9. **Username resolver everywhere** — cross-cutting tool.
10. **`+admin` / `+pref` commands** — chat moderation.
11. **Promo activation count** — small UX improvement.
12. **Gukviks, profile reply, poor/rich tax, gifts, channel stats, games table, button optimization** — remaining items.

---

## 35. Global Text & UI Design Pass

**Files:** `bot/texts.py`, `bot/handlers/*.py`, `bot/cms_keyboards.py`, `bot/keyboards.py`, `bot/utils/html_ui.py`, `bot/emoji_registry.py`

### 35.1 Formatting rules for ALL user-facing text
- **Bold** (`<b>...</b>`): section headers, important labels, buttons text in messages.
- **Italic** (`<i>...</i>`): descriptions, hints, secondary info.
- **Blockquote** (`<blockquote>...</blockquote>`): notes, warnings, helpful tips.
- **Monospace** (`<code>...</code>`): IDs, amounts, usernames, technical values.
- **Premium emojis**: wrap every emoji character in user text with `e("emoji")` so Telegram sends `<tg-emoji>` tags.
- **Don't overformat**: keep messages readable, don't bold entire paragraphs.

### 35.2 Audit all messages
- Grep all `message.reply(`, `message.answer(`, `message.edit_text(`, `callback_query.answer(` for plain text without HTML formatting.
- Apply formatting consistently:
  - `/start` welcome → sections with `<b>Меню</b>`, `<i>выберите действие</i>`.
  - `/panel` → compact sections, use `html_ui` helpers.
  - `/moder`, `/amoder` → structured panels with quotes for notes.
  - `/admin` monitoring → bold headers, italic descriptions, quote warnings.
  - Mini-games R & Lin → compact, formatted results.
  - Casino messages → clear win/loss formatting with emojis.
  - Work results → structured earning reports.
  - Robbery messages → dramatic formatting with quotes.

### 35.3 Standardize panel language
- Replace verbose sentences with short formatted blocks.
- Use lists (`• item`) instead of long paragraphs.
- Add visual separators (`<hr>` or spacing) between sections.
- Button labels: concise (≤20 chars), capitalized first letter, emoji prefix.

### 35.4 Emoji registry expansion
- Ensure every emoji used in `ibtn()` exists in `EMOJI_IDS` with real custom-emoji ID.
- Replace placeholder IDs (`5253752975997803460`) with real IDs from admin's @stickers.
- Add missing emoji keys for all new UI elements.

### 35.5 html_ui helpers audit
- Use existing helpers: `h.section()`, `h.quote()`, `h.val()`, `h.ce()`, `h.compact()`, `h.truncate_caption()`.
- Add missing helpers if needed: `h.mono()` for code values, `h.bold()` for headers.
- Import `h` everywhere text formatting is used, don't create inline HTML strings.

---

## 36. Validation & Testing Strategy

### 36.1 Manual test matrix
| Feature | Test |
|---|---|
| `/admin` formatting | All messages use bold/italic/quote/premium emoji |
| All panels | Consistent formatting in `/panel`, `/moder`, `/amoder`, `/admin` |
| Mini-games results | R & Lin texts compact and formatted |
| Casino messages | Win/loss/profit formatted clearly |
| Emoji rendering | Premium emojis display correctly, fallback works |
| Text length | No message exceeds Telegram 4096 limit after formatting |

### 36.2 Static checks
- `grep -rn "message\.reply(" bot/handlers/ | grep -v "parse_mode"` → all should have `parse_mode="HTML"` or use `html_ui` which sets it.
- `ruff check bot/` → no errors.
- `python -c "import bot; print('OK')"` → imports clean.

---

## 37. Rollout Order

**Session priority:**
1. **Database fix & expansion** — foundation, prevents data loss.
2. **Tax system overhaul + separate config** — economy core.
3. **Work prices + exp system** — visible value.
4. **Casino rewrite (stats, x5/x30, cooldown, chances)** — high visibility.
5. **Casino ownership & shareholder system** — new ownership model, withdrawals, K profile.
6. **Robbery fixes (buttons, %, cooldowns)** — bugs in active feature.
7. **Auto-moderation link/mat removal → admin-only** — moderation.
8. **Admin panel redesign + button emojis** — UX polish.
9. **Username resolver everywhere** — cross-cutting tool.
10. **`+admin` / `+pref` commands** — chat moderation.
11. **Promo activation count** — small UX improvement.
12. **Global text & UI design pass** — polish all messages, formatting, emojis.
13. **Gukviks, profile reply, poor/rich tax, gifts, channel stats, games table, button optimization** — remaining items.

---

## 38. `/amoder` and `/moder` Message Edit Behavior

**Files:** `bot/handlers/amoder.py`, `bot/handlers/moder.py`, `bot/keyboards.py`, `bot/handlers/*callback*.py`

### 38.1 Replace instead of sending new
- When user presses any inline button in `/amoder` or `/moder` panels, the bot MUST edit the existing panel message (`callback_query.edit_message_text`) instead of sending a new message.
- This includes:
  - Navigation between sub-panels (`Далее`, `Назад`, category buttons).
  - Toggle actions (on/off switches).
  - Settings confirmations.
  - All menu depth levels.

### 38.2 Exception: chat-bound outcomes
- If a handler must produce a new message (e.g., sending rules, sending a log, posting a broadcast test), do it explicitly via `message.reply` or targeted `bot.send_message`.
- Panel navigation always edits the calling message.

### 38.3 Implementation
- Ensure every callback handler calls `callback_query.edit_message_text(...)` for UI updates.
- Use a helper `edit_or_answer(callback, text, **kwargs)` that tries `edit_message_text`, falls back to `answer` + new message only when edit is impossible.

---

## 39. Lin Mini-game Name Customization

**Files:** `bot/handlers/amoder.py`, `bot/texts.py`, `bot/services/work_economy.py`, `bot/database.py`

### 39.1 Custom game name per chat
- In `/amoder` → category "Управление играми", add button "Название игры Лин".
- Admin inputs a custom display name to replace "Лин" in that chat.
- Store custom name in chat `settings` JSON under `lin_game_name`.

### 39.2 Fallback
- If `lin_game_name` is not set, default to "Лин".
- Show current name in settings menu with ability to reset.

### 39.3 Usage
- All Lin game outputs replace `"Лин"` with the custom name from settings.

---

## 40. `/amoder` Rules — Inline Button with Link

**Files:** `bot/handlers/amoder.py`, `bot/texts.py`, `bot/database.py`, `bot/services/auto_moderation.py`

### 40.1 Remove plain-text rules
- The old flow where admin sends rules as a plain text message and bot saves it is replaced with a link-based approach.

### 40.2 Inline button rules
- In `/amoder` → "Правила", add button "Установить ссылку".
- Admin inputs a URL (Telegram post link, channel post, or external page).
- Bot stores `rules_url` in chat settings.
- When users request rules (e.g., `/rules` or button press), bot sends:
  - A formatted message with an inline button "📖 Правила чата" linking to `rules_url`.
- Admins can update or remove the link from the same panel.

### 40.3 Exact-link mode
- Bot never sends rules inline as text if `rules_url` is set.
- If `rules_url` is empty, fall back to a simple text "Правила не установлены" with a setup prompt.

---

## 41. Fix `+admin` / `+pref` Issuing & Access Validation

**Files:** `bot/handlers/chat.py`, `bot/services/mod_levels.py`, `bot/database.py`

### 41.1 Correct admin rights issuance
- `+admin <user>` must call `bot.promote_chat_member(chat_id, user_id, can_manage_chat=True, can_delete_messages=True, can_manage_voice_chats=True, can_restrict_members=True, can_promote_members=True, can_pin_messages=True, can_post_messages=True, can_edit_messages=True, can_invite_users=True)`.
- `+pref <user>` must call `bot.set_chat_administrator_custom_title(chat_id, user_id, custom_title)` without other admin flags.
- `-admin` / `+pref` → demote to `None` or remove custom title.

### 41.2 Access validation
- Before issuing, check caller's mod level in target chat: caller must be `level >= 6` or chat creator.
- Sanity check: if target is already level >= caller, reject (no downgrade from equal/higher).
- If Telegram `promote_chat_member` fails (e.g., bot lacks rights), inform caller clearly.

### 41.3 Reply or tag
- Accept in reply to message OR as argument (`@username`, tag, numeric ID).
- Use the central username resolver (see section 9) to resolve user.

---

## 42. Channel Management Panel (`/channel`)

**Files:** `bot/handlers/channel_admin.py`, `bot/keyboards.py`, `bot/database.py`, `bot/texts.py`, `bot/services/channel_broadcast.py`

### 42.1 New top-level panel
- Add `/channel` command accessible in any chat where bot is linked.
- Mirror `Админ-панель → Каналы` functionality into a dedicated panel for private or chat-based channel management.

### 42.2 Features
- **List channels**: show channels the caller manages, with names, IDs, subscriber counts.
- **Add channel**: admin adds channel by forwarding a message from it or inputting `@username` / `-100...`.
  - Verify bot is admin in channel.
  - Link channel to chat / user account.
- **Remove channel**: unlink channel.
- **Posting**: schedule posts to linked channels (same scheduler backend as `/admin → Каналы`).
- **Giveaways**: create and manage giveaways for linked channels.
- **Statistics**: subscriber growth, post reach, join stats per channel.

### 42.3 Storage
- New table/collection `managed_channels`: `channel_id`, `owner_user_id`, `owner_chat_id`, `linked_at`, `settings JSON`.

---

## 43. CMS Rename + MSK Timezone & Timezone Switching

**Files:** `bot/texts.py`, `bot/keyboards.py`, `bot/handlers/bot_admin.py`, `bot/handlers/amoder.py`, `bot/database.py`, `bot/config.py`

### 43.1 Rename "CMS" everywhere
- Replace "CMS" with "Управление контентом" in all keyboards, messages, and docs.
- Update button labels, headers, and chat settings keys.

### 43.2 System timezone
- Default timezone = `Europe/Moscow` (MSK, UTC+3).
- In `/admin → Настройки`, add "Часовой пояс" selector.
- Admin inputs any valid IANA timezone string (e.g., `Europe/Kiev`, `Asia/Almaty`, `America/New_York`).
- Store `timezone` in global `bot_runtime` settings.

### 43.3 Timezone display
- All scheduled times, timestamps, and reports show converted time.
- Format: `ДД.ММ.ГГГГ ЧЧ:ММ (MSK)` or `(Europe/Kiev)`.
- Scheduler uses `zoneinfo.ZoneInfo(settings.timezone)` for all cron and date calculations.

---

## 44. `/admin` Monitoring Redesign & Chat Stats

**Files:** `bot/handlers/bot_admin.py`, `bot/texts.py`, `bot/cms_keyboards.py`, `bot/database.py`

### 44.1 New monitoring text
Replace monitoring screen text with:
```
<b>📊 Мониторинг бота</b>

<b>👥 Пользователей в боте:</b> {total_users}
<b>🗨 Чатов где бот админ:</b> {admin_chats_count}
<b>✅ Пользователей не удаливших бота:</b> {active_users_count}
<b>⏳ Активных за 7 дней:</b> {weekly_active}
<b>📢 Подписано на основной канал:</b> {subscribed_pct}%
<b>💎 Премиум пользователей:</b> {premium_count}
```

### 44.2 Premium emojis
- Use premium emoji IDs for all monitoring icons (`⭐`, `👥`, `🗨`, etc.).
- Do not show plain Unicode emojis in button labels.

### 44.3 Chat stats
- In `/admin → Чаты`, show chat names with IDs truncated, not raw IDs as button labels.
- Button format: `<b>• {chat_name}</b> <code>({chat_id})</code>`.
- Paginate if > 10 chats.

### 44.4 CMS renamed
- Update any `CMS` references in `/admin` text to new "Управление контентом" name.

---

## 45. Database Expansion & Optimization

**Files:** `bot/database.py`, `bot/db_admin.py`, `bot/services/init_service.py`

### 45.1 Missing tables added
- `user_profiles` (global): `user_id`, `first_name`, `username`, `first_seen`, `last_seen`, `is_blocked`, `last_activity_ts`, `last_broadcast_ts`, `last_functions_broadcast_ts`, `last_activity_confirm_ts`, `last_wealth_tax_ts`, `last_poor_bonus_ts`, `last_robbed_at`, `exp`, `level`.
- `casino_stats`: `id`, `chat_id`, `user_id`, `total_won`, `total_lost`, `biggest_win`, `biggest_loss`, `games_played`, `last_game_ts`.
- `channel_joins`: `id`, `chat_id`, `channel_id`, `link_id`, `user_id`, `join_ts`.
- `mod_actions`: `id`, `chat_id`, `actor_user_id`, `target_user_id`, `action_type`, `details`, `ts`.
- `casino_shares`: `id`, `chat_id`, `owner_user_id`, `shareholder_user_id`, `share_pct`, `created_ts`.
- `promo_codes`: `id`, `chat_id`, `code`, `max_activations`, `used_count`, `created_by`, `created_ts`, `expires_ts`.
- `managed_channels`: `id`, `channel_id`, `channel_username`, `channel_title`, `owner_user_id`, `owner_chat_id`, `linked_at`, `settings JSON`.

### 45.2 Optimization
- Enable WAL mode: `PRAGMA journal_mode=WAL` on every connection.
- Add indexes:
  - `idx_user_profiles_user_id(user_id)`
  - `idx_casino_stats_chat_user(chat_id, user_id)`
  - `idx_channel_joins_channel(channel_id)`
  - `idx_mod_actions_chat_ts(chat_id, ts)`
  - `idx_work_players_chat_id(chat_id)`
- Batch inserts in bulk operations.
- Review all `DELETE` and `VACUUM` usages for accidental data loss.

---

## 46. Username/Tag Resolution Everywhere

**Files:** `bot/utils/user_resolve.py`, `bot/handlers/chat.py`, `bot/handlers/admin_users.py`, `bot/services/mod_levels.py`, `bot/handlers/work_game.py`, `bot/handlers/business.py`, `bot/handlers/panel.py`

### 46.1 Universal resolver
- Create `bot/utils/user_resolve.py` with `async def resolve_user(text: str, chat_id: int, db) -> int | None`.
- Handles:
  - Plain integer user ID.
  - `@username` → `db.find_user_by_username(...)`.
  - Telegram display name / custom tag → `db.search_user_by_tag(chat_id, text)`.
  - First/last name partial match.

### 46.2 Replace all naive parsing
- Replace every `int(text)` or raw user lookup across:
  - `+admin` / `+pref` commands.
  - `admin_users.py` chat user lookup.
  - `work_game.py` robbery targets.
  - `business.py` gift recipients.
  - `panel.py` tag management.
  - Any `/mute`, `/ban`, `/warn` command.

---

## 47. Free AI Integration

**Files:** `bot/services/ai_service.py`, `bot/handlers/amoder.py`, `bot/handlers/bot_admin.py`, `bot/config.py`

### 47.1 AI provider selection (free)
- Integrate a free LLM API. Recommended options:
  - **Groq** (free tier, fast inference) — `https://api.groq.com/openai/v1/chat/completions`.
  - **Hugging Face Inference API** (free rate-limited) — `https://api-inference.huggingface.co/models`.
  - **OpenRouter** (free models like `mistralai/mistral-7b-instruct`).
- Provider URL and API key stored in `config.py` / environment variables.

### 47.2 Auto-moderation AI helper
- Auto-moderation module (`auto_moderation.py`) can call AI to:
  - Classify message intent (spam, scam, toxic, normal) when confidence < threshold.
  - Suggest warn/mute/ignore.
  - Generate human-readable violation descriptions for logs.
- `/admin → Автомодерация` toggle enables AI-assisted mode (not "AI moderation" as a separate toggle).

### 47.3 Chat assistant AI
- `/panel` or `/amoder` can invoke AI to answer chat-specific questions, write warning texts, or summarize logs.
- Rate-limited per chat/user to avoid abuse.

---

## 48. Premium Emojis Only in All Inline Buttons

**Files:** `bot/emoji_registry.py`, `bot/utils/inline_btn.py`, `bot/keyboards.py`, `bot/cms_keyboards.py`, `bot/handlers/*.py`

### 48.1 Audit & replace
- Grep all `InlineKeyboardButton(` across codebase.
- Any button label using plain Unicode emoji must be replaced with premium custom-emoji ID from `EMOJI_IDS`.
- Use `ibtn(text, callback_data, emoji_key)` exclusively for non-URL buttons.
- Use `ibtn_url(text, url, emoji_key)` for URL buttons.

### 48.2 Placeholder cleanup
- Replace placeholder `5253752975997803460` with real IDs or remove from all active buttons.
- Add missing emoji entries to `EMOJI_IDS` for every icon used in UI.

---

## 49. Remove "Enable AI Moderation" Toggle from `/admin` Settings

**Files:** `bot/handlers/bot_admin.py`, `bot/handlers/amoder.py`, `bot/texts.py`, `bot/cms_keyboards.py`

### 49.1 Remove toggle
- Delete the settings button labeled "Включить ИИ модерацию" or similar from `/admin → Настройки` or `/amoder` panels.
- AI is an internal assistant for existing features (auto-mod, warnings, stats summary).
- Do not expose AI as an independent user-facing setting.

### 49.2 Keep AI functionality
- Auto-moderation uses AI silently when enabled in automod panel.
- Admin can enable/disable automod features individually (mats, links, spam).
- AI assists those features; there is no standalone "AI mod" switch.

---

## 50. Delete Unnecessary Files

**Files:** all project files

### 50.1 Audit
- Use `git ls-files` or tree scan to identify:
  - Unused Python modules (`*_bak.py`, `*_old.py`, `__pycache__`).
  - Empty directories, `.pyc`, `.pyo`, `.tmp`, `.log` files.
  - Duplicate handlers or dead code not imported anywhere.
  - Old DB migration scripts no longer referenced.

### 50.2 Actions
- Remove `__pycache__/`, `.pytest_cache/`, `*.pyc`, `.pyo`.
- Delete clearly dead files.
- Do NOT delete anything that might be imported from `__init__.py` or used in production.

---

## 51. Bot Functions Documentation TXT

**Files:** new `docs/BOT_FUNCTIONS.txt` (or `BOT_FUNCTIONS.md`)

### 51.1 Content
Generate a detailed text document listing:
- All user commands with descriptions.
- All admin commands per panel (`/admin`, `/amoder`, `/moder`, `/panel`).
- All mini-games (`R`, `Lin`, `Casino`, `Work`, `Robbery`) with rules and payout formulas.
- All hidden admin features (e.g., `+admin`, economy overrides, channel management).
- Economy system: jobs, taxes, treasury, casino ownership, shareholders, poor bonus, rich tax.
- Database schema summary.
- API integrations (market.gifts, exchange rates, AI provider).
- File paths for each major module.

### 51.2 Format
- Clean text file, UTF-8.
- Sections with `[SECTION]` headers for easy grep/search.

---

## 52. Telegram Business: Remove Anti-Spam

**Files:** `bot/handlers/business.py`, `bot/handlers/chat.py`, `bot/services/business_*.py`

### 52.1 Disable anti-spam
- In Telegram Business mode (when bot acts as business account), remove any anti-spam filter that blocks or warns on fast messages.
- Business messages should be delivered without automated spam moderation.

---

## 53. Telegram Business: Inline Button Composer

**Files:** `bot/handlers/business.py`, `bot/handlers/chat.py`, `bot/services/business_buttons.py`, `bot/texts.py`

### 53.1 Syntax
- User sends a private message to bot or target friend using special syntax:
  ```
  []Текст кнопки[]URL
  ```
  or
  ```
  []кнопка1[]url1&&[]кнопка2[]url2
  ```
- Bot intercepts the message, removes the composer syntax, and sends a new message with `InlineKeyboardMarkup` containing the buttons.

### 53.2 Business sending
- When bot runs in Telegram Business mode:
  - It replaces the outgoing message with an edited version containing inline buttons via `edit_message_text` if the original was sent by the user.
  - Or bot sends a new message on behalf of business with the button markup.

### 53.3 Example
- Input: `[]Купить[][]https://t.me/store`
- Output: message with inline button "Купить" linking to `https://t.me/store`.

---

## 54. Telegram Business: NFT Gifts + Market API

**Files:** `bot/handlers/business.py`, `bot/services/gifts_service.py`, `bot/utils/market_api.py`, `bot/database.py`

### 54.1 Hide star gifts
- In Telegram Business notifications (`NDT/dtars` equivalent), do NOT show regular/star gifts.
- Show ONLY NFT gifts with:
  - Gift name and collection.
  - Direct link to the gift on Market.app.
  - Price in GRAM and USD.
  - From whom (sender display name / username).
- Filter out gifts where `type == "sold"` or `type_details.market_name` is absent / non-NFT.

### 54.2 Market API integration
- Use endpoint documented at `https://api.marketapp.ws/docs/#/gifts/get_gifts_history_v1_gifts_history__get`.
- Token: `743811-8fbd879b3242ece3f48fe8214c23e5b2-1782906251`.
- Request:
  - Headers: `Authorization: Bearer <token>` or `X-API-Key` depending on docs.
  - Include pagination via `cursor` from response.
- Response processing:
  - Parse `items` array.
  - For each item:
    - `address` is NFT contract address.
    - `name` is NFT name.
    - `collection_address` is collection.
    - `type_details.price_nano` → convert to GRAM (divide by 1e9).
    - `lt`, `ts` for timestamps.
    - `type` == `sold` indicates transfer.

### 54.3 Gift notification message
- Sent to business user as bot notification:
  ```
  <b>🎁 NFT Подарок</b>
  <b>Имя:</b> {name}
  <b>Коллекция:</b> {collection}
  <b>Цена:</b> {price_ton:.2f} GRAM (${price_usd:.2f})
  <b>От кого:</b> {sender_name}
  <b>Ссылка:</b> https://market.app/gift/{address}
  ```
- If API fails or is rate-limited, bot silently skips notification rather than crash.

### 54.4 Storage
- Cache last `cursor` per user to avoid re-processing old gifts on reconnect.
- Schedule periodic sync every N minutes.

---

## 55. Global Username/Tag Input in Admin Commands

**Files:** `bot/handlers/admin_users.py`, `bot/handlers/chat.py`, `bot/handlers/work_game.py`, `bot/handlers/business.py`, `bot/handlers/panel.py`, `bot/handlers/game_admin.py`

### 55.1 Every ID input supports @username / tag
- In every admin or user-facing command that expects a `user_id`, accept:
  - Numeric user ID.
  - `@username`.
  - Telegram display name / custom title.
- Use central `resolve_user(...)` from section 9.

### 55.2 Fallback messages
- If resolution fails, reply with: "Пользователь не найден. Введите корректный ID, @username или имя."

---

## 56. Rollout Order (Updated)

**Session priority:**
1. **Database fix & expansion** — foundation, prevents data loss.
2. **Username resolver everywhere** — cross-cutting tool used by almost every feature.
3. **Tax system overhaul + separate config** — economy core.
4. **Work prices + exp system** — visible value.
5. **Casino rewrite (stats, x5/x30, cooldown, chances)** — high visibility.
6. **Casino ownership & shareholder system** — new ownership model, withdrawals, K profile.
7. **Robbery fixes (buttons, %, cooldowns)** — bugs in active feature.
8. **Auto-moderation link/mat removal → admin-only** — moderation.
9. **Admin panel redesign + button emojis** — UX polish.
10. **`+admin` / `+pref` commands fix + /amoder /moder edit message behavior** — moderation UX.
11. **Promo activation count** — small UX improvement.
12. **Channel Management (`/channel`)** — new panel.
13. **CMS rename + timezone** — backend rename, MSK default.
14. **Lin game name customization** — small chat-level setting.
15. **Rules inline button with link in /amoder** — UX improvement.
16. **Telegram Business: NFT Gifts + inline button composer** — business features.
17. **AI integration (free provider)** — auto-mod + chat assistant.
18. **Premium emoji enforcement, remove unnecessary files, docs TXT** — polish & cleanup.
19. **Gukviks, profile reply, poor/rich tax, gifts, channel stats, games table, button optimization** — remaining items.
