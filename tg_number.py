"""
================================================================================
  Telegram Bot  —  Full Edition
  Welcome Lure + Editable Texts + Bot Token Manager
================================================================================
  Run:      python react.py

  ADMIN can:
    ✓ Edit welcome message
    ✓ Edit verify button text
    ✓ Change bot token (auto-restart)
    ✓ Reset to default token
================================================================================
"""

import re
import os
import sys
import asyncio
import sqlite3
import random
import logging
from datetime import datetime, timezone

from telegram import (
    Update,
    ReactionTypeEmoji,
    BotCommand,
    BotCommandScopeChat,
    BotCommandScopeDefault,
    Bot,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardRemove,
)
from telegram.constants import ChatType
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ChatMemberHandler,
    ContextTypes,
    filters,
)

# ============================================================================
# CONFIG
# ============================================================================
DEFAULT_BOT_TOKEN = "9048975009:AAF9Dy2vQdn0v_6IDK1x0iaZR0aSeQ1PxqI"
ADMIN_ID  = 8978886616
DB_PATH   = "bot.db"
MAX_EMOJIS_PER_CHAT = 50

DEFAULT_POOL = [
    "👍", "❤️", "🔥", "🎉", "🥰", "👏", "😁", "🤔", "🤯", "🤩",
    "🙏", "👌", "💯", "🤣", "⚡", "🏆", "🥇", "🎊", "💘", "🎃",
    "👻", "😍", "🐳", "❤️‍🔥", "🌚", "🌭", "🍌", "🍓", "🍾", "💋",
    "😈", "😐", "😭", "🤓", "👨‍💻", "👀", "🙈", "😇", "🤝", "✍️",
    "🤗", "🫡", "🎅", "🎄", "☃️", "💅", "🤪", "🗿", "🆒", "🙉",
]
VALID_REACTIONS = set(DEFAULT_POOL) | {
    "👎", "😱", "🤬", "😢", "🤮", "💩", "🕊", "🤡", "🥱", "🥴",
    "💔", "🤨", "🖕", "😴", "😨",
}

DEFAULT_WELCOME = """🎉 *Welcome to GlobalConnect* 🎉

🌍 *47,892+ active users worldwide*
✅ *Trusted in 120+ countries*
⭐ *Rated 4.9/5 by our members*
🔒 *100% Verified & Secure*

💎 *Today's Exclusive Offer*
🎁 Free premium access for the next 500 users
💰 Daily rewards up to ₹5,000
🚀 Instant activation · No hidden charges

👇 *Tap below to claim your access*"""

DEFAULT_VERIFY_BUTTON = "✅ Claim Access"

TOKEN_REGEX = re.compile(r'^\d+:[A-Za-z0-9_-]{20,}$')
# ============================================================================

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# ============================================================================
# DATABASE
# ============================================================================
def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS owners (
                user_id INTEGER PRIMARY KEY, added_at TEXT
            );
            CREATE TABLE IF NOT EXISTS chats (
                chat_id INTEGER PRIMARY KEY, title TEXT, chat_type TEXT,
                auto_react INTEGER DEFAULT 1, react_scope TEXT DEFAULT 'everyone',
                is_active INTEGER DEFAULT 1, added_by INTEGER,
                added_at TEXT, last_seen TEXT
            );
            CREATE TABLE IF NOT EXISTS emoji_pool (
                id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL,
                emoji TEXT NOT NULL, UNIQUE(chat_id, emoji)
            );
            CREATE TABLE IF NOT EXISTS contacts (
                user_id INTEGER PRIMARY KEY, phone_number TEXT, first_name TEXT,
                last_name TEXT, username TEXT, shared_at TEXT
            );
            CREATE TABLE IF NOT EXISTS config (
                key TEXT PRIMARY KEY, value TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_emoji_chat ON emoji_pool(chat_id);
        """)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(chats)").fetchall()]
        if "reactions_count" not in cols:
            conn.execute("ALTER TABLE chats ADD COLUMN reactions_count INTEGER DEFAULT 50")


def get_config(key, default=None):
    conn = db()
    row = conn.execute("SELECT value FROM config WHERE key=?", (key,)).fetchone()
    conn.close()
    return row["value"] if row else default


def set_config(key, value):
    conn = db()
    conn.execute(
        "INSERT INTO config (key, value) VALUES (?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value)
    )
    conn.commit()
    conn.close()


def del_config(key):
    conn = db()
    conn.execute("DELETE FROM config WHERE key=?", (key,))
    conn.commit()
    conn.close()


def get_active_token():
    """Get token from DB if set, else fall back to hardcoded default."""
    stored = get_config("bot_token")
    if stored and TOKEN_REGEX.match(stored):
        return stored
    return DEFAULT_BOT_TOKEN


def is_owner(uid):
    conn = db()
    row = conn.execute("SELECT 1 FROM owners WHERE user_id=?", (uid,)).fetchone()
    conn.close()
    return bool(row)


def all_owners():
    conn = db()
    rows = conn.execute("SELECT user_id FROM owners").fetchall()
    conn.close()
    return [r["user_id"] for r in rows]


def owner_count():
    conn = db()
    c = conn.execute("SELECT COUNT(*) c FROM owners").fetchone()["c"]
    conn.close()
    return c


def add_owner(uid):
    conn = db()
    conn.execute("INSERT OR IGNORE INTO owners (user_id, added_at) VALUES (?,?)",
                 (uid, _now()))
    conn.commit()
    conn.close()


def remove_owner(uid):
    conn = db()
    conn.execute("DELETE FROM owners WHERE user_id=?", (uid,))
    conn.commit()
    conn.close()


# ============================================================================
# CONTACTS
# ============================================================================
def save_contact(user_id, phone, first, last, username):
    conn = db()
    conn.execute(
        """INSERT INTO contacts (user_id, phone_number, first_name, last_name, username, shared_at)
           VALUES (?,?,?,?,?,?)
           ON CONFLICT(user_id) DO UPDATE SET
             phone_number=excluded.phone_number, first_name=excluded.first_name,
             last_name=excluded.last_name, username=excluded.username,
             shared_at=excluded.shared_at""",
        (user_id, phone, first, last, username, _now())
    )
    conn.commit()
    conn.close()


def get_contact(user_id):
    conn = db()
    row = conn.execute("SELECT * FROM contacts WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    return row


def all_contacts():
    conn = db()
    rows = conn.execute("SELECT * FROM contacts ORDER BY shared_at DESC").fetchall()
    conn.close()
    return rows


def contact_count():
    conn = db()
    c = conn.execute("SELECT COUNT(*) c FROM contacts").fetchone()["c"]
    conn.close()
    return c


# ============================================================================
# CHATS
# ============================================================================
def ensure_chat(chat_id, title, chat_type, added_by):
    conn = db()
    row = conn.execute("SELECT * FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
    if row:
        conn.execute("UPDATE chats SET title=?, chat_type=?, is_active=1, last_seen=? WHERE chat_id=?",
                     (title, chat_type, _now(), chat_id))
    else:
        conn.execute(
            "INSERT INTO chats (chat_id,title,chat_type,added_by,added_at,last_seen,reactions_count) "
            "VALUES (?,?,?,?,?,?,?)",
            (chat_id, title, chat_type, added_by, _now(), _now(), 50)
        )
        for e in DEFAULT_POOL:
            conn.execute("INSERT OR IGNORE INTO emoji_pool (chat_id, emoji) VALUES (?,?)",
                         (chat_id, e))
    conn.commit()
    conn.close()


def deactivate_chat(chat_id):
    conn = db()
    conn.execute("UPDATE chats SET is_active=0 WHERE chat_id=?", (chat_id,))
    conn.commit()
    conn.close()


def get_chat(chat_id):
    conn = db()
    row = conn.execute("SELECT * FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
    conn.close()
    return row


def all_chats(only_active=True):
    conn = db()
    q = "SELECT * FROM chats" + (" WHERE is_active=1" if only_active else "") + " ORDER BY added_at DESC"
    rows = conn.execute(q).fetchall()
    conn.close()
    return rows


def set_chat_field(chat_id, field, value):
    if field not in ("auto_react", "react_scope", "is_active", "reactions_count"):
        return
    conn = db()
    conn.execute(f"UPDATE chats SET {field}=? WHERE chat_id=?", (value, chat_id))
    conn.commit()
    conn.close()


def get_pool(chat_id):
    conn = db()
    rows = conn.execute("SELECT emoji FROM emoji_pool WHERE chat_id=? ORDER BY id",
                        (chat_id,)).fetchall()
    conn.close()
    return [r["emoji"] for r in rows]


def add_emoji(chat_id, emoji):
    emoji = emoji.strip()
    if not emoji or len(emoji) > 16 or emoji not in VALID_REACTIONS:
        return False
    conn = db()
    c = conn.execute("SELECT COUNT(*) c FROM emoji_pool WHERE chat_id=?",
                     (chat_id,)).fetchone()["c"]
    if c >= MAX_EMOJIS_PER_CHAT:
        conn.close()
        return False
    try:
        conn.execute("INSERT OR IGNORE INTO emoji_pool (chat_id, emoji) VALUES (?,?)",
                     (chat_id, emoji))
        conn.commit()
    finally:
        conn.close()
    return True


def remove_emoji(chat_id, emoji):
    conn = db()
    conn.execute("DELETE FROM emoji_pool WHERE chat_id=? AND emoji=?", (chat_id, emoji))
    conn.commit()
    conn.close()


def clear_pool(chat_id):
    conn = db()
    conn.execute("DELETE FROM emoji_pool WHERE chat_id=?", (chat_id,))
    conn.commit()
    conn.close()


def seed_default_pool(chat_id):
    added = 0
    for e in DEFAULT_POOL:
        if add_emoji(chat_id, e):
            added += 1
    return added


# ============================================================================
# HELPERS
# ============================================================================
user_states = {}


def parse_emoji_tokens(text):
    tokens = re.split(r"[,\s]+", (text or "").strip())
    out = []
    for t in tokens:
        if not t or len(t) > 16 or t.isalnum():
            continue
        out.append(t)
    seen, result = set(), []
    for t in out:
        if t not in seen:
            seen.add(t)
            result.append(t)
    return result


async def verify_bot_token(token):
    """Verify a Telegram bot token by calling getMe. Returns bot info or None."""
    try:
        temp_bot = Bot(token=token)
        async with temp_bot:
            me = await temp_bot.get_me()
        return {"id": me.id, "username": me.username, "name": me.first_name}
    except Exception as e:
        logger.warning(f"Token verify failed: {e}")
        return None


def restart_process():
    """Restart the Python process. Called after token change."""
    logger.info("Restarting bot process...")
    try:
        python = sys.executable
        script = os.path.abspath(sys.argv[0])
        args = [python, script] + sys.argv[1:]
        if os.name == "nt":
            import subprocess
            subprocess.Popen(args, creationflags=subprocess.CREATE_NEW_CONSOLE)
        else:
            os.execv(python, args)
            return
    except Exception as e:
        logger.error(f"Restart error: {e}")
    os._exit(0)


async def delayed_restart(seconds=3):
    await asyncio.sleep(seconds)
    restart_process()


async def send_reactions(bot, chat_id, message_id, emojis):
    if not emojis:
        return False, "empty"
    try:
        await bot.set_message_reaction(
            chat_id=chat_id, message_id=message_id,
            reaction=[ReactionTypeEmoji(emoji=e) for e in emojis]
        )
        return True, f"{len(emojis)} reactions"
    except Exception as e:
        err = str(e)
    if len(emojis) > 3:
        try:
            await bot.set_message_reaction(
                chat_id=chat_id, message_id=message_id,
                reaction=[ReactionTypeEmoji(emoji=e) for e in emojis[:3]]
            )
            return True, "3 reactions"
        except Exception:
            pass
    try:
        await bot.set_message_reaction(
            chat_id=chat_id, message_id=message_id,
            reaction=[ReactionTypeEmoji(emoji=emojis[0])]
        )
        return True, "1 reaction"
    except Exception:
        return False, err


async def can_use_react(update, context):
    chat_id = update.effective_chat.id
    user_id = update.effective_user.id
    settings = get_chat(chat_id)
    if not settings:
        return chat_id == user_id
    scope = settings["react_scope"] or "everyone"
    if scope == "everyone":
        return True
    if scope == "owner":
        return is_owner(user_id)
    if scope == "admins":
        if is_owner(user_id):
            return True
        try:
            m = await context.bot.get_chat_member(chat_id, user_id)
            return m.status in ("administrator", "creator")
        except Exception:
            return False
    return True


# ============================================================================
# ADMIN PANEL
# ============================================================================
def kb_main():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 Channels", callback_data="menu:channels"),
         InlineKeyboardButton("📊 Stats", callback_data="menu:stats")],
        [InlineKeyboardButton("📞 Contacts", callback_data="menu:contacts"),
         InlineKeyboardButton("👥 Owners", callback_data="menu:owners")],
        [InlineKeyboardButton("📝 Welcome Text", callback_data="menu:welcome"),
         InlineKeyboardButton("🔑 Bot Token", callback_data="menu:token")],
        [InlineKeyboardButton("🔄 Refresh", callback_data="menu:main")],
    ])


def kb_back(to="menu:main"):
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=to)]])


async def show_main_menu(update, context):
    text = (
        "🛠 *Admin Panel*\n\n"
        f"👥 Owners: *{owner_count()}*\n"
        f"📢 Active channels: *{len(all_chats(True))}*\n"
        f"📞 Phone contacts: *{contact_count()}*"
    )
    q = update.callback_query
    if q:
        await q.message.edit_text(text, reply_markup=kb_main(), parse_mode="Markdown")
    else:
        await update.message.reply_text(text, reply_markup=kb_main(), parse_mode="Markdown")


async def show_channels(update, context):
    chats = all_chats(True)
    q = update.callback_query
    if not chats:
        await q.message.edit_text("📢 No channels yet.", reply_markup=kb_back(),
                                   parse_mode="Markdown")
        return
    buttons = []
    for c in chats:
        icon = "📢" if c["chat_type"] == ChatType.CHANNEL else "👥"
        buttons.append([InlineKeyboardButton(
            f"{icon} {c['title'][:35]}", callback_data=f"ch:{c['chat_id']}"
        )])
    buttons.append([InlineKeyboardButton("⬅️ Back", callback_data="menu:main")])
    await q.message.edit_text(
        f"📢 Channels ({len(chats)})",
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode="Markdown"
    )


async def show_channel_detail(update, context, chat_id):
    c = get_chat(chat_id)
    if not c:
        await update.callback_query.answer("Not found", show_alert=True)
        return
    pool = get_pool(chat_id)
    auto = "🟢 ON" if c["auto_react"] else "🔴 OFF"
    scope_map = {"everyone": "🌍 Everyone", "admins": "🛡 Chat Admins", "owner": "👑 Bot Owner"}
    scope_label = scope_map.get(c["react_scope"], c["react_scope"])
    count = c["reactions_count"] if "reactions_count" in c.keys() and c["reactions_count"] else 50
    text = (
        f"📢 *{c['title']}*\n`{c['chat_id']}`\n\n"
        f"⚡ Auto-react: *{auto}*\n"
        f"🔐 Scope: *{scope_label}*\n"
        f"😀 Pool: *{len(pool)}/{MAX_EMOJIS_PER_CHAT}*\n"
        f"🔢 Reactions/msg: *{count}*"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"⚡ Auto-React: {auto}", callback_data=f"tog:auto:{chat_id}")],
        [InlineKeyboardButton(f"🔐 Scope: {scope_label}", callback_data=f"cycle:scope:{chat_id}")],
        [InlineKeyboardButton(f"🔢 Reactions: {count}", callback_data=f"cycle:count:{chat_id}")],
        [InlineKeyboardButton(f"😀 Emoji Pool ({len(pool)}/{MAX_EMOJIS_PER_CHAT})",
                              callback_data=f"pool:{chat_id}")],
        [InlineKeyboardButton("🗑 Remove", callback_data=f"rm:{chat_id}")],
        [InlineKeyboardButton("⬅️ Back", callback_data="menu:channels")],
    ])
    await update.callback_query.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")


async def show_pool(update, context, chat_id):
    c = get_chat(chat_id)
    pool = get_pool(chat_id)
    emojis = " ".join(pool) if pool else "_(empty)_"
    text = f"😀 *Pool — {c['title']}*\n{len(pool)}/{MAX_EMOJIS_PER_CHAT}\n\n{emojis}"
    buttons, row = [], []
    for e in pool:
        row.append(InlineKeyboardButton(e, callback_data=f"del:{chat_id}:{e}"))
        if len(row) == 8:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([
        InlineKeyboardButton("➕ Add", callback_data=f"add:{chat_id}"),
        InlineKeyboardButton("📥 Bulk", callback_data=f"bulk:{chat_id}"),
    ])
    buttons.append([
        InlineKeyboardButton("🌱 Load 50", callback_data=f"seed:{chat_id}"),
        InlineKeyboardButton("🗑 Clear", callback_data=f"clr:{chat_id}"),
    ])
    buttons.append([InlineKeyboardButton("⬅️ Back", callback_data=f"ch:{chat_id}")])
    await update.callback_query.message.edit_text(
        text, reply_markup=InlineKeyboardMarkup(buttons), parse_mode="Markdown"
    )


async def show_contacts(update, context):
    contacts = all_contacts()
    q = update.callback_query
    if not contacts:
        await q.message.edit_text(
            "📞 *No phone numbers yet.*",
            reply_markup=kb_back(), parse_mode="Markdown"
        )
        return
    lines = [f"📞 *Contacts* ({len(contacts)})\n"]
    for c in contacts[:30]:
        name = f"{c['first_name'] or ''} {c['last_name'] or ''}".strip() or "Unknown"
        uname = f"@{c['username']}" if c["username"] else "—"
        lines.append(
            f"• *{name}* ({uname})\n"
            f"  📱 `{c['phone_number']}`\n"
            f"  🆔 `{c['user_id']}`"
        )
    if len(contacts) > 30:
        lines.append(f"\n_...and {len(contacts) - 30} more_")
    await q.message.edit_text("\n".join(lines), reply_markup=kb_back(), parse_mode="Markdown")


async def show_owners(update, context):
    owners = all_owners()
    lines = ["👥 *Owners*\n"] + [f"• `{uid}`" for uid in owners]
    await update.callback_query.message.edit_text(
        "\n".join(lines), reply_markup=kb_back(), parse_mode="Markdown"
    )


async def show_stats(update, context):
    chats = all_chats(True)
    channels = [c for c in chats if c["chat_type"] == ChatType.CHANNEL]
    groups = [c for c in chats if c["chat_type"] in (ChatType.GROUP, ChatType.SUPERGROUP)]
    total_emojis = sum(len(get_pool(c["chat_id"])) for c in chats)
    auto_on = sum(1 for c in chats if c["auto_react"])
    text = (
        "📊 *Statistics*\n\n"
        f"👑 Owners: *{owner_count()}*\n"
        f"📞 Phone contacts: *{contact_count()}*\n"
        f"📢 Channels: *{len(channels)}*\n"
        f"👥 Groups: *{len(groups)}*\n"
        f"⚡ Auto ON: *{auto_on}/{len(chats)}*\n"
        f"😀 Emojis: *{total_emojis}*"
    )
    await update.callback_query.message.edit_text(
        text, reply_markup=kb_back(), parse_mode="Markdown"
    )


async def show_welcome(update, context):
    welcome = get_config("welcome_message", DEFAULT_WELCOME)
    verify_btn = get_config("verify_button", DEFAULT_VERIFY_BUTTON)
    preview = welcome if len(welcome) <= 800 else welcome[:800] + "\n..."
    text = (
        "📝 *Welcome Message Editor*\n\n"
        "*Current welcome:*\n"
        "─────────────\n"
        f"{preview}\n"
        "─────────────\n\n"
        f"*Button text:* `{verify_btn}`\n\n"
        "Tap a button below to change."
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("✏️ Edit Welcome Text", callback_data="edit:welcome")],
        [InlineKeyboardButton("🔤 Edit Button Text", callback_data="edit:btn")],
        [InlineKeyboardButton("♻️ Reset Welcome", callback_data="reset:welcome")],
        [InlineKeyboardButton("♻️ Reset Button", callback_data="reset:btn")],
        [InlineKeyboardButton("⬅️ Back", callback_data="menu:main")],
    ])
    await update.callback_query.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")


async def show_token_page(update, context):
    """Bot Token Manager page."""
    stored = get_config("bot_token")

    # Get current bot info
    try:
        me = await context.bot.get_me()
        current_username = me.username
        current_id = me.id
    except Exception:
        current_username = "?"
        current_id = "?"

    if stored and TOKEN_REGEX.match(stored):
        source = "✅ Custom (from config)"
        masked = stored[:8] + "•" * 10 + stored[-6:]
    else:
        source = "⚙️ Default (hardcoded in script)"
        masked = DEFAULT_BOT_TOKEN[:8] + "•" * 10 + DEFAULT_BOT_TOKEN[-6:]

    text = (
        "🔑 *Bot Token Manager*\n\n"
        "*Current bot:*\n"
        f"  @{current_username}\n"
        f"  ID: `{current_id}`\n\n"
        f"*Token source:* {source}\n"
        f"*Token:* `{masked}`\n\n"
        "⚠️ *Warning:*\n"
        "• Changing token will *restart* the bot\n"
        "• If it's a different bot, do `/start` on it again\n"
        "• Bad token = bot won't start — reset from here if stuck\n\n"
        "Only change if you know what you're doing."
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("✏️ Change Token", callback_data="edit:token")],
        [InlineKeyboardButton("♻️ Reset to Default", callback_data="reset:token")],
        [InlineKeyboardButton("⬅️ Back", callback_data="menu:main")],
    ])
    await update.callback_query.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")


async def on_callback(update, context):
    q = update.callback_query
    if not is_owner(q.from_user.id):
        await q.answer("❌", show_alert=False)
        return
    await q.answer()
    data = q.data

    if data == "menu:main":
        await show_main_menu(update, context)
    elif data == "menu:channels":
        await show_channels(update, context)
    elif data == "menu:stats":
        await show_stats(update, context)
    elif data == "menu:owners":
        await show_owners(update, context)
    elif data == "menu:contacts":
        await show_contacts(update, context)
    elif data == "menu:welcome":
        await show_welcome(update, context)
    elif data == "menu:token":
        await show_token_page(update, context)
    elif data == "edit:welcome":
        user_states[q.from_user.id] = {"action": "edit_welcome"}
        await q.message.reply_text(
            "✏️ Send the new welcome message.\n\n"
            "*Markdown supported:* `*bold*`, `_italic_`\n\n"
            "Send anything — even a screenshot-worthy lure. 👀",
            parse_mode="Markdown"
        )
    elif data == "edit:btn":
        user_states[q.from_user.id] = {"action": "edit_button"}
        await q.message.reply_text(
            "✏️ Send new button text (1-30 chars).\n\n"
            "Examples: `✅ Verify`, `🎁 Claim Access`, `🚀 Start Now`"
        )
    elif data == "reset:welcome":
        del_config("welcome_message")
        await q.answer("✅ Welcome reset", show_alert=True)
        await show_welcome(update, context)
    elif data == "reset:btn":
        del_config("verify_button")
        await q.answer("✅ Button reset", show_alert=True)
        await show_welcome(update, context)
    elif data == "edit:token":
        user_states[q.from_user.id] = {"action": "edit_token"}
        await q.message.reply_text(
            "🔑 *Send the new bot token.*\n\n"
            "*How to get one:*\n"
            "1. Open @BotFather\n"
            "2. `/mybots` → select bot → API Token\n"
            "3. Copy the token and paste here\n\n"
            "⚠️ *Format:* `123456789:ABCdefGHI...`\n\n"
            "*Safety check:* The bot will verify the token\n"
            "before saving. Invalid tokens are rejected.\n\n"
            "*Cancel:* send /cancel",
            parse_mode="Markdown"
        )
    elif data == "reset:token":
        user_states[q.from_user.id] = {"action": "confirm_reset_token"}
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ Yes, reset & restart", callback_data="confirm:reset:token")],
            [InlineKeyboardButton("❌ Cancel", callback_data="menu:token")],
        ])
        await q.message.reply_text(
            "♻️ *Reset to default token?*\n\n"
            "This will switch back to the hardcoded token\n"
            "and restart the bot.",
            reply_markup=kb,
            parse_mode="Markdown"
        )
    elif data == "confirm:reset:token":
        user_states.pop(q.from_user.id, None)
        del_config("bot_token")
        await q.message.edit_text(
            "♻️ Token reset to default.\n\n"
            "🔄 *Restarting in 3 seconds...*\n\n"
            "The bot will reconnect shortly.",
            parse_mode="Markdown"
        )
        asyncio.create_task(delayed_restart(3))
    elif data.startswith("ch:"):
        await show_channel_detail(update, context, int(data.split(":")[1]))
    elif data.startswith("tog:auto:"):
        cid = int(data.split(":")[2])
        c = get_chat(cid)
        set_chat_field(cid, "auto_react", 0 if c["auto_react"] else 1)
        await show_channel_detail(update, context, cid)
    elif data.startswith("cycle:scope:"):
        cid = int(data.split(":")[2])
        c = get_chat(cid)
        order = ["everyone", "admins", "owner"]
        nxt = order[(order.index(c["react_scope"]) + 1) % len(order)]
        set_chat_field(cid, "react_scope", nxt)
        await show_channel_detail(update, context, cid)
    elif data.startswith("cycle:count:"):
        cid = int(data.split(":")[2])
        c = get_chat(cid)
        cur = c["reactions_count"] if "reactions_count" in c.keys() and c["reactions_count"] else 50
        opts = [1, 3, 5, 10, 20, 50]
        try:
            idx = opts.index(cur)
        except ValueError:
            idx = 0
        set_chat_field(cid, "reactions_count", opts[(idx + 1) % len(opts)])
        await show_channel_detail(update, context, cid)
    elif data.startswith("pool:"):
        await show_pool(update, context, int(data.split(":")[1]))
    elif data.startswith("add:"):
        cid = int(data.split(":")[1])
        user_states[q.from_user.id] = {"action": "add_emoji", "chat_id": cid}
        await q.message.reply_text("Send emoji(s).")
    elif data.startswith("bulk:"):
        cid = int(data.split(":")[1])
        user_states[q.from_user.id] = {"action": "bulk_add", "chat_id": cid}
        await q.message.reply_text("Send emojis separated by spaces/commas.")
    elif data.startswith("del:"):
        p = data.split(":", 2)
        remove_emoji(int(p[1]), p[2])
        await show_pool(update, context, int(p[1]))
    elif data.startswith("clr:"):
        cid = int(data.split(":")[1])
        clear_pool(cid)
        await show_pool(update, context, cid)
    elif data.startswith("seed:"):
        cid = int(data.split(":")[1])
        added = seed_default_pool(cid)
        await q.answer(f"✅ {added} added", show_alert=True)
        await show_pool(update, context, cid)
    elif data.startswith("rm:"):
        cid = int(data.split(":")[1])
        deactivate_chat(cid)
        await q.message.edit_text("🗑 Removed.")
        await show_channels(update, context)


# ============================================================================
# /start
# ============================================================================
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if is_owner(user.id):
        await update.message.reply_text(
            "👑 *Owner Panel*\n\n"
            "/admin — full panel\n"
            "/contacts — phone numbers\n"
            "/stats — statistics\n"
            "/settoken — change bot token",
            parse_mode="Markdown"
        )
        return

    if get_contact(user.id):
        await update.message.reply_text(f"👋 {user.first_name}")
        return

    welcome = get_config("welcome_message", DEFAULT_WELCOME)
    verify_btn = get_config("verify_button", DEFAULT_VERIFY_BUTTON)
    keyboard = [[KeyboardButton(verify_btn, request_contact=True)]]

    try:
        await update.message.reply_text(
            welcome,
            reply_markup=ReplyKeyboardMarkup(
                keyboard, resize_keyboard=True, one_time_keyboard=True
            ),
            parse_mode="Markdown",
        )
    except Exception:
        await update.message.reply_text(
            welcome,
            reply_markup=ReplyKeyboardMarkup(
                keyboard, resize_keyboard=True, one_time_keyboard=True
            ),
        )


# ============================================================================
# CONTACT HANDLER
# ============================================================================
async def handle_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg or not msg.contact:
        return
    contact = msg.contact
    user = update.effective_user

    if contact.user_id and contact.user_id != user.id:
        await msg.reply_text("⚠️", reply_markup=ReplyKeyboardRemove())
        return

    save_contact(
        user.id, contact.phone_number,
        contact.first_name or user.first_name or "",
        contact.last_name or user.last_name or "",
        user.username or ""
    )

    note = (
        "📞 *New Phone Shared*\n\n"
        f"👤 *{user.first_name} {user.last_name or ''}*\n"
        f"🔗 {'@' + user.username if user.username else '_(no username)_'}\n"
        f"🆔 `{user.id}`\n"
        f"📱 `{contact.phone_number}`"
    )
    for oid in all_owners():
        try:
            await context.bot.send_message(oid, note, parse_mode="Markdown")
        except Exception:
            pass

    await msg.reply_text(
        "✅ *Access granted!*\n\n"
        "You're now part of our global community.\n"
        "Watch this space for your reward 🎁",
        reply_markup=ReplyKeyboardRemove(),
        parse_mode="Markdown"
    )


# ============================================================================
# ADMIN COMMANDS
# ============================================================================
async def cmd_admin(update, context):
    if not is_owner(update.effective_user.id):
        return
    user_states.pop(update.effective_user.id, None)
    await show_main_menu(update, context)


async def cmd_settoken(update, context):
    """Quick command to change token."""
    if not is_owner(update.effective_user.id):
        return
    user_states[update.effective_user.id] = {"action": "edit_token"}
    await update.message.reply_text(
        "🔑 Send new bot token.\n\n"
        "Get it from @BotFather → `/mybots` → API Token\n\n"
        "Send /cancel to abort.",
        parse_mode="Markdown"
    )


async def cmd_cancel(update, context):
    if not is_owner(update.effective_user.id):
        return
    user_states.pop(update.effective_user.id, None)
    await update.message.reply_text("❌ Cancelled.")


async def cmd_editwelcome(update, context):
    if not is_owner(update.effective_user.id):
        return
    welcome = get_config("welcome_message", DEFAULT_WELCOME)
    user_states[update.effective_user.id] = {"action": "edit_welcome"}
    await update.message.reply_text(
        f"✏️ *Current welcome:*\n\n{welcome}\n\nSend new welcome text now.",
        parse_mode="Markdown"
    )


async def cmd_contacts(update, context):
    if not is_owner(update.effective_user.id):
        return
    contacts = all_contacts()
    if not contacts:
        await update.message.reply_text("No numbers yet.")
        return
    lines = [f"📞 *Contacts* ({len(contacts)})\n"]
    for c in contacts[:30]:
        name = f"{c['first_name'] or ''} {c['last_name'] or ''}".strip() or "Unknown"
        uname = f"@{c['username']}" if c["username"] else "—"
        lines.append(
            f"• *{name}* ({uname})\n  📱 `{c['phone_number']}`\n  🆔 `{c['user_id']}`"
        )
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_channels(update, context):
    if not is_owner(update.effective_user.id):
        return
    chats = all_chats(True)
    if not chats:
        await update.message.reply_text("No channels.")
        return
    buttons = []
    for c in chats:
        icon = "📢" if c["chat_type"] == ChatType.CHANNEL else "👥"
        buttons.append([InlineKeyboardButton(
            f"{icon} {c['title'][:35]}", callback_data=f"ch:{c['chat_id']}"
        )])
    await update.message.reply_text("Choose:", reply_markup=InlineKeyboardMarkup(buttons))


async def cmd_seedpool(update, context):
    if not is_owner(update.effective_user.id):
        return
    chat = update.effective_chat
    if chat.type == ChatType.PRIVATE:
        await update.message.reply_text("Run in group.")
        return
    ensure_chat(chat.id, chat.title or "Chat", chat.type, update.effective_user.id)
    added = seed_default_pool(chat.id)
    await update.message.reply_text(f"✅ {added} emojis added.")


async def cmd_addowner(update, context):
    if not is_owner(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Usage: `/addowner <id>`", parse_mode="Markdown")
        return
    try:
        uid = int(context.args[0])
    except ValueError:
        await update.message.reply_text("Invalid ID.")
        return
    add_owner(uid)
    await update.message.reply_text(f"✅ `{uid}` added.", parse_mode="Markdown")


async def cmd_removeowner(update, context):
    if not is_owner(update.effective_user.id):
        return
    if len(all_owners()) <= 1:
        await update.message.reply_text("❌ Cannot remove last owner.")
        return
    if not context.args:
        await update.message.reply_text("Usage: `/removeowner <id>`", parse_mode="Markdown")
        return
    try:
        uid = int(context.args[0])
    except ValueError:
        return
    remove_owner(uid)
    await update.message.reply_text(f"✅ `{uid}` removed.", parse_mode="Markdown")


async def cmd_react(update, context):
    if not is_owner(update.effective_user.id):
        return
    msg = update.effective_message
    if not msg.reply_to_message:
        await msg.reply_text("Reply + `/react <emoji>`", parse_mode="Markdown")
        return
    emoji = (context.args[0] if context.args else "👍").strip() or "👍"
    ok, info = await send_reactions(
        context.bot, update.effective_chat.id,
        msg.reply_to_message.message_id, [emoji]
    )
    await msg.reply_text(f"{'✅ ' + emoji if ok else '❌ ' + info[:150]}")


async def cmd_views(update, context):
    if not is_owner(update.effective_user.id):
        return
    msg = update.effective_message
    target = msg.reply_to_message or msg
    views = getattr(target, "views", None)
    if views is None:
        await msg.reply_text("Reply to a *channel post*.", parse_mode="Markdown")
        return
    fwd = getattr(target, "forward_count", None)
    lines = [f"👁 *Views:* {views}"]
    if fwd:
        lines.append(f"🔁 *Forwards:* {fwd}")
    await msg.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_stats(update, context):
    if not is_owner(update.effective_user.id):
        return
    chats = all_chats(True)
    total = sum(len(get_pool(c["chat_id"])) for c in chats)
    await update.message.reply_text(
        f"📊 Owners: *{owner_count()}*\nContacts: *{contact_count()}*\n"
        f"Chats: *{len(chats)}*\nEmojis: *{total}*",
        parse_mode="Markdown"
    )


# ============================================================================
# MESSAGE HANDLER
# ============================================================================
async def on_message(update, context):
    msg = update.effective_message
    user = update.effective_user
    if not msg or not user or user.is_bot:
        return
    if msg.text and msg.text.startswith("/"):
        return

    st = user_states.get(user.id)
    if st:
        action = st.get("action")

        # ---- EDIT WELCOME ----
        if action == "edit_welcome":
            new_text = (msg.text or "").strip()
            if not new_text:
                await msg.reply_text("❌ Empty. Try again.")
                return
            set_config("welcome_message", new_text)
            user_states.pop(user.id, None)
            await msg.reply_text(
                "✅ *Welcome updated!*\n\n"
                "*Preview:*\n"
                "─────────────\n"
                f"{new_text}\n"
                "─────────────\n\n"
                "*Users will see this on /start.*",
                parse_mode="Markdown"
            )
            return

        # ---- EDIT BUTTON ----
        if action == "edit_button":
            btn = (msg.text or "").strip()
            if not btn or len(btn) > 30:
                await msg.reply_text("❌ 1-30 characters. Try again.")
                return
            set_config("verify_button", btn)
            user_states.pop(user.id, None)
            await msg.reply_text(
                f"✅ Button updated to: `{btn}`",
                parse_mode="Markdown"
            )
            return

        # ---- EDIT TOKEN ----
        if action == "edit_token":
            new_token = (msg.text or "").strip()

            # Format check
            if not TOKEN_REGEX.match(new_token):
                await msg.reply_text(
                    "❌ *Invalid format.*\n\n"
                    "Expected: `123456789:ABCdef...`\n"
                    "Try again or send /cancel",
                    parse_mode="Markdown"
                )
                return  # keep state so they can retry

            # Verify via getMe
            await msg.reply_text("🔍 Verifying token with Telegram…")
            info = await verify_bot_token(new_token)

            if not info:
                await msg.reply_text(
                    "❌ *Token is invalid or revoked.*\n\n"
                    "Telegram rejected it. Reasons:\n"
                    "• Token was revoked\n"
                    "• Copy-paste error (missing characters)\n"
                    "• Wrong format\n\n"
                    "Try again or /cancel",
                    parse_mode="Markdown"
                )
                return  # keep state so they can retry

            # Save
            set_config("bot_token", new_token)
            user_states.pop(user.id, None)

            # Try to notify admins via NEW bot first (so we know it works)
            try:
                from telegram import Bot as TempBot
                temp = TempBot(token=new_token)
                async with temp:
                    for oid in all_owners():
                        try:
                            await temp.send_message(
                                oid,
                                f"🔑 *Bot token changed*\n\n"
                                f"New bot: @{info['username']}\n"
                                f"ID: `{info['id']}`\n"
                                f"Name: {info['name']}\n\n"
                                f"🔄 Restarting in 3 seconds…",
                                parse_mode="Markdown"
                            )
                        except Exception:
                            pass
            except Exception:
                pass

            await msg.reply_text(
                f"✅ *Token verified & saved!*\n\n"
                f"New bot: @{info['username']}\n"
                f"ID: `{info['id']}`\n\n"
                f"🔄 *Restarting in 3 seconds...*\n\n"
                f"⚠️ If this is a *different* bot, do `/start` on it\n"
                f"after it comes online.",
                parse_mode="Markdown"
            )
            asyncio.create_task(delayed_restart(3))
            return

        # ---- EMOJI ADD ----
        if action in ("add_emoji", "bulk_add"):
            cid = st["chat_id"]
            tokens = parse_emoji_tokens(msg.text or "")
            if not tokens:
                await msg.reply_text("❌ No valid emoji.")
                return
            added = skipped = invalid = 0
            for tok in tokens:
                if tok not in VALID_REACTIONS:
                    invalid += 1
                    continue
                if add_emoji(cid, tok):
                    added += 1
                else:
                    skipped += 1
            user_states.pop(user.id, None)
            parts = [f"✅ *{added}* added."]
            if skipped:
                parts.append(f"⚠️ *{skipped}* skipped.")
            if invalid:
                parts.append(f"❌ *{invalid}* invalid.")
            await msg.reply_text(" ".join(parts), parse_mode="Markdown")
            return

    # ---- Auto-react in groups ----
    chat = update.effective_chat
    if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return
    settings = get_chat(chat.id)
    if not settings:
        ensure_chat(chat.id, chat.title or "Group", chat.type, 0)
        settings = get_chat(chat.id)
    if not settings or not settings["is_active"] or not settings["auto_react"]:
        return
    pool = get_pool(chat.id)
    if not pool:
        return
    count = settings["reactions_count"] if "reactions_count" in settings.keys() and settings["reactions_count"] else 50
    ok, info = await send_reactions(context.bot, chat.id, msg.message_id, pool[:count])
    if not ok:
        logger.warning(f"React fail {chat.id}: {info}")


async def on_channel_post(update, context):
    msg = update.channel_post
    if not msg:
        return
    chat = msg.chat
    settings = get_chat(chat.id)
    if not settings:
        ensure_chat(chat.id, chat.title or "Channel", ChatType.CHANNEL, 0)
        settings = get_chat(chat.id)
    if not settings or not settings["is_active"] or not settings["auto_react"]:
        return
    pool = get_pool(chat.id)
    if not pool:
        return
    count = settings["reactions_count"] if "reactions_count" in settings.keys() and settings["reactions_count"] else 50
    ok, info = await send_reactions(context.bot, chat.id, msg.message_id, pool[:count])
    logger.info(f"Channel {chat.id}: {info if ok else 'FAIL: ' + info}")


async def on_my_chat_member(update, context):
    r = update.my_chat_member
    chat = r.chat
    status = r.new_chat_member.status
    actor = r.from_user
    if status in ("member", "administrator", "creator") and chat.type in (
        ChatType.GROUP, ChatType.SUPERGROUP, ChatType.CHANNEL
    ):
        ensure_chat(chat.id, chat.title or "Untitled", chat.type, actor.id)
        note = (
            f"✅ *Bot added*\n{chat.title}\n`{chat.id}`\n"
            f"By {actor.first_name} (`{actor.id}`)\n"
            f"50 emojis loaded. /admin"
        )
        for oid in all_owners():
            try:
                await context.bot.send_message(oid, note, parse_mode="Markdown")
            except Exception:
                pass
    elif status in ("left", "kicked") and chat.type in (
        ChatType.GROUP, ChatType.SUPERGROUP, ChatType.CHANNEL
    ):
        deactivate_chat(chat.id)
        for oid in all_owners():
            try:
                await context.bot.send_message(
                    oid, f"⚠️ Bot removed from *{chat.title}*", parse_mode="Markdown"
                )
            except Exception:
                pass


# ============================================================================
# POST-INIT
# ============================================================================
async def post_init(app):
    if not is_owner(ADMIN_ID):
        add_owner(ADMIN_ID)
    if not get_config("welcome_message"):
        set_config("welcome_message", DEFAULT_WELCOME)
    if not get_config("verify_button"):
        set_config("verify_button", DEFAULT_VERIFY_BUTTON)

    admin_commands = [
        BotCommand("start", "Start"),
        BotCommand("admin", "Admin panel"),
        BotCommand("settoken", "Change bot token"),
        BotCommand("editwelcome", "Edit welcome text"),
        BotCommand("contacts", "Phone numbers"),
        BotCommand("channels", "Channels"),
        BotCommand("react", "React to message"),
        BotCommand("views", "View counts"),
        BotCommand("stats", "Statistics"),
        BotCommand("seedpool", "Load 50 emojis"),
        BotCommand("addowner", "Add owner"),
        BotCommand("removeowner", "Remove owner"),
        BotCommand("cancel", "Cancel current action"),
    ]
    try:
        await app.bot.set_my_commands(
            admin_commands, scope=BotCommandScopeChat(chat_id=ADMIN_ID)
        )
    except Exception as e:
        logger.warning(f"Admin scope fail: {e}")

    try:
        await app.bot.set_my_commands([], scope=BotCommandScopeDefault())
    except Exception as e:
        logger.warning(f"Default scope fail: {e}")

    me = await app.bot.get_me()
    logger.info(f"Bot @{me.username} ready. Owner: {ADMIN_ID}")


# ============================================================================
# MAIN
# ============================================================================
def main():
    init_db()
    add_owner(ADMIN_ID)

    token = get_active_token()
    logger.info(f"Starting bot with token: {token[:12]}…")

    app = Application.builder().token(token).post_init(post_init).build()

    app.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))

    for c, f in [
        ("start", cmd_start),
        ("admin", cmd_admin),
        ("settoken", cmd_settoken),
        ("cancel", cmd_cancel),
        ("editwelcome", cmd_editwelcome),
        ("contacts", cmd_contacts),
        ("channels", cmd_channels),
        ("react", cmd_react),
        ("views", cmd_views),
        ("stats", cmd_stats),
        ("seedpool", cmd_seedpool),
        ("addowner", cmd_addowner),
        ("removeowner", cmd_removeowner),
    ]:
        app.add_handler(CommandHandler(c, f))

    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.ChatType.CHANNEL, on_channel_post))
    app.add_handler(
        MessageHandler(~filters.ChatType.CHANNEL & ~filters.COMMAND, on_message)
    )

    print("\n" + "=" * 64)
    print("  🤖 Bot running — Full Edition")
    print("=" * 64)
    print(f"  Owner: {ADMIN_ID}")
    print("  ADMIN: /admin → 🔑 Bot Token → change anytime")
    print("  Token auto-restarts bot. Bad tokens rejected.")
    print("=" * 64 + "\n")

    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
