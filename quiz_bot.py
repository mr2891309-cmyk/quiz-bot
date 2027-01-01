import os
import json
import sqlite3
import uuid
import threading
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

# ================= الإعدادات الأساسية =================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "9157370432:AAH84jVVM1J7oTIvkfc9WoTqYdlWaiV7l58")
# حط الـ ID بتاعك في Render باسم ADMIN_ID أو استبدل الرقم هنا
ADMIN_ID = int(os.environ.get("ADMIN_ID", "8842250039"))

bot = telebot.TeleBot(BOT_TOKEN)
DB_PATH = "bot_quizzes.db"

# ================= سيرفر Flask لإبقاء البوت شغال 24/7 على Render =================
app = Flask(__name__)

@app.route('/')
def home():
    return "Quiz Bot is running 24/7!", 200

def run_web_server():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

# ================= قاعدة البيانات (SQLite) =================
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS custom_quizzes (
            quiz_id TEXT PRIMARY KEY,
            creator_id INTEGER,
            title TEXT,
            questions_json TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            first_name TEXT,
            is_banned INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()

init_db()

# دوال مساعدة لإدارة المستخدمين والحظر
def register_user(user):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "INSERT OR IGNORE INTO users (user_id, first_name, is_banned) VALUES (?, ?, 0)",
        (user.id, user.first_name or "User")
    )
    conn.commit()
    conn.close()

def is_banned(user_id):
    if user_id == ADMIN_ID:
        return False
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT is_banned FROM users WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    return bool(row and row[0] == 1)

def check_access(message):
    """يسجل المستخدم ويرجع False لو محظور"""
    if message.from_user:
        register_user(message.from_user)
        if is_banned(message.from_user.id):
            if message.chat.type == 'private':
                bot.reply_to(message, "🚫 تم حظرك من استخدام هذا البوت.")
            return False
    return True

# تخزين مؤقت للمستخدمين اللي بيعملوا اختبارات دلوقتي
user_creating_quiz = {}

# ================= أوامر الأدمن (المتحكم في البوت) =================
@bot.message_handler(commands=['admin'])
def admin_panel(message):
    if message.from_user.id != ADMIN_ID:
        return
    text = (
        "🛠 **لوحة تحكم الأدمن**\n\n"
        "• `/stats` — عرض إحصائيات البوت\n"
        "• `/ban ايدي_المستخدم` — حظر مستخدم\n"
        "• `/unban ايدي_المستخدم` — فك حظر مستخدم\n"
        "• `/broadcast رسالتك` — إذاعة رسالة لكل المستخدمين"
    )
    bot.reply_to(message, text, parse_mode="Markdown")

@bot.message_handler(commands=['stats'])
def stats_cmd(message):
    if message.from_user.id != ADMIN_ID:
        return
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    total_users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    banned_users = c.execute("SELECT COUNT(*) FROM users WHERE is_banned = 1").fetchone()[0]
    total_quizzes = c.execute("SELECT COUNT(*) FROM custom_quizzes").fetchone()[0]
    conn.close()
    bot.reply_to(
        message,
        f"📊 **إحصائيات البوت:**\n\n"
        f"👥 إجمالي المستخدمين: **{total_users}**\n"
        f"🚫 المحظورين: **{banned_users}**\n"
        f"📝 إجمالي الاختبارات: **{total_quizzes}**",
        parse_mode="Markdown"
    )

@bot.message_handler(commands=['ban'])
def ban_cmd(message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        bot.reply_to(message, "اكتب ID المستخدم بعد الأمر، مثال:\n`/ban 123456789`", parse_mode="Markdown")
        return
    target_id = int(parts[1])
    if target_id == ADMIN_ID:
        bot.reply_to(message, "ما ينفعش تحظر نفسك!")
        return
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO users (user_id, first_name, is_banned) VALUES (?, 'User', 1)", (target_id,))
    c.execute("UPDATE users SET is_banned = 1 WHERE user_id = ?", (target_id,))
    conn.commit()
    conn.close()
    bot.reply_to(message, f"✅ تم حظر المستخدم `{target_id}` بنجاح.", parse_mode="Markdown")

@bot.message_handler(commands=['unban'])
def unban_cmd(message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        bot.reply_to(message, "اكتب ID المستخدم بعد الأمر، مثال:\n`/unban 123456789`", parse_mode="Markdown")
        return
    target_id = int(parts[1])
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("UPDATE users SET is_banned = 0 WHERE user_id = ?", (target_id,))
    conn.commit()
    conn.close()
    bot.reply_to(message, f"✅ تم فك الحظر عن المستخدم `{target_id}`.", parse_mode="Markdown")

@bot.message_handler(commands=['broadcast'])
def broadcast_cmd(message):
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 and not message.reply_to_message:
        bot.reply_to(message, "اكتب الرسالة بعد `/broadcast` أو اعمل reply على الرسالة اللي عايز تذيعها.", parse_mode="Markdown")
        return

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    users = c.execute("SELECT user_id FROM users WHERE is_banned = 0").fetchall()
    conn.close()

    sent = 0
    failed = 0
    for (uid,) in users:
        try:
            if message.reply_to_message:
                bot.copy_message(uid, message.chat.id, message.reply_to_message.message_id)
            else:
                bot.send_message(uid, parts[1])
            sent += 1
        except Exception:
            failed += 1

    bot.reply_to(
        message,
        f"📢 **تمت الإذاعة!**\n✅ وصلت لـ: **{sent}** مستخدم\n❌ فشل الإرسال لـ: **{failed}**",
        parse_mode="Markdown"
    )

# ================= أمر /start + فتح الاختبار من الرابط =================
@bot.message_handler(commands=['start'])
def send_welcome(message):
    if not check_access(message):
        return

    parts = message.text.split()
    if len(parts) > 1 and parts[1].startswith("quiz_"):
        quiz_id = parts[1].replace("quiz_", "")
        send_saved_quiz(message.chat.id, quiz_id)
        return

    bot_username = bot.get_me().username
    markup = InlineKeyboardMarkup()
    add_group_btn = InlineKeyboardButton(
        text="➕ أضف البوت لجروبك",
        url=f"https://t.me/{bot_username}?startgroup=true"
    )
    markup.add(add_group_btn)

    welcome_text = (
        "👋 **أهلاً بيك في بوت الاختبارات التفاعلية!**\n\n"
        "تقدر تعمل اختبارك الخاص وتشاركه مع أصحابك أو تشغله في أي جروب زي **Quiz Bot** بالظبط.\n\n"
        "📌 **الأوامر المتاحة:**\n"
        "• `/newquiz` — إنشاء اختبار جديد (في الخاص)\n"
        "• `/done` — حفظ الاختبار واستخراج رابط المشاركة\n"
        "• `/cancel` — إلغاء إنشاء الاختبار الحالي\n"
        "• `/play الكود` — تشغيل اختبار في الجروب أو الخاص\n"
        "• `/myquizzes` — عرض الاختبارات اللي عملتها وأكوادها"
    )
    bot.reply_to(message, welcome_text, parse_mode="Markdown", reply_markup=markup)

# ================= بدء إنشاء اختبار جديد (/newquiz) =================
@bot.message_handler(commands=['newquiz'])
def start_new_quiz(message):
    if not check_access(message):
        return
    if message.chat.type != 'private':
        bot.reply_to(
            message,
            "📩 عشان تنشئ اختبار جديد، كلمني في **الخاص** وابعتلي `/newquiz`.",
            parse_mode="Markdown"
        )
        return

    user_id = message.from_user.id
    user_creating_quiz[user_id] = {"step": "title", "title": "", "questions": []}
    bot.reply_to(
        message,
        "📝 **إنشاء اختبار جديد**\n\nأولاً: ابعتلي **عنوان الاختبار** (مثلاً: Anesthesia Bank).",
        parse_mode="Markdown"
    )

# ================= إلغاء الإنشاء (/cancel) =================
@bot.message_handler(commands=['cancel'])
def cancel_quiz(message):
    if not check_access(message):
        return
    user_id = message.from_user.id
    if user_id in user_creating_quiz:
        user_creating_quiz.pop(user_id)
        bot.reply_to(message, "✅ تم إلغاء إنشاء الاختبار الحالي.")
    else:
        bot.reply_to(message, "معندكش اختبار مفتوح حالياً عشان تلغيه.")

# ================= حفظ الاختبار واستخراج الرابط (/done) =================
@bot.message_handler(commands=['done'])
def finish_new_quiz(message):
    if not check_access(message):
        return
    user_id = message.from_user.id
    if user_id not in user_creating_quiz or not user_creating_quiz[user_id]["questions"]:
        bot.reply_to(
            message,
            "⚠️ معندكش اختبار مفتوح أو لسه ما ضفتش أي أسئلة!\nابعت `/newquiz` للبدء.",
            parse_mode="Markdown"
        )
        return

    quiz_data = user_creating_quiz.pop(user_id)
    quiz_id = str(uuid.uuid4())[:8]

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "INSERT INTO custom_quizzes (quiz_id, creator_id, title, questions_json) VALUES (?, ?, ?, ?)",
        (quiz_id, user_id, quiz_data["title"], json.dumps(quiz_data["questions"], ensure_ascii=False))
    )
    conn.commit()
    conn.close()

    bot_username = bot.get_me().username
    share_link = f"https://t.me/{bot_username}?start=quiz_{quiz_id}"
    total_q = len(quiz_data["questions"])

    bot.reply_to(
        message,
        f"✅ **تم حفظ الاختبار بنجاح!**\n\n"
        f"📌 العنوان: *{quiz_data['title']}*\n"
        f"🔢 عدد الأسئلة: *{total_q}*\n"
        f"🔑 الكود: `{quiz_id}`\n\n"
        f"▶️ **رابط بدء الاختبار أو مشاركته مع أصحابك:**\n{share_link}\n\n"
        f"👥 **لتشغيله في أي جروب:**\n`/play {quiz_id}`",
        parse_mode="Markdown"
    )

# ================= عرض اختبارات المستخدم (/myquizzes) =================
@bot.message_handler(commands=['myquizzes'])
def list_my_quizzes(message):
    if not check_access(message):
        return
    user_id = message.from_user.id
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT quiz_id, title, questions_json FROM custom_quizzes WHERE creator_id = ?", (user_id,))
    rows = c.fetchall()
    conn.close()

    if not rows:
        bot.reply_to(message, "لسه معملتش أي اختبارات. ابعت `/newquiz` وابدأ دلوقتي!", parse_mode="Markdown")
        return

    bot_username = bot.get_me().username
    text = "📚 **اختباراتك المحفوظة:**\n\n"
    for quiz_id, title, q_json in rows:
        count = len(json.loads(q_json))
        text += f"• *{title}* ({count} سؤال)\n"
        text += f"  الكود: `{quiz_id}` | التشغيل: `/play {quiz_id}`\n"
        text += f"  الرابط: https://t.me/{bot_username}?start=quiz_{quiz_id}\n\n"

    bot.reply_to(message, text, parse_mode="Markdown")

# ================= استقبال العنوان أو الأسئلة النصية =================
@bot.message_handler(
    func=lambda m: m.chat.type == 'private'
    and m.from_user.id in user_creating_quiz
    and m.content_type == 'text'
    and not m.text.startswith('/')
)
def handle_quiz_text(message):
    if not check_access(message):
        return
    user_id = message.from_user.id
    state = user_creating_quiz[user_id]

    if state["step"] == "title":
        state["title"] = message.text.strip()
        state["step"] = "questions"
        bot.reply_to(
            message,
            f"تمام! عنوان الاختبار: *{state['title']}*\n\n"
            "دلوقتي ابعتلي الأسئلة واحد ورا التاني بأي طريقة:\n"
            "1️⃣ **استفتاء كويز (Poll)** من علامة الدبوس 📎 (الأسهل والأسرع).\n"
            "2️⃣ **أو نص** بالصيغة دي:\n"
            "`السؤال؟ | خيار1 | خيار2 | خيار3 | خيار4 | رقم الصح (1-4)`\n\n"
            "ولما تخلص ابعت `/done` عشان تاخد رابط الاختبار!",
            parse_mode="Markdown"
        )
        return

    if state["step"] == "questions":
        parts = [p.strip() for p in message.text.split('|')]
        if len(parts) < 4:
            bot.reply_to(
                message,
                "⚠️ الصيغة مش مظبوطة.\nابعت السؤال كده:\n`السؤال | خيار1 | خيار2 | خيار3 | خيار4 | رقم الصح`\nأو ابعته كـ **Quiz Poll** من علامة الدبوس 📎.",
                parse_mode="Markdown"
            )
            return

        question_text = parts[0]
        correct_num = parts[-1]
        options = parts[1:-1]

        if not correct_num.isdigit() or not (1 <= int(correct_num) <= len(options)):
            bot.reply_to(message, f"⚠️ آخر جزء لازم يكون رقم الإجابة الصحيحة من 1 إلى {len(options)}.")
            return

        state["questions"].append({
            "question": question_text,
            "options": options,
            "correct_index": int(correct_num) - 1,
            "explanation": ""
        })
        count = len(state["questions"])
        bot.reply_to(
            message,
            f"✅ تم إضافة السؤال رقم **{count}**!\nابعت السؤال اللي بعده، أو ابعت `/done` لإنهاء الاختبار.",
            parse_mode="Markdown"
        )

# ================= استقبال الأسئلة كـ Poll جاهز =================
@bot.message_handler(
    content_types=['poll'],
    func=lambda m: m.chat.type == 'private' and m.from_user.id in user_creating_quiz
)
def handle_quiz_poll(message):
    if not check_access(message):
        return
    user_id = message.from_user.id
    state = user_creating_quiz[user_id]
    poll = message.poll

    if state["step"] == "title":
        bot.reply_to(message, "✍️ من فضلك ابعت **عنوان الاختبار** كنص الأول قبل ما تبعت الأسئلة.", parse_mode="Markdown")
        return

    if poll.type != 'quiz':
        bot.reply_to(message, "⚠️ لازم تختار نوع الاستفتاء **Quiz mode** (وضع الاختبار) وتحدد الإجابة الصح قبل ما تبعته.")
        return

    options = [opt.text for opt in poll.options]
    state["questions"].append({
        "question": poll.question,
        "options": options,
        "correct_index": poll.correct_option_id,
        "explanation": poll.explanation or ""
    })
    count = len(state["questions"])
    bot.reply_to(
        message,
        f"✅ تم إضافة السؤال رقم **{count}** من الاستفتاء!\nابعت اللي بعده أو `/done` للحفظ.",
        parse_mode="Markdown"
    )

# ================= دالة إرسال أي اختبار محفوظ =================
def send_saved_quiz(chat_id, quiz_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT title, questions_json FROM custom_quizzes WHERE quiz_id = ?", (quiz_id,))
    row = c.fetchone()
    conn.close()

    if not row:
        bot.send_message(chat_id, "❌ الاختبار ده مش موجود أو تم حذفه.")
        return

    title, q_json = row
    questions = json.loads(q_json)
    total = len(questions)

    bot.send_message(chat_id, f"🚀 **بدء اختبار:** *{title}*\nعدد الأسئلة: {total}", parse_mode="Markdown")

    for i, q in enumerate(questions, start=1):
        q_text = f"[{i}/{total}] {i}- {q['question']}"[:295]
        opts = [o[:95] for o in q['options']]
        bot.send_poll(
            chat_id=chat_id,
            question=q_text,
            options=opts,
            type='quiz',
            correct_option_id=int(q['correct_index']),
            is_anonymous=False,
            explanation=q.get('explanation', '')[:195]
        )

# ================= أمر تشغيل الاختبار (/play) =================
@bot.message_handler(commands=['play'])
def play_quiz_cmd(message):
    if not check_access(message):
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        bot.reply_to(message, "اكتب كود الاختبار بعد الأمر، مثال:\n`/play a1b2c3d4`", parse_mode="Markdown")
        return
    send_saved_quiz(message.chat.id, parts[1].strip())

# ================= تشغيل البوت + السيرفر =================
if __name__ == "__main__":
    threading.Thread(target=run_web_server, daemon=True).start()
    print("🤖 Quiz Bot is running...")
    bot.infinity_polling(skip_pending=TrueHERE
