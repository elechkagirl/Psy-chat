from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import sqlite3, os, requests, time
from telegram import Update, Bot

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
MAX_TOKEN = os.getenv("MAX_BOT_TOKEN", "")
MAX_USER_ID = os.getenv("MAX_USER_ID", "")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "change-me")

DB_PATH = "chat.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            direction TEXT NOT NULL,
            text TEXT NOT NULL,
            ts INTEGER NOT NULL
        )
    """)
    conn.commit()
    conn.close()

init_db()

def save_msg(session_id: str, direction: str, text: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT INTO messages (session_id, direction, text, ts) VALUES (?, ?, ?, ?)",
              (session_id, direction, text, int(time.time())))
    conn.commit()
    conn.close()

class ChatIn(BaseModel):
    session_id: str
    text: str

@app.post("/api/chat")
async def chat(inp: ChatIn):
    save_msg(inp.session_id, "user", inp.text)

    try:
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": f"[Сайт · {inp.session_id}]\n{inp.text}",
                "reply_markup": {
                    "force_reply": True,
                    "input_field_placeholder": "Ответить посетителю..."
                }
            },
            timeout=10
        )
    except Exception as e:
        print("TG error:", e)

    try:
        requests.post(
            f"https://platform-api2.max.ru/messages?user_id={MAX_USER_ID}",
            headers={
                "Authorization": f"Bearer {MAX_TOKEN}",
                "Content-Type": "application/json"
            },
            json={"text": f"[Сайт · {inp.session_id}]\n{inp.text}"},
            timeout=10
        )
    except Exception as e:
        print("MAX error:", e)

    return {"reply": "Спасибо, что написали. Я получила сообщение и отвечу в ближайшее время."}

@app.get("/api/chat/poll")
async def poll(session_id: str, since: int = 0):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, direction, text, ts FROM messages WHERE session_id=? AND id>? ORDER BY id",
              (session_id, since))
    rows = c.fetchall()
    conn.close()
    return {
        "messages": [{"id": r[0], "direction": r[1], "text": r[2], "ts": r[3]} for r in rows if r[1] == "bot"]
    }

@app.get("/admin", response_class=HTMLResponse)
async def admin_page(password: str = ""):
    if password != ADMIN_PASSWORD:
        return HTMLResponse(content="<h1>Доступ запрещён</h1>", status_code=403)
    with open("admin.html", "r", encoding="utf-8") as f:
        return f.read()

@app.get("/api/admin/sessions")
async def admin_sessions(password: str = ""):
    if password != ADMIN_PASSWORD:
        raise HTTPException(status_code=403)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT session_id, COUNT(*), MAX(ts)
        FROM messages
        GROUP BY session_id
        ORDER BY MAX(ts) DESC
    """)
    rows = c.fetchall()
    conn.close()
    return {"sessions": [{"session_id": r[0], "count": r[1], "last_ts": r[2]} for r in rows]}

@app.get("/api/admin/messages")
async def admin_messages(session_id: str, password: str = ""):
    if password != ADMIN_PASSWORD:
        raise HTTPException(status_code=403)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, direction, text, ts FROM messages WHERE session_id=? ORDER BY id", (session_id,))
    rows = c.fetchall()
    conn.close()
    return {"messages": [{"id": r[0], "direction": r[1], "text": r[2], "ts": r[3]} for r in rows]}

@app.post("/webhook/telegram")
async def telegram_webhook(request: Request):
    data = await request.json()
    update = Update.de_json(data, Bot(TELEGRAM_TOKEN))

    if update.message and update.message.text:
        text = update.message.text
        if update.message.reply_to_message:
            orig = update.message.reply_to_message.text or ""
            if "[Сайт · " in orig:
                sid = orig.split("[Сайт · ")[1].split("]")[0]
                save_msg(sid, "bot", text)

    return {"ok": True}

@app.get("/")
async def root():
    return {"status": "ok", "service": "psy-chat"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))