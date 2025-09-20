# In telegram_bot.py
import logging
from telegram import Update
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, MessageHandler, filters
import psycopg2
import re
import os # Import os to read environment variables

# --- Get your secrets from Environment Variables (for deployment) ---
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
DATABASE_URL = os.environ.get("DATABASE_URL")

# Fallback for local testing (using config.py)
if not TELEGRAM_TOKEN or not DATABASE_URL:
    try:
        from configure import TELEGRAM_TOKEN, DATABASE_URL
    except ImportError:
        print("ERROR: Secrets not found. Please create config.py for local testing or set environment variables for deployment.")
        exit()

# --- Bot Memory (Session Handling) ---
user_sessions = {}

# --- Set up logging to see errors ---
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

# --- Bot Brain: Database Functions ---
def calculate_leave_hours(attended, total, min_percent=75):
    if not total or (attended / total * 100) < min_percent:
        return "You are already below the required attendance."
    max_total_hours = attended / (min_percent / 100)
    possible_absent_hours = int(max_total_hours - total)
    return f"{possible_absent_hours} more hour(s)"

def get_detailed_subject_attendance(student_id, subject_name):
    try:
        reg_number = student_id.strip().upper()
        connection = psycopg2.connect(DATABASE_URL)
        cursor = connection.cursor()
        cursor.execute("SELECT name, subject_name, subject_code, attended_hours, absent_hours, total_hours, total_attendance FROM attendance WHERE roll_no = %s AND subject_name ILIKE %s", (reg_number, f'%{subject_name}%'))
        record = cursor.fetchone()
        connection.close()
        
        if not record:
            return f"Sorry, I couldn't find a subject matching '{subject_name}' for Roll No: {reg_number}."

        name, sub_name, sub_code, attended, absent, total, percentage = record
        leave_info = calculate_leave_hours(attended, total)
        
        reply = (
            f"📊 Attendance Report for *{name} ({reg_number})*\n\n"
            f"Subject: *{sub_name} ({sub_code})*\n"
            f"-----------------------------------\n"
            f"  - Attended: *{attended}* hours\n"
            f"  - Absent: *{absent}* hours\n"
            f"  - Total Classes: *{total}* hours\n"
            f"  - Current Percentage: *{percentage}%*\n"
            f"-----------------------------------\n"
            f"📋 You can take leave for: *{leave_info}*"
        )
        return reply
    except Exception as e:
        logging.error(f"Database error in get_detailed_subject_attendance: {e}")
        return "An error occurred while fetching detailed data."

def get_all_subjects_attendance(student_id):
    try:
        reg_number = student_id.strip().upper()
        connection = psycopg2.connect(DATABASE_URL)
        cursor = connection.cursor()
        cursor.execute("SELECT subject_name, total_attendance FROM attendance WHERE roll_no = %s", (reg_number,))
        records = cursor.fetchall()
        connection.close()
        
        if not records: 
            return f"No data found for Roll No: {reg_number}. Please check the number and try again."
            
        reply_message = f"Hi {reg_number}! Here is your attendance summary:\n\n"
        for sub_name, percentage in records:
            status_emoji = "✅" if percentage >= 75 else "⚠️"
            reply_message += f"*{sub_name}*: {percentage}%\n"
        reply_message += "\nTo get a detailed report, ask: *attendance in [subject name]*. Type /logout to end session."
        return reply_message
    except Exception as e:
        logging.error(f"Database error in get_all_subjects_attendance: {e}")
        return "An error occurred while fetching your data."

# --- Bot Commands and Conversation Handlers ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_sessions.pop(update.effective_chat.id, None)
    welcome_message = "Hello Guys, Welcome to Maverick's ERP Chat Bot😉.\nHow can I help you? You can ask for your *attendance*."
    await context.bot.send_message(chat_id=update.effective_chat.id, text=welcome_message, parse_mode='Markdown')

async def logout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_sessions.pop(update.effective_chat.id, None)
    await context.bot.send_message(chat_id=update.effective_chat.id, text="You have been successfully logged out. Send /start to begin again.")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    incoming_msg = update.message.text
    command = incoming_msg.lower().strip()
    session = user_sessions.get(chat_id, {})
    
    reply = ""

    if session.get('state') == 'awaiting_reg_number':
        reg_no = incoming_msg.strip().upper()
        validation_reply = get_all_subjects_attendance(reg_no)
        
        if "No data found" in validation_reply:
            reply = validation_reply
            user_sessions.pop(chat_id, None)
        else:
            user_sessions[chat_id] = {'reg_no': reg_no}
            reply = f"Thank you! You are now logged in as *{reg_no}*.\n\n" + validation_reply
    
    elif session.get('reg_no'):
        logged_in_reg_no = session['reg_no']
        match = re.search(r'attendance in (.+)', command)
        if match:
            subject = match.group(1).strip()
            # THIS IS THE CORRECTED LINE:
            reply = get_detailed_subject_attendance(logged_in_reg_no, subject)
        elif 'attendance' in command:
            reply = get_all_subjects_attendance(logged_in_reg_no)
        else:
            reply = f"You are logged in as *{logged_in_reg_no}*. Ask for 'attendance' or type /logout."

    else:
        if 'attendance' in command:
            user_sessions[chat_id] = {'state': 'awaiting_reg_number'}
            reply = "Please enter your college Roll No."
        else:
            reply = "I'm not sure how to help with that. Please ask for your *attendance* to get started."

    await context.bot.send_message(chat_id=chat_id, text=reply, parse_mode='Markdown')

if __name__ == '__main__':
    application = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    
    start_handler = CommandHandler('start', start)
    logout_handler = CommandHandler('logout', logout)
    message_handler_instance = MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message)

    application.add_handler(start_handler)
    application.add_handler(logout_handler)
    application.add_handler(message_handler_instance)
    
    print("Bot is running... Press Ctrl+C to stop.")
    application.run_polling()