#!/usr/bin/env python3
import os, sqlite3, csv
from datetime import datetime, date
from functools import wraps
from flask import Flask, request, redirect, url_for, send_from_directory, flash, render_template_string, session
from werkzeug.utils import secure_filename
try:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from reportlab.lib.units import mm
    REPORTLAB_AVAILABLE = True
except Exception:
    REPORTLAB_AVAILABLE = False

APP = Flask(__name__)
APP.secret_key = os.environ.get("MOBICITY_SECRET", "mobicity-secret-change")
DB = os.environ.get("MOBICITY_DB_PATH", "mobicity.db")
UPLOAD_FOLDER = os.path.join("static","images")
INVOICE_FOLDER = os.path.join("static","invoices")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(INVOICE_FOLDER, exist_ok=True)
ALLOWED_EXT = {"png","jpg","jpeg","gif"}
APP.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
APP.config["INVOICE_FOLDER"] = INVOICE_FOLDER

ADMIN_USER = os.environ.get("MOBICITY_USER","admin")
ADMIN_PASS = os.environ.get("MOBICITY_PASS","mobicity@123")
CURRENCY = "LKR"

PHOTOCOPY_ITEMS = [
    {"code":"A4","name":"A4 Copy","sku":"A4_COPY","threshold":300,"default_price":5.0},
    {"code":"A3","name":"A3 Copy","sku":"A3_COPY","threshold":50,"default_price":10.0},
    {"code":"LG","name":"Legal Copy","sku":"LEGAL_COPY","threshold":50,"default_price":6.0},
]

def get_conn():
    conn = sqlite3.connect(DB, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_conn(); c = conn.cursor()
    c.execute(\"\"\"CREATE TABLE IF NOT EXISTS inventory (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        sku TEXT UNIQUE,
        qty INTEGER DEFAULT 0,
        cost_price REAL DEFAULT 0.0,
        sell_price REAL DEFAULT 0.0,
        image TEXT
    )\"\"\")
    c.execute(\"\"\"CREATE TABLE IF NOT EXISTS sales (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sale_date TEXT,
        product_id INTEGER,
        product_name TEXT,
        qty INTEGER,
        unit_price REAL,
        total REAL
    )\"\"\")
    c.execute(\"\"\"CREATE TABLE IF NOT EXISTS repairs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_date TEXT,
        customer_name TEXT,
        manufacturer TEXT,
        model TEXT,
        imei TEXT,
        fault TEXT,
        condition_status TEXT,
        notes TEXT
    )\"\"\")
    c.execute(\"\"\"CREATE TABLE IF NOT EXISTS invoices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_no TEXT,
        invoice_date TEXT,
        customer_name TEXT,
        total REAL
    )\"\"\")
    c.execute(\"\"\"CREATE TABLE IF NOT EXISTS invoice_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_id INTEGER,
        product_name TEXT,
        qty INTEGER,
        unit_price REAL,
        subtotal REAL
    )\"\"\")
    c.execute(\"\"\"CREATE TABLE IF NOT EXISTS expenses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        exp_date TEXT,
        category TEXT,
        amount REAL,
        notes TEXT
    )\"\"\")
    conn.commit()
    for p in PHOTOCOPY_ITEMS:
        row = c.execute(\"SELECT id FROM inventory WHERE sku = ?\", (p[\"sku\"],)).fetchone()
        if not row:
            c.execute(\"INSERT INTO inventory (name, sku, qty, sell_price) VALUES (?,?,?,?)\", (p[\"name\"], p[\"sku\"], 0, p[\"default_price\"])) 
    conn.commit(); conn.close()

def allowed_file(filename):
    return \".\" in filename and filename.rsplit(\".\",1)[1].lower() in ALLOWED_EXT

def save_image(file_storage):
    if not file_storage: return None
    filename = secure_filename(file_storage.filename)
    if filename == \"\" or not allowed_file(filename): return None
    base, ext = os.path.splitext(filename)
    ts = datetime.now().strftime(\"%Y%m%d%H%M%S\")
    filename = f\"{base}_{ts}{ext}\"
    path = os.path.join(APP.config[\"UPLOAD_FOLDER\"], filename)
    file_storage.save(path)
    return filename

def currency_fmt(x):
    try: return f\"{CURRENCY} {float(x):.2f}\"
    except: return x

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get(\"logged_in\"): return redirect(url_for(\"login\", next=request.path))
        return f(*args, **kwargs)
    return decorated

def generate_invoice_pdf(invoice_id, invoice_no, invoice_date, customer_name, items, total):
    if not REPORTLAB_AVAILABLE: return None
    filename = f\"inv_{invoice_id}.pdf\"
    path = os.path.join(APP.config[\"INVOICE_FOLDER\"], filename)
    c = canvas.Canvas(path, pagesize=A4)
    width, height = A4
    margin = 15 * mm
    x = margin; y = height - margin
    logo = os.path.join(APP.config[\"UPLOAD_FOLDER\"], \"Untitled-2.png\")
    if os.path.exists(logo):
        try: c.drawImage(logo, x, y-40, width=60, height=40, preserveAspectRatio=True)
        except: pass
    c.setFont(\"Helvetica-Bold\", 14); c.drawString(x+70, y-10, \"MOBICITY\")
    c.setFont(\"Helvetica\", 9); c.drawString(x+70, y-26, \"OPPOSITE SCHOOL, KALPITIYA ROAD, NURAICHCHOLAI\"); c.drawString(x+70, y-40, \"MOBILE NO. 0717977677\")
    c.setFont(\"Helvetica-Bold\", 10); c.drawRightString(width - margin, y-10, f\"Invoice: {invoice_no}\"); c.drawRightString(width - margin, y-26, f\"Date: {invoice_date}\")
    if customer_name: c.drawRightString(width - margin, y-42, f\"Customer: {customer_name}\")
    y -= 70
    c.setFont(\"Helvetica-Bold\", 10); c.drawString(x, y, \"Item\"); c.drawRightString(width - margin - 150, y, \"Qty\"); c.drawRightString(width - margin - 90, y, \"Unit\"); c.drawRightString(width - margin, y, \"Subtotal\")
    y -= 14; c.line(x, y, width - margin, y); y -= 10; c.setFont(\"Helvetica\", 10)
    for it in items:
        c.drawString(x, y, it[\"product_name\"]); c.drawRightString(width - margin - 150, y, str(it[\"qty\"])); c.drawRightString(width - margin - 90, y, f\"{it['unit_price']:.2f}\"); c.drawRightString(width - margin, y, f\"{it['subtotal']:.2f}\"); y -= 16
        if y < margin + 80: c.showPage(); y = height - margin
    y -= 8; c.line(x, y, width - margin, y); y -= 20; c.setFont(\"Helvetica-Bold\", 12); c.drawRightString(width - margin, y, f\"Total: {total:.2f}\")
    c.showPage(); c.save(); return path

BASE = \"\"\"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>MOBICITY</title><style>
:root{--blue:#0b74d1;--muted:#666} body{font-family:Arial,Helvetica,sans-serif;margin:12px;background:#f6f8fb;color:#222} .header{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap} .header h1{margin:0;font-size:1.2rem} .nav a{margin-left:6px;text-decoration:none;padding:6px 10px;background:var(--blue);color:#fff;border-radius:6px} .card{background:#fff;padding:12px;border-radius:8px;box-shadow:0 1px 3px rgba(0,0,0,.06);margin-top:12px} table{width:100%;border-collapse:collapse} th,td{padding:8px;border-bottom:1px solid #eee;text-align:left} img.thumb{height:48px;border-radius:6px} .form-row{display:flex;gap:8px;flex-wrap:wrap} input[type=text],input[type=number],select,textarea{padding:8px;border:1px solid #ddd;border-radius:6px;width:100%;box-sizing:border-box} label{font-weight:600} button{padding:8px 12px;border-radius:6px;border:0;background:var(--blue);color:#fff;cursor:pointer} .small{font-size:0.9em;color:var(--muted)} .flash{background:#fff3cd;padding:8px;border-left:4px solid #f0c36d;margin-bottom:10px} @media(max-width:720px){.form-row{flex-direction:column}} </style></head><body><div class='header'><h1>📱 MOBICITY</h1><div style='display:flex;gap:8px;align-items:center'><div class='small'>User: <strong>{{ user }}</strong></div><div class='nav'><a href='/'>Dashboard</a><a href='/inventory'>Inventory</a><a href='/billing'>Billing</a><a href='/billing_photocopy'>Photocopy</a><a href='/repairs'>Repairs</a><a href='/expenses'>Expenses</a><a href='/sales'>Sales</a><a href='/export'>Export</a><a href='/logout'>Logout</a></div></div></div>{% with messages = get_flashed_messages() %}{% if messages %}<div class='flash'>{{ messages[0] }}</div>{% endif %}{% endwith %} {{ body|safe }}</body></html>\"\"\"

@APP.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        u = request.form.get('username'); p = request.form.get('password')
        if u == ADMIN_USER and p == ADMIN_PASS:
            session['logged_in'] = True; session['user'] = u; flash('Logged in'); return redirect(request.args.get('next') or url_for('index'))
        flash('Invalid credentials')
    body = \"\"\"<div class='card' style='max-width:420px;margin:auto'><h3>Login</h3><form method='post'><label>Username</label><input name='username' required><label>Password</label><input name='password' type='password' required><div style='margin-top:8px'><button type='submit'>Login</button></div></form><p class='small'>Default: admin / mobicity@123</p></div>\"\"\"
    return render_template_string(BASE, body=body, user='Guest')

@APP.route('/logout')
def logout():
    session.clear(); flash('Logged out'); return redirect(url_for('login'))

@APP.route('/')
@login_required
def index():
    conn = get_conn(); c = conn.cursor()
    today = date.today().isoformat()
    total_today = c.execute(\"SELECT IFNULL(SUM(total),0) as s FROM sales WHERE sale_date=?\", (today,)).fetchone()['s']
    total_all = c.execute(\"SELECT IFNULL(SUM(total),0) as s FROM sales\").fetchone()['s']
    exp_ph = c.execute(\"SELECT IFNULL(SUM(amount),0) as s FROM expenses WHERE category='Photocopy'\").fetchone()['s']
    exp_ac = c.execute(\"SELECT IFNULL(SUM(amount),0) as s FROM expenses WHERE category='Accessories'\").fetchone()['s']
    sales_ph = c.execute(\"SELECT IFNULL(SUM(total),0) as s FROM sales WHERE product_name LIKE '%Copy%'\").fetchone()['s']
    sales_ac = total_all - sales_ph
    profit_ph = sales_ph - exp_ph; profit_ac = sales_ac - exp_ac
    low_list = []
    for p in PHOTOCOPY_ITEMS:
        row = c.execute(\"SELECT name,qty FROM inventory WHERE sku=?\", (p['sku'],)).fetchone()
        if row and row['qty'] <= p['threshold']:
            low_list.append(f\"{row['name']} - {row['qty']} pcs (threshold {p['threshold']})\")
    conn.close()
    low_html = ''
    if low_list:
        low_html = '<ul>' + ''.join(f'<li style=\"color:#b33\">{x}</li>' for x in low_list) + '</ul>'
    body = f\"\"\"<div class='card'><h3>Dashboard</h3><p class='small'>Today: <strong>{currency_fmt(total_today)}</strong> | All time: <strong>{currency_fmt(total_all)}</strong></p><p class='small'>Profit - Photocopy: <strong>{currency_fmt(profit_ph)}</strong> | Accessories: <strong>{currency_fmt(profit_ac)}</strong></p></div><div class='card'><h3>Low Stock</h3>{low_html if low_html else '<p class=small>No low stock items</p>'}</div>\"\"\"
    return render_template_string(BASE, body=body, user=session.get('user'))

if __name__ == '__main__':
    init_db()
    APP.run(debug=True, host='0.0.0.0', port=int(os.environ.get('PORT',5000)))
