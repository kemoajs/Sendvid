import os
import time
import sqlite3
from contextlib import closing

import telebot
from telebot import types, apihelper
from requests.exceptions import ReadTimeout, ConnectionError

API_TOKEN = os.getenv("BOT_TOKEN", "6736019461:AAESFXwtcE8BKmcqi885hIuOi7WOtF367JE")

USE_PYTHONANYWHERE_PROXY = os.getenv("USE_PYTHONANYWHERE_PROXY", "1") == "1"
if USE_PYTHONANYWHERE_PROXY:
    apihelper.proxy = {
        "http": "http://proxy.server:3128",
        "https": "http://proxy.server:3128",
    }
    
bot = telebot.TeleBot(API_TOKEN, parse_mode=None, threaded=True, num_threads=4)
DB_PATH = os.getenv("BOT_DB_PATH", "bot_state.sqlite3")


def init_db():
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_state (
                user_id INTEGER PRIMARY KEY,
                total_duration INTEGER NOT NULL DEFAULT 0,
                total_size INTEGER NOT NULL DEFAULT 0,
                media_count INTEGER NOT NULL DEFAULT 0,
                updated_at INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.commit()


def get_initial_data():
    return {"total_duration": 0, "total_size": 0, "media_count": 0}


def is_audio_or_video_document(document):
    mime_type = (getattr(document, "mime_type", "") or "").lower()
    file_name = (getattr(document, "file_name", "") or "").lower()
    supported_ext = (
        ".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v",
        ".mp3", ".wav", ".m4a", ".ogg", ".opus", ".flac", ".aac", ".wma",
    )
    return mime_type.startswith("video/") or mime_type.startswith("audio/") or file_name.endswith(supported_ext)


def format_duration(total_seconds):
    total_seconds = int(total_seconds or 0)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60
    return f"{hours} ساعة و {minutes} دقيقة و {seconds} ثانية"


def format_size(size_bytes):
    size_mb = (int(size_bytes or 0)) / (1024 * 1024)
    if size_mb >= 1024:
        return f"{size_mb / 1024:.2f} GB"
    return f"{size_mb:.2f} MB"


def extract_media_info(message):
    content_type = message.content_type

    if content_type == "video":
        return {"obj": message.video, "kind": "فيديو", "file_name": "video.mp4"}
    if content_type == "video_note":
        return {"obj": message.video_note, "kind": "فيديو دائري", "file_name": "video_note.mp4"}
    if content_type == "audio":
        file_name = getattr(message.audio, "file_name", "audio.mp3") or "audio.mp3"
        return {"obj": message.audio, "kind": "ملف صوتي", "file_name": file_name}
    if content_type == "voice":
        return {"obj": message.voice, "kind": "ريكورد صوتي", "file_name": "voice.ogg"}
    if content_type == "document" and is_audio_or_video_document(message.document):
        file_name = getattr(message.document, "file_name", "document.bin") or "document.bin"
        mime_type = (getattr(message.document, "mime_type", "") or "").lower()
        kind = "ملف صوتي" if mime_type.startswith("audio/") or file_name.lower().endswith((".mp3", ".wav", ".m4a", ".ogg", ".opus", ".flac", ".aac")) else "ملف فيديو"
        return {"obj": message.document, "kind": kind, "file_name": file_name}

    return None


def get_user_data(user_id):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT total_duration, total_size, media_count FROM user_state WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row is None:
            return get_initial_data()
        return dict(row)


def add_media_data(user_id, duration, size):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            """
            INSERT INTO user_state (user_id, total_duration, total_size, media_count, updated_at)
            VALUES (?, ?, ?, 1, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                total_duration = total_duration + excluded.total_duration,
                total_size = total_size + excluded.total_size,
                media_count = media_count + 1,
                updated_at = excluded.updated_at
            """,
            (user_id, int(duration), int(size), int(time.time())),
        )
        conn.commit()


def reset_user_data(user_id):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute(
            """
            INSERT INTO user_state (user_id, total_duration, total_size, media_count, updated_at)
            VALUES (?, 0, 0, 0, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                total_duration = 0,
                total_size = 0,
                media_count = 0,
                updated_at = excluded.updated_at
            """,
            (user_id, int(time.time())),
        )
        conn.commit()


@bot.message_handler(commands=['start'])
def send_welcome(message):
    user_id = message.chat.id
    init_db()
    data = get_user_data(user_id)

    markup = types.InlineKeyboardMarkup()
    welcome_message = ""

    if data['media_count'] > 0:
        markup.add(types.InlineKeyboardButton("تأكيد وحساب المجموع ✅", callback_data="calculate"))
        markup.add(types.InlineKeyboardButton("تصفير البيانات 🗑️", callback_data="reset_data"))
        welcome_message = (
            f"👋 أهلاً بك مجدداً في بوت **حساب مدة وحجم الوسائط**!\n\n"
            f"✨ **مرحباً بعودتك!** لديك عملية سابقة لم تكتمل:\n"
            f"🎬 عدد الملفات: {data['media_count']}\n"
            f"⏱ المدة الكلية: {format_duration(data['total_duration'])}\n"
            f"📂 الحجم الكلي: {format_size(data['total_size'])}\n\n"
            f"يمكنك إرسال المزيد من الملفات لإضافتها، أو الضغط على أحد الأزرار أدناه للحساب أو تصفير العملية."
        )
    else:
        markup.add(types.InlineKeyboardButton("ابدأ الآن 🚀", callback_data="start_collecting"))
        welcome_message = (
            "أهلاً بك في بوت حساب مدة وحجم الوسائط! 👋\n\n"
            "يمكنني حساب الوقت الإجمالي وحجم الفيديوهات، الملفات الصوتية، والريكوردات التي ترسلها.\n"
            "فقط اضغط على زر **ابدأ الآن 🚀** لتبدأ، ثم أرسل لي ملفاتك!"        )

    bot.reply_to(
        message,
        welcome_message,
        reply_markup=markup,
        parse_mode="Markdown"
    )


@bot.callback_query_handler(func=lambda call: call.data == "start_collecting")
def start_collecting_callback(call):
    user_id = call.message.chat.id
    init_db()
    bot.edit_message_text("ممتاز! أرسل لي الفيديوهات، الملفات الصوتية، أو الريكوردات الآن واحدًا تلو الآخر. 🎬🎧", 
                          user_id, 
                          call.message.message_id,
                          parse_mode="Markdown")
    bot.answer_callback_query(call.id)


@bot.message_handler(content_types=["video", "video_note", "audio", "voice", "document"])
def handle_media(message):
    user_id = message.chat.id
    init_db()
    media = extract_media_info(message)

    if media is None:
        bot.reply_to(message, "عذراً، أرسل فيديو، ملف صوتي، ريكورد صوتي، أو ملف فيديو/صوت كـ document فقط.")
        return

    media_obj = media["obj"]
    duration = int(getattr(media_obj, "duration", 0) or 0)
    size = int(getattr(media_obj, "file_size", 0) or 0)

    add_media_data(user_id, duration, size)
    
    current_data = get_user_data(user_id)

    markup = types.InlineKeyboardMarkup()
    confirm_button = types.InlineKeyboardButton("تأكيد وحساب المجموع ✅", callback_data="calculate")
    markup.add(confirm_button)

    bot.reply_to(message,
                 f"✅ تم استلام {media['kind']} رقم ({current_data['media_count']})\n"
                 f"أرسل المزيد أو اضغط على الزر أدناه للحساب.",
                 reply_markup=markup)


@bot.callback_query_handler(func=lambda call: call.data == "reset_data")
def reset_data_callback(call):
    user_id = call.message.chat.id
    init_db()
    reset_user_data(user_id)
    bot.edit_message_text("🗑️ **تم تصفير بياناتك بنجاح!**\n\nيمكنك الآن البدء من جديد وإرسال الملفات. اضغط على زر \"ابدأ الآن\" لبدء عملية جديدة. 🚀", user_id, call.message.message_id, parse_mode="Markdown")
    bot.answer_callback_query(call.id)


@bot.callback_query_handler(func=lambda call: call.data == "calculate")
def calculate_results_callback(call):
    user_id = call.message.chat.id
    init_db()
    data = get_user_data(user_id)

    if data["media_count"] <= 0:
        bot.answer_callback_query(call.id, "لا توجد ملفات مسجلة للحساب.")
        return

    result = (
        f"📊 **النتيجة الإجمالية:**\n\n"
        f"🎬 عدد الملفات: `{data['media_count']}`\n"
        f"⏱ الوقت الكلي: `{format_duration(data['total_duration'])}`\n"
        f"📂 الحجم الكلي: `{format_size(data['total_size'])}`\n\n"
        f"**تم إنهاء العملية بنجاح!** يمكنك البدء في إرسال ملفات جديدة. 🚀"
    )

    bot.edit_message_text(result, user_id, call.message.message_id, parse_mode="Markdown")
    reset_user_data(user_id)
    bot.answer_callback_query(call.id)

init_db()
bot.remove_webhook()
print("البوت يعمل الآن...")
bot.infinity_polling()
      
