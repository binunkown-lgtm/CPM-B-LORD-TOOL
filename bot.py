#!/usr/bin/env python3
"""CPM_B LORD TOOL 👑 — single-file Telegram bot + web portal.

Environment variables:
  BOT_TOKEN       Required Telegram token from @BotFather
  WEB_APP_URL     Public HTTPS URL where this same process is reachable
  PORT            Hosting port (default 8080)
  ADMIN_USER_IDS  Telegram admin IDs (default includes 7922818779)
  ADMIN_USERNAME  Optional web-portal admin username (default: admin)
  ADMIN_PASSWORD Optional web-portal admin password; set a strong value
  SECRET_KEY      Strong random Flask session secret (recommended)
  DATABASE_PATH  SQLite path (default: data/cpm_b_lord.db)

Install dependencies on hosts that support package installation:
  pip install flask python-telegram-bot

This portal manages portal accounts and support requests. It does not log in to,
modify, or grant currency/items in Car Parking Multiplayer game accounts.
"""
import os, sqlite3, secrets, logging, threading
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from flask import Flask, request, redirect, url_for, session, render_template_string, flash
from werkzeug.security import generate_password_hash, check_password_hash
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from telegram.ext import Application, CommandHandler, ContextTypes

APP_NAME = "CPM_B LORD TOOL 👑"
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEB_APP_URL = os.getenv("WEB_APP_URL", "").strip()
PORT = int(os.getenv("PORT", "8080"))
ADMIN_IDS = {7922818779}
ADMIN_IDS.update(int(x) for x in os.getenv("ADMIN_USER_IDS", "").split(",") if x.strip().isdigit())
DB_PATH = Path(os.getenv("DATABASE_PATH", "data/cpm_b_lord.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("cpm_b_lord")

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

BASE_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#0d1420;color:#f4f7fb;font:16px system-ui,Arial,sans-serif}
main{max-width:760px;margin:auto;padding:22px 15px 45px}.card{background:#192638;border:1px solid #33465d;border-radius:18px;padding:20px;margin:14px 0}
h1,h2{margin-top:0}.brand{text-align:center;color:#f6c85f;font-size:25px;font-weight:850;letter-spacing:.4px}
p,.muted{color:#b9c7d8;line-height:1.5}a{color:#f6c85f}input,textarea,select{width:100%;padding:12px;margin:7px 0 14px;border:1px solid #52657a;border-radius:10px;background:#0e1928;color:#fff;font:inherit}
button,.btn{display:inline-block;background:#d6a83f;color:#151515;border:0;border-radius:10px;padding:12px 16px;font-weight:750;text-decoration:none;cursor:pointer;margin:4px 4px 4px 0}
.btn2{background:#29435e;color:#fff}.danger{background:#8e3944;color:#fff}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px}.tile{display:block;background:#22364d;border-radius:12px;padding:17px;text-align:center;color:#fff;text-decoration:none;font-weight:700}
.notice{padding:11px;border-radius:9px;background:#273d50;margin:10px 0}.error{background:#512b36}.small{font-size:13px;color:#9fb0c3}table{width:100%;border-collapse:collapse;display:block;overflow-x:auto}td,th{padding:9px;border-bottom:1px solid #40536a;text-align:left;white-space:nowrap}
"""
PAGE = """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='theme-color' content='#0d1420'><title>{{title}}</title><style>"""+BASE_STYLE+"""</style><script src='https://telegram.org/js/telegram-web-app.js'></script></head><body><main><div class='brand'>👑 CPM_B LORD TOOL 👑</div>{% with messages=get_flashed_messages(with_categories=true) %}{% for cat,msg in messages %}<div class='notice {{cat}}'>{{msg}}</div>{% endfor %}{% endwith %}{{body|safe}}<p class='small' style='text-align:center'>CPM_B LORD TOOL · Portal support only · Never share your game password.</p></main><script>if(window.Telegram&&Telegram.WebApp){Telegram.WebApp.ready();Telegram.WebApp.expand();}</script></body></html>"""

def db():
    c=sqlite3.connect(DB_PATH,timeout=30); c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON"); return c

def init_db():
    with db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,game TEXT NOT NULL,category TEXT NOT NULL,details TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'Received',created_at TEXT NOT NULL,FOREIGN KEY(user_id) REFERENCES users(id));
        ''')
        au=os.getenv('ADMIN_USERNAME','@cpm_blord_bin').strip().lower(); ap=os.getenv('ADMIN_PASSWORD','@hamdzs08').strip()
        if ap:
            row=c.execute('SELECT id FROM users WHERE username=?',(au,)).fetchone()
            if row: c.execute('UPDATE users SET password_hash=? WHERE username=?',(generate_password_hash(ap),au))
            else: c.execute('INSERT INTO users(username,password_hash,created_at) VALUES(?,?,?)',(au,generate_password_hash(ap),stamp()))

def stamp(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def csrf():
    if 'csrf' not in session: session['csrf']=secrets.token_urlsafe(24)
    return session['csrf']
def valid_csrf(): return secrets.compare_digest(str(request.form.get('csrf','')),str(session.get('csrf','x')))
def page(title,body): return render_template_string(PAGE,title=title,body=body)
def logged_in(): return bool(session.get('user_id'))
def admin_user(): return bool(session.get('is_admin'))
def login_required(fn):
    @wraps(fn)
    def wrap(*a,**kw):
        if not logged_in(): return redirect(url_for('login'))
        return fn(*a,**kw)
    return wrap

def csrf_input(): return f"<input type='hidden' name='csrf' value='{csrf()}'>"

@app.get('/')
def home():
    if logged_in(): return redirect(url_for('dashboard'))
    body="""<section class='card'><h1>Welcome!</h1><p>Start here. Create your CPM_B LORD TOOL portal account or sign in.</p><div class='grid'><a class='tile' href='/register'>📝 USER REGISTRATION</a><a class='tile' href='/login'>🔐 USER LOGIN</a><a class='tile' href='/new-request?game=CPM%201'>🚘 CPM 1 SUPPORT</a><a class='tile' href='/new-request?game=CPM%202'>🚘 CPM 2 SUPPORT</a></div></section><section class='card'><h2>How to use this website</h2><ol><li>Tap <b>USER REGISTRATION</b> and create your portal username and password.</li><li>Log in with <b>USER LOGIN</b>.</li><li>Choose <b>CPM 1 SUPPORT</b> or <b>CPM 2 SUPPORT</b>.</li><li>Describe the account help you need and submit the request.</li><li>Return to your dashboard to check the request status.</li></ol><p class='notice'>Important: This website creates an account for this support portal only. It cannot create or register a real Car Parking Multiplayer game account, add cars, money, gold, or items, or change game data. Those actions require an official game/publisher service or authorized API. Never enter your game password here.</p></section><section class='card'><h2>Account security</h2><p>Portal passwords are stored as secure password hashes in the SQLite database, not as readable passwords.</p><a class='btn btn2' href='/security'>🔒 Database &amp; Security</a></section>"""
    return page(APP_NAME,body)

@app.route('/register',methods=['GET','POST'])
def register():
    if request.method=='POST':
        if not valid_csrf(): return page('Register',"<div class='notice error'>Security check failed. Refresh and try again.</div>")
        username=request.form.get('username','').strip().lower(); password=request.form.get('password','')
        if len(username)<3 or len(username)>32 or not username.replace('_','').isalnum() or len(password)<8:
            flash('Use a username of 3–32 letters/numbers/underscores and a password of at least 8 characters.','error')
        else:
            try:
                with db() as c: c.execute('INSERT INTO users(username,password_hash,created_at) VALUES(?,?,?)',(username,generate_password_hash(password),stamp()))
                flash('Account created. You can now log in.','success'); return redirect(url_for('login'))
            except sqlite3.IntegrityError: flash('That username is already taken.','error')
    body=f"<section class='card'><h2>Create your account</h2><form method='post'>{csrf_input()}<label>Username</label><input name='username' minlength='3' maxlength='32' required><label>Password (minimum 8 characters)</label><input type='password' name='password' minlength='8' required><button>Create Account</button></form><a href='/login'>Already registered? Login</a></section>"
    return page('Register',body)

@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        if not valid_csrf(): return page('Login',"<div class='notice error'>Security check failed. Refresh and try again.</div>")
        username=request.form.get('username','').strip().lower(); password=request.form.get('password','')
        with db() as c: user=c.execute('SELECT * FROM users WHERE username=?',(username,)).fetchone()
        if user and check_password_hash(user['password_hash'],password):
            session.clear(); session['user_id']=user['id']; session['username']=user['username']; session['is_admin']=(username==os.getenv('ADMIN_USERNAME','@cpm_blord_bin').strip().lower() and bool(os.getenv('ADMIN_PASSWORD','@hamdzs08'))); csrf(); return redirect(url_for('dashboard'))
        flash('Incorrect username or password.','error')
    body=f"<section class='card'><h2>Login</h2><form method='post'>{csrf_input()}<label>Username</label><input name='username' required><label>Password</label><input type='password' name='password' required><button>Login</button></form><a href='/register'>Create an account</a></section>"
    return page('Login',body)

@app.get('/dashboard')
@login_required
def dashboard():
    with db() as c: rows=c.execute('SELECT id,game,category,status,created_at FROM requests WHERE user_id=? ORDER BY id DESC LIMIT 20',(session['user_id'],)).fetchall()
    items=''.join(f"<tr><td>#{r['id']}</td><td>{r['game']}</td><td>{r['category']}</td><td>{r['status']}</td><td>{r['created_at'][:10]}</td></tr>" for r in rows) or "<tr><td colspan='5'>No requests yet.</td></tr>"
    admin_link="<a class='btn btn2' href='/admin'>Admin dashboard</a>" if admin_user() else ''
    body=f"<section class='card'><h2>Hello, {session['username']}!</h2><p>Choose a game and submit a support request.</p><a class='btn' href='/new-request?game=CPM%201'>🚘 CPM 1 Request</a><a class='btn' href='/new-request?game=CPM%202'>🚘 CPM 2 Request</a><a class='btn btn2' href='/security'>🔒 Account Security</a><a class='btn btn2' href='/logout'>Logout</a>{admin_link}</section><section class='card'><h2>Your requests</h2><table><tr><th>ID</th><th>Game</th><th>Category</th><th>Status</th><th>Date</th></tr>{items}</table></section>"
    return page('Dashboard',body)

@app.route('/new-request',methods=['GET','POST'])
@login_required
def new_request():
    if request.method=='GET' and request.args.get('game') in ('CPM 1','CPM 2'):
        pass
    if request.method=='POST':
        if not valid_csrf(): return page('New Request',"<div class='notice error'>Security check failed.</div>")
        game=request.form.get('game',''); category=request.form.get('category','').strip(); details=request.form.get('details','').strip()
        if game not in ('CPM 1','CPM 2') or not category or len(details)<5 or len(details)>1000: flash('Please complete all fields. Details must be 5–1000 characters.','error')
        else:
            with db() as c: c.execute('INSERT INTO requests(user_id,game,category,details,created_at) VALUES(?,?,?,?,?)',(session['user_id'],game,category,details,stamp()))
            flash('Your support request has been submitted.','success'); return redirect(url_for('dashboard'))
    body=f"<section class='card'><h2>New support request</h2><form method='post'>{csrf_input()}<label>Game</label><select name='game'><option {'selected' if request.args.get('game')=='CPM 1' else ''}>CPM 1</option><option {'selected' if request.args.get('game')=='CPM 2' else ''}>CPM 2</option></select><label>Request category</label><select name='category'><option>Account help</option><option>Profile help</option><option>Car / item question</option><option>Technical issue</option><option>Other</option></select><label>Describe what you need</label><textarea name='details' rows='5' maxlength='1000' required></textarea><p class='small'>Do not enter your game password or other login secrets.</p><button>Submit Request</button></form><a href='/dashboard'>Back to dashboard</a></section>"
    return page('New Request',body)

@app.get('/security')
@login_required
def security_page():
    body="""<section class='card'><h2>🔒 Database &amp; Password Protection</h2><p>Your portal account information and support requests are stored in the SQLite database used by this hosting service.</p><ul><li>Passwords are saved as one-way password hashes.</li><li>Login forms and request forms use session-based CSRF protection.</li><li>Only the signed-in user can see their own requests.</li><li>Only the portal administrator can open the admin dashboard and update request statuses.</li></ul><p class='notice'>The hosting platform must keep the database folder persistent. If its storage is temporary, user accounts and requests may be lost when the app restarts or redeploys.</p><a class='btn' href='/dashboard'>Back to dashboard</a></section>"""
    return page('Database & Security',body)

@app.get('/admin')
@login_required
def admin():
    if not admin_user(): return page('Admin',"<div class='notice error'>Admin access is not configured for this portal account.</div>")
    with db() as c:
        users=c.execute('SELECT id,username,created_at FROM users ORDER BY id DESC LIMIT 50').fetchall()
        reqs=c.execute('SELECT r.id,u.username,r.game,r.category,r.details,r.status,r.created_at FROM requests r JOIN users u ON u.id=r.user_id ORDER BY r.id DESC LIMIT 100').fetchall()
    ut=''.join(f"<tr><td>{u['id']}</td><td>{u['username']}</td><td>{u['created_at'][:10]}</td></tr>" for u in users) or '<tr><td colspan=3>No users</td></tr>'
    rt=''.join(f"<tr><td>#{r['id']}<br>{r['username']}</td><td>{r['game']}<br>{r['category']}</td><td>{r['details']}</td><td>{r['status']}<form method='post' action='/admin/status'>{csrf_input()}<input type='hidden' name='request_id' value='{r['id']}'><select name='status'><option>Received</option><option>In progress</option><option>Completed</option><option>Declined</option></select><button>Update</button></form></td></tr>" for r in reqs) or '<tr><td colspan=4>No requests</td></tr>'
    return page('Admin',f"<section class='card'><h2>Admin dashboard</h2><a class='btn btn2' href='/dashboard'>User dashboard</a><h3>Registered users</h3><table><tr><th>ID</th><th>Username</th><th>Joined</th></tr>{ut}</table></section><section class='card'><h3>Support requests</h3><table><tr><th>User</th><th>Game / Category</th><th>Details</th><th>Status</th></tr>{rt}</table></section>")

@app.post('/admin/status')
@login_required
def admin_status():
    if not admin_user(): return ('Forbidden',403)
    if not valid_csrf(): return ('Security check failed',400)
    rid=request.form.get('request_id',''); status=request.form.get('status','')
    if status not in ('Received','In progress','Completed','Declined'): return ('Invalid status',400)
    with db() as c: c.execute('UPDATE requests SET status=? WHERE id=?',(status,rid))
    flash('Request status updated.','success'); return redirect(url_for('admin'))

@app.get('/logout')
def logout(): session.clear(); return redirect(url_for('home'))

# Telegram commands
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows=[]
    if WEB_APP_URL.startswith('https://'):
        rows.append([InlineKeyboardButton('🌐 OPEN WEBSITE',web_app=WebAppInfo(url=WEB_APP_URL))])
        rows.append([InlineKeyboardButton('📝 USER REGISTRATION',url=WEB_APP_URL.rstrip('/')+'/register'), InlineKeyboardButton('🔐 USER LOGIN',url=WEB_APP_URL.rstrip('/')+'/login')])
        rows.append([InlineKeyboardButton('🚘 CPM 1 SUPPORT',url=WEB_APP_URL.rstrip('/')+'/login'), InlineKeyboardButton('🚘 CPM 2 SUPPORT',url=WEB_APP_URL.rstrip('/')+'/login')])
        rows.append([InlineKeyboardButton('👤 USER DASHBOARD',url=WEB_APP_URL.rstrip('/')+'/login')])
        rows.append([InlineKeyboardButton('👑 ADMIN LOGIN',url=WEB_APP_URL.rstrip('/')+'/login')])
        rows.append([InlineKeyboardButton('🔒 DATABASE & PASSWORD SECURITY',url=WEB_APP_URL.rstrip('/')+'/login')])
    kb=InlineKeyboardMarkup(rows) if rows else None
    message='👑 Welcome to CPM_B LORD TOOL!\n\nUse the buttons below to open the website, register, or log in.'
    if not WEB_APP_URL.startswith('https://'):
        message+='\n\nWebsite buttons are not active yet. The host must provide a public HTTPS URL; set it as WEB_APP_URL.'
    message+='\n\nThis portal handles CPM 1 / CPM 2 support requests. It cannot create actual game accounts or add in-game items without an official authorized game API. Never share your game password.'
    await update.effective_message.reply_text(message,reply_markup=kb)
async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text('Commands:\n/start — open the tool\n/help — show help\n/status — check bot status\n/admin — show bot admin info (authorized admins only).')
async def status_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text('✅ CPM_B LORD TOOL bot is running.')
async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.effective_message.reply_text('⛔ Admin access only.'); return
    with db() as c:
        users=c.execute('SELECT COUNT(*) FROM users').fetchone()[0]; reqs=c.execute('SELECT COUNT(*) FROM requests').fetchone()[0]
    await update.effective_message.reply_text(f'👑 CPM_B LORD TOOL Admin\nPortal users: {users}\nSupport requests: {reqs}\nWeb portal admin login must be configured with ADMIN_USERNAME and ADMIN_PASSWORD.')

def run_web():
    app.run(host='0.0.0.0',port=PORT,debug=False,use_reloader=False)

def main():
    init_db()
    threading.Thread(target=run_web,daemon=True).start()
    if not BOT_TOKEN:
        log.warning('BOT_TOKEN is empty. Web portal is running, but Telegram bot polling is disabled.')
        threading.Event().wait()
        return
    bot=Application.builder().token(BOT_TOKEN).build()
    bot.add_handler(CommandHandler('start',start)); bot.add_handler(CommandHandler('help',help_cmd)); bot.add_handler(CommandHandler('status',status_cmd)); bot.add_handler(CommandHandler('admin',admin_cmd))
    log.info('Starting Telegram polling and web portal on port %s',PORT)
    bot.run_polling(drop_pending_updates=True)

if __name__=='__main__': main()
