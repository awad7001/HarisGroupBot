import os
import asyncio
import json
from datetime import datetime, timedelta
from typing import Dict, Any, List

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject
from aiogram.types import Message, ChatPermissions
from aiogram.client.default import DefaultBotProperties
from dotenv import load_dotenv

# تحميل التوكن من ملف .env
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("⚠️ الرجاء ضبط متغير البيئة BOT_TOKEN داخل ملف .env")

# ملاحظة: في aiogram 3.7+ نستخدم default=DefaultBotProperties(parse_mode="HTML")
bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher()

DATA_FILE = "data.json"

# -------- تخزين بسيط لإعدادات كل مجموعة --------
def load_data() -> Dict[str, Any]:
    if not os.path.exists(DATA_FILE):
        return {}
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_data(data: Dict[str, Any]) -> None:
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def chat_defaults() -> Dict[str, Any]:
    return {
        "welcome": "مرحبًا {name} في {title} 🌟",
        "banned_words": ["سبام", "نصب", "احتيال", "محفظة", "تحويل"],
        "warns": {}
    }

def get_chat_cfg(chat_id: int) -> Dict[str, Any]:
    data = load_data()
    key = str(chat_id)
    if key not in data:
        data[key] = chat_defaults()
        save_data(data)
    return data[key]

def update_chat_cfg(chat_id: int, cfg: Dict[str, Any]) -> None:
    data = load_data()
    data[str(chat_id)] = cfg
    save_data(data)

async def is_admin(chat_id: int, user_id: int) -> bool:
    member = await bot.get_chat_member(chat_id, user_id)
    return member.is_chat_admin()

# -------- أوامر الإدارة --------
@dp.message(Command("start"))
async def cmd_start(message: Message):
    if message.chat.type == "private":
        await message.answer(
            "أهلًا! أنا <b>حارس القروب</b> 🤖\n"
            "أضِفني كمشرف إلى مجموعتك ثم أرسل /help داخل المجموعة."
        )
    else:
        await message.reply("أنا هنا! أرسل /help لمعرفة الأوامر.")

@dp.message(Command("help"))
async def cmd_help(message: Message):
    await message.reply(
        "<b>الأوامر:</b>\n"
        "/setwelcome <نص> — تعيين ترحيب (مشرف)\n"
        "/banword <كلمة> — إضافة كلمة ممنوعة (مشرف)\n"
        "/unbanword <كلمة> — إزالة كلمة ممنوعة (مشرف)\n"
        "/listwords — عرض الكلمات الممنوعة\n"
    )

@dp.message(Command("setwelcome"))
async def cmd_setwelcome(message: Message, command: CommandObject):
    if not await is_admin(message.chat.id, message.from_user.id):
        return await message.reply("هذا الأمر للمشرفين فقط.")
    if not command.args:
        return await message.reply("اكتب: /setwelcome نص الترحيب")
    cfg = get_chat_cfg(message.chat.id)
    cfg["welcome"] = command.args
    update_chat_cfg(message.chat.id, cfg)
    await message.reply("✅ تم تعيين رسالة الترحيب.")

@dp.message(Command("banword"))
async def cmd_banword(message: Message, command: CommandObject):
    if not await is_admin(message.chat.id, message.from_user.id):
        return await message.reply("هذا الأمر للمشرفين فقط.")
    if not command.args:
        return await message.reply("اكتب: /banword كلمة")
    word = command.args.strip().lower()
    cfg = get_chat_cfg(message.chat.id)
    if word not in cfg["banned_words"]:
        cfg["banned_words"].append(word)
        update_chat_cfg(message.chat.id, cfg)
    await message.reply(f"✅ أُضيفت الكلمة: <code>{word}</code>")

@dp.message(Command("unbanword"))
async def cmd_unbanword(message: Message, command: CommandObject):
    if not await is_admin(message.chat.id, message.from_user.id):
        return await message.reply("هذا الأمر للمشرفين فقط.")
    if not command.args:
        return await message.reply("اكتب: /unbanword كلمة")
    word = command.args.strip().lower()
    cfg = get_chat_cfg(message.chat.id)
    if word in cfg["banned_words"]:
        cfg["banned_words"].remove(word)
        update_chat_cfg(message.chat.id, cfg)
        return await message.reply(f"✅ أزيلت الكلمة: <code>{word}</code>")
    await message.reply("لم أجد هذه الكلمة في القائمة.")

@dp.message(Command("listwords"))
async def cmd_listwords(message: Message):
    cfg = get_chat_cfg(message.chat.id)
    words = ", ".join(cfg["banned_words"]) if cfg["banned_words"] else "لا توجد كلمات ممنوعة."
    await message.reply(f"<b>الكلمات الممنوعة:</b> {words}")

# -------- فلتر تلقائي: حذف وتقييد عند الكلمات الممنوعة --------
AUTO_MUTE_MINUTES = 60  # اجعلها 0 لتعطيل التقييد التلقائي

@dp.message(F.text)
async def filter_bad_words(message: Message):
    text = (message.text or "").lower()
    cfg = get_chat_cfg(message.chat.id)
    to_delete: List[str] = cfg.get("banned_words", [])
    if any(w in text for w in to_delete):
        # لا نتدخل في رسائل المشرفين
        if await is_admin(message.chat.id, message.from_user.id):
            return
        # حذف الرسالة
        try:
            await message.delete()
        except Exception:
            pass
        # تقييد المرسل
        if AUTO_MUTE_MINUTES > 0:
            until = datetime.utcnow() + timedelta(minutes=AUTO_MUTE_MINUTES)
            perms = ChatPermissions(can_send_messages=False)
            try:
                await bot.restrict_chat_member(
                    message.chat.id,
                    message.from_user.id,
                    permissions=perms,
                    until_date=until
                )
                await bot.send_message(
                    message.chat.id,
                    f"🚫 تم حذف رسالة احتيالية وتقييد العضو لمدة {AUTO_MUTE_MINUTES} دقيقة."
                )
            except Exception:
                await bot.send_message(message.chat.id, "🚫 تم حذف رسالة احتيالية.")
        else:
            await bot.send_message(message.chat.id, "🚫 تم حذف رسالة احتيالية.")

# -------- تشغيل البوت --------
async def main():
    print("Bot is running...")
    await dp.start_polling(bot, allowed_updates=["message"])

if __name__ == "__main__":
    asyncio.run(main())
