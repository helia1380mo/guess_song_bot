# bot_guess_song.py
import logging
import random
from typing import Dict, Any, List

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# لیست آهنگ‌ها (عنوان و چند سرنخ). می‌تونی این لیست رو گسترش بدی.
SONGS = [
    {"title": "shape of you", "hints": ["آهنگِ اد شیرن", "شروع با حرف S", "سال انتشار: 2017"]},
    {"title": "bad guy", "hints": ["آهنگِ بیلی آیلیش", "دو کلمه‌ای", "شروع با حرف B"]},
    {"title": "blinding lights", "hints": ["آهنگِ the weeknd", "دو کلمه‌ای", "شروع با حرف B"]},
    {"title": "rolling in the deep", "hints": ["آهنگِ ادل", "سه کلمه‌ای", "سال: 2010s"]},
    {"title": "believe", "hints": ["آهنگِ جاستین بیبر نیست — کوتاه است", "شروع با حرف B", "تک‌کلمه‌ای"]},
    # اینجا می‌تونی آهنگ‌های دلخواهت رو اضافه کنی (عنوان را با حروف کوچک بنویس)
]

# وضعیت بازی به‌ازای هر چت: chat_id -> state
games: Dict[int, Dict[str, Any]] = {}

ROUND_TIMEOUT = 30  # ثانیه تا پایان دور


def pick_song():
    return random.choice(SONGS)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "سلام! 🎵\nبه بازی «حدس آهنگ» خوش اومدی.\n"
        "دستورها:\n"
        "/newgame - شروع بازی جدید\n"
        "/hint - گرفتن سرنخ بیشتر (هر بار یک سرنخ)\n"
        "/stopgame - متوقف کردن بازی\n"
        "/score - مشاهده امتیاز\n\n"
        "برای حدس، فقط اسم آهنگ رو تایپ کن."
    )


async def newgame(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id

    # اگر بازی در جریان است، آن را بازنشانی کن
    if chat_id in games and games[chat_id].get("active"):
        # کنسل کردن job قبلی (اگر وجود دارد)
        job = games[chat_id].get("job")
        if job:
            try:
                job.schedule_removal()
            except Exception:
                pass

    song = pick_song()
    games[chat_id] = {
        "active": True,
        "song": song,  # dict with title & hints
        "hints_used": 0,
        "attempts": 0,
        "max_attempts": 3,
        "score": games.get(chat_id, {}).get("score", 0),
        "job": None,
    }

    # schedule timeout job
    job = context.application.job_queue.run_once(
        timeout_round, when=ROUND_TIMEOUT, data={"chat_id": chat_id}
    )
    games[chat_id]["job"] = job

    first_hint = song["hints"][0] if song["hints"] else "هیچ سرنخی موجود نیست."
    await update.message.reply_text(
        f"دور جدید شروع شد! 🎧\nسرنخ اول: {first_hint}\n"
        f"برای سرنخ بیشتر دستور /hint رو بزن. وقت برای حدس: {ROUND_TIMEOUT} ثانیه."
    )


async def hint(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    state = games.get(chat_id)
    if not state or not state.get("active"):
        await update.message.reply_text("الان بازی‌ای در جریان نیست. با /newgame شروع کن.")
        return

    hints: List[str] = state["song"].get("hints", [])
    used = state["hints_used"] + 1
    if used <= len(hints):
        state["hints_used"] = used
        await update.message.reply_text(f"سرنخ {used}: {hints[used - 1]}")
    else:
        # اگر سرنخ‌ها تموم شد، می‌تونیم حرف اول عنوان رو بدیم یا بگیم دیگه سرنخ نیست
        title = state["song"]["title"]
        await update.message.reply_text(f"الان بیشتر سرنخ ندارم — حرف اول عنوان: {title[0].upper()}")


async def stopgame(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    state = games.get(chat_id)
    if not state or not state.get("active"):
        await update.message.reply_text("هیچ بازی فعالی وجود نداره.")
        return

    # کنسل job
    job = state.get("job")
    if job:
        try:
            job.schedule_removal()
        except Exception:
            pass

    state["active"] = False
    await update.message.reply_text(
        f"بازی متوقف شد. جواب صحیح: {state['song']['title']}\nامتیاز فعلی: {state.get('score',0)}"
    )


async def score(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    sc = games.get(chat_id, {}).get("score", 0)
    await update.message.reply_text(f"امتیاز شما: {sc}")


async def timeout_round(context: ContextTypes.DEFAULT_TYPE):
    # job callback on timeout
    job = context.job
    data = job.data or {}
    chat_id = data.get("chat_id")
    if chat_id is None:
        return

    state = games.get(chat_id)
    if not state or not state.get("active"):
        return

    state["active"] = False
    title = state["song"]["title"]
    try:
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"وقت تموم شد ⏰\nجواب صحیح: {title}\nبرای دور جدید /newgame رو بزن."
        )
    except Exception as e:
        logger.exception("Error sending timeout message: %s", e)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    text = update.message.text.strip().lower()
    state = games.get(chat_id)

    # اگر بازی فعال است، این پیام یه حدس حساب می‌شه
    if state and state.get("active"):
        title = state["song"]["title"].lower()
        state["attempts"] += 1

        # ساده‌ترین مقایسه: اگر متن حدس در عنوان باشد یا برابر باشد
        if text == title or text in title:
            # برد
            points = max(1, state["max_attempts"] - state["attempts"] + 1)
            state["score"] = state.get("score", 0) + points

            # cancel job
            job = state.get("job")
            if job:
                try:
                    job.schedule_removal()
                except Exception:
                    pass

            state["active"] = False
            await update.message.reply_text(
                f"تبریک! 🎉 درست حدس زدی — «{state['song']['title']}»\n"
                f"امتیاز این دور: {points}\nامتیاز کل: {state['score']}\nبرای بازی جدید /newgame"
            )
            return
        else:
            # اشتباه
            remaining = state["max_attempts"] - state["attempts"]
            if remaining > 0:
                await update.message.reply_text(
                    f"نه درست نیست. تلاش‌های باقی‌مانده: {remaining}.\nبرای سرنخ /hint"
                )
            else:
                # باخت دور
                job = state.get("job")
                if job:
                    try:
                        job.schedule_removal()
                    except Exception:
                        pass
                state["active"] = False
                await update.message.reply_text(
                    f"همه شانس‌ها تموم شد 😔\nجواب صحیح: {state['song']['title']}\n"
                    f"امتیاز کل: {state.get('score',0)}\nبرای بازی جدید /newgame"
                )
            return

    # اگر بازی فعال نیست، پیام عادی را نادیده می‌گیریم یا پیشنهادی می‌دهیم
    await update.message.reply_text("الان بازی‌ای در جریان نیست. برای شروع /newgame را بزن.")


def main():
    # توکن رو اینجا بذار
    TOKEN = "8095853301:AAHzVZo-07D7-sq7kYK3SpDo0fWm-E-pVd0"

    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("newgame", newgame))
    app.add_handler(CommandHandler("hint", hint))
    app.add_handler(CommandHandler("stopgame", stopgame))
    app.add_handler(CommandHandler("score", score))

    # همه پیام‌های متنی (غیر از کامند) رو به عنوان حدس دریافت می‌کنیم
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))

    logger.info("Bot is starting...")
    app.run_polling()


if __name__ == "__main__":
    main()
