import os
import re
import json
import time
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import telebot
from telebot import types

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("Missing BOT_TOKEN env var")

ADMINS = {7587884159, 6160816946}
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID", "7587884159"))
CHANNEL_USERNAME = os.getenv("CHANNEL_USERNAME", "Anmicointiktok")
BANNER_FILE_ID = os.getenv("BANNER_FILE_ID", "")
MIN_VIEWS = 3000
MAX_AGE_DAYS = 7

DB_PATH = "anmi_tiktok_db.json"
bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

USER_STATES = {}


def load_db():
    if not os.path.exists(DB_PATH):
        return {"users": {}, "submissions": {}, "used_urls": [], "counter": 0}
    with open(DB_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_db(data):
    tmp = DB_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DB_PATH)


def normalize_url(url: str) -> str:
    url = url.strip()
    url = re.sub(r"\?.*$", "", url)
    return url.rstrip("/").lower()


def is_valid_tiktok_url(url: str) -> bool:
    return bool(re.match(r"^https?://(www\.|vm\.|vt\.|m\.)?tiktok\.com/.+", url.strip(), re.I))


def main_menu_kb():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("📋 Подать заявку", "📂 Мои заявки")
    kb.row("ℹ️ Информация")
    return kb


def info_kb():
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("📜 Правила", callback_data="info_rules"))
    kb.add(types.InlineKeyboardButton("🔗 Мой TikTok", callback_data="info_accounts"))
    kb.add(types.InlineKeyboardButton("💰 Расценки (от 3000)", callback_data="info_rates"))
    kb.add(types.InlineKeyboardButton("🎬 Скачать баннер", callback_data="info_banner"))
    kb.add(types.InlineKeyboardButton("📢 Канал TikTok", url=f"https://t.me/{CHANNEL_USERNAME}"))
    return kb


@bot.message_handler(commands=["start"])
def cmd_start(message):
    db = load_db()
    uid = str(message.from_user.id)
    db["users"].setdefault(uid, {"accounts": [], "earned_stars": 0, "approved": 0})
    save_db(db)
    bot.send_message(
        message.chat.id,
        "👋 Привет! Это <b>AnMi Coin TikTok</b> — приём нарезок от <b>3 000 просмотров</b>.\n\n"
        "Перед подачей привяжи TikTok-аккаунт в разделе <b>ℹ️ Информация → Мой TikTok</b>.",
        reply_markup=main_menu_kb(),
    )


@bot.message_handler(func=lambda m: m.text == "ℹ️ Информация")
def on_info(message):
    bot.send_message(message.chat.id, "<b>Информация:</b>", reply_markup=info_kb())


@bot.message_handler(func=lambda m: m.text == "📂 Мои заявки")
def on_my_apps(message):
    db = load_db()
    uid = str(message.from_user.id)
    user = db["users"].get(uid, {"accounts": [], "earned_stars": 0, "approved": 0})
    apps = [s for s in db["submissions"].values() if s["user_id"] == uid]
    if not apps:
        bot.send_message(message.chat.id, "Заявок пока нет.")
        return
    lines = [f"Баланс бонусов: <b>{user.get('earned_stars', 0)} ⭐</b> | Одобрено: <b>{user.get('approved', 0)}</b>\n"]
    for s in sorted(apps, key=lambda x: x["id"], reverse=True)[:10]:
        status_map = {"pending": "⏳ На проверке", "approved": "✅ Одобрено", "rejected": "❌ Отклонено"}
        lines.append(f"#{s['id']} — {s['views']} просмотров — {status_map.get(s['status'], s['status'])}")
    bot.send_message(message.chat.id, "\n".join(lines))


@bot.message_handler(func=lambda m: m.text == "📋 Подать заявку")
def on_submit_start(message):
    db = load_db()
    uid = str(message.from_user.id)
    user = db["users"].get(uid)
    if not user or not user.get("accounts"):
        bot.send_message(
            message.chat.id,
            "❌ Сначала добавь TikTok-аккаунт в <b>ℹ️ Информация → Мой TikTok</b>.",
            reply_markup=info_kb(),
        )
        return
    USER_STATES[message.from_user.id] = {"step": "url"}
    bot.send_message(message.chat.id, "1/3 Отправь ссылку на видео в TikTok:")


@bot.message_handler(content_types=["video", "document"])
def on_media_upload(message):
    if message.from_user.id not in ADMINS:
        return
    file_id = message.video.file_id if message.video else message.document.file_id
    bot.reply_to(message, f"<code>{file_id}</code>\nДобавь это в <code>BANNER_FILE_ID</code> на Render.")


@bot.message_handler(func=lambda m: m.from_user.id in USER_STATES)
def on_flow(message):
    uid_int = message.from_user.id
    uid = str(uid_int)
    state = USER_STATES[uid_int]
    text = (message.text or "").strip()

    if state["step"] == "add_account":
        handle = text.lstrip("@").strip()
        if not handle or len(handle) > 40:
            bot.send_message(message.chat.id, "Введи корректный @username TikTok.")
            return
        db = load_db()
        acc_list = db["users"].setdefault(uid, {"accounts": [], "earned_stars": 0, "approved": 0})["accounts"]
        if handle.lower() not in [a.lower() for a in acc_list]:
            acc_list.append(handle)
        save_db(db)
        USER_STATES.pop(uid_int, None)
        bot.send_message(message.chat.id, f"✅ Аккаунт <b>@{handle}</b> привязан.")
        return

    if state["step"] == "url":
        if not is_valid_tiktok_url(text):
            bot.send_message(message.chat.id, "❌ Нужна корректная ссылка на TikTok.")
            return
        norm = normalize_url(text)
        db = load_db()
        if norm in db["used_urls"]:
            bot.send_message(message.chat.id, "❌ Это видео уже подавалось ранее.")
            USER_STATES.pop(uid_int, None)
            return
        state["url"] = text
        state["norm_url"] = norm
        state["step"] = "views"
        bot.send_message(message.chat.id, f"2/3 Укажи количество просмотров (минимум <b>{MIN_VIEWS}</b>):")
        return

    if state["step"] == "views":
        digits = re.sub(r"[^\d]", "", text)
        views = int(digits) if digits else 0
        if views < MIN_VIEWS:
            bot.send_message(message.chat.id, f"❌ Принимаем только от <b>{MIN_VIEWS}</b> просмотров.")
            USER_STATES.pop(uid_int, None)
            return
        state["views"] = views
        state["step"] = "proof"
        bot.send_message(
            message.chat.id,
            "3/3 Отправь <b>скриншот или запись экрана</b> со статистикой и географией просмотров (или напиши «готово», если есть проверка баннера).",
        )
        return

    if state["step"] == "proof":
        db = load_db()
        db["counter"] += 1
        sub_id = db["counter"]
        user = db["users"].get(uid, {"accounts": []})
        sub = {
            "id": sub_id,
            "user_id": uid,
            "username": message.from_user.username or "",
            "accounts": user.get("accounts", []),
            "url": state["url"],
            "norm_url": state["norm_url"],
            "views": state["views"],
            "status": "pending",
            "created_at": int(time.time()),
        }
        db["submissions"][str(sub_id)] = sub
        db["used_urls"].append(state["norm_url"])
        save_db(db)
        USER_STATES.pop(uid_int, None)

        kb = types.InlineKeyboardMarkup()
        kb.row(
            types.InlineKeyboardButton("✅ Одобрить (+10 ⭐)", callback_data=f"app_ok:{sub_id}:10"),
            types.InlineKeyboardButton("❌ Отклонить", callback_data=f"app_no:{sub_id}"),
        )
        admin_text = (
            f"📥 <b>Заявка #{sub_id}</b>\n"
            f"Игрок: <code>{uid}</code> (@{sub['username']})\n"
            f"Аккаунты: {', '.join('@'+a for a in sub['accounts'])}\n"
            f"Просмотров: <b>{sub['views']}</b>\n"
            f"Ссылка: {sub['url']}"
        )
        if message.photo:
            bot.send_photo(ADMIN_CHAT_ID, message.photo[-1].file_id, caption=admin_text, reply_markup=kb)
        elif message.video:
            bot.send_video(ADMIN_CHAT_ID, message.video.file_id, caption=admin_text, reply_markup=kb)
        else:
            bot.send_message(ADMIN_CHAT_ID, admin_text, reply_markup=kb)

        bot.send_message(message.chat.id, f"✅ Заявка <b>#{sub_id}</b> отправлена на проверку.")


@bot.callback_query_handler(func=lambda c: True)
def on_cb(call):
    data = call.data or ""
    uid = str(call.from_user.id)

    if data == "info_rules":
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            f"📜 <b>Правила AnMi Coin TikTok</b>\n"
            f"• Минимум <b>{MIN_VIEWS}</b> просмотров.\n"
            f"• Подача до <b>{MAX_AGE_DAYS}</b> дней после публикации.\n"
            f"• Обязателен баннер AnMi Coin (если требуется для формата).\n"
            f"• Без накрутки, дублей и удаления ролика после выплаты.",
        )
    elif data == "info_rates":
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "💰 <b>Расценки (базовые):</b>\n"
            "• 3 000 – 9 999 просмотров: бонус / кейс\n"
            "• 10 000+ просмотров: повышенный бонус\n"
            f"Подробности в канале @{CHANNEL_USERNAME}",
        )
    elif data == "info_accounts":
        bot.answer_callback_query(call.id)
        db = load_db()
        accs = db["users"].get(uid, {}).get("accounts", [])
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("➕ Добавить аккаунт", callback_data="add_acc"))
        txt = "Привязанные аккаунты:\n" + ("\n".join(f"• @{a}" for a in accs) if accs else "Нет")
        bot.send_message(call.message.chat.id, txt, reply_markup=kb)
    elif data == "add_acc":
        bot.answer_callback_query(call.id)
        USER_STATES[call.from_user.id] = {"step": "add_account"}
        bot.send_message(call.message.chat.id, "Введи свой @username в TikTok:")
    elif data == "info_banner":
        bot.answer_callback_query(call.id)
        if BANNER_FILE_ID:
            bot.send_video(call.message.chat.id, BANNER_FILE_ID, caption="🎬 Официальный баннер AnMi Coin")
        else:
            bot.send_message(
                call.message.chat.id,
                "Баннер ещё не привязан в <code>BANNER_FILE_ID</code>. Админ может отправить видео боту, чтобы получить file_id.",
            )
    elif data.startswith("app_ok:") or data.startswith("app_no:"):
        if call.from_user.id not in ADMINS:
            bot.answer_callback_query(call.id, "Нет прав", show_alert=True)
            return
        db = load_db()
        parts = data.split(":")
        sub_id = parts[1]
        sub = db["submissions"].get(sub_id)
        if not sub or sub["status"] != "pending":
            bot.answer_callback_query(call.id, "Уже обработано")
            return
        target_uid = sub["user_id"]
        user = db["users"].setdefault(target_uid, {"accounts": [], "earned_stars": 0, "approved": 0})
        if data.startswith("app_ok:"):
            reward = int(parts[2])
            sub["status"] = "approved"
            user["earned_stars"] = user.get("earned_stars", 0) + reward
            user["approved"] = user.get("approved", 0) + 1
            save_db(db)
            bot.send_message(int(target_uid), f"✅ Заявка #{sub_id} одобрена! Начислено <b>+{reward} ⭐</b>.")
            bot.answer_callback_query(call.id, "Одобрено")
        else:
            sub["status"] = "rejected"
            save_db(db)
            bot.send_message(int(target_uid), f"❌ Заявка #{sub_id} отклонена (проверь баннер, статистику или правила).")
            bot.answer_callback_query(call.id, "Отклонено")


def start_health_server():
    port = int(os.getenv("PORT", "10000"))

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, format, *args):
            return

    server = HTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


if __name__ == "__main__":
    start_health_server()
    bot.infinity_polling(skip_pending=True)
