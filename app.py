import os
import sqlite3
import secrets
import hashlib
import smtplib
from email.message import EmailMessage
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "uniswap.db")
app = Flask(__name__)
app.secret_key = os.environ.get("UNISWAP_SECRET_KEY", "change-this-development-secret-before-deployment")
app.config["MAX_CONTENT_LENGTH"] = 3 * 1024 * 1024

OTP_TTL_MINUTES = 5
RESEND_WAIT_SECONDS = 60
ALLOWED_DOMAIN = "@maju.edu.pk"
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            university_id TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            verified INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS otps (
            email TEXT PRIMARY KEY COLLATE NOCASE,
            code_hash TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            last_sent_at TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS listings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            exchange_type TEXT NOT NULL,
            price INTEGER NOT NULL DEFAULT 0,
            condition TEXT NOT NULL,
            description TEXT,
            image_filename TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )""")

def utcnow():
    return datetime.now(timezone.utc)

def hash_otp(code):
    return hashlib.sha256((code + app.secret_key).encode()).hexdigest()

def send_otp_email(to_email, code):
    host = os.environ.get("SMTP_HOST")
    username = os.environ.get("SMTP_USERNAME")
    password = os.environ.get("SMTP_PASSWORD")
    port = int(os.environ.get("SMTP_PORT", "587"))
    sender = os.environ.get("SMTP_FROM", username or "")
    if not (host and username and password and sender):
        # Development/demo mode: OTP is printed in the terminal, not sent by email.
        print(f"\n[UNISWAP DEMO OTP] {to_email}: {code} (valid for {OTP_TTL_MINUTES} minutes)\n")
        return False

    message = EmailMessage()
    message["Subject"] = "Your UniSwap verification code"
    message["From"] = sender
    message["To"] = to_email
    message.set_content(
        f"Your UniSwap verification code is {code}.\n"
        f"It expires in {OTP_TTL_MINUTES} minutes.\n"
        "If you did not request this code, you can ignore this email."
    )
    with smtplib.SMTP(host, port, timeout=15) as server:
        server.starttls()
        server.login(username, password)
        server.send_message(message)
    return True

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped

@app.route("/")
def index():
    with db() as conn:
        rows = conn.execute("""SELECT listings.*, users.full_name AS seller
            FROM listings JOIN users ON users.id=listings.user_id
            ORDER BY listings.created_at DESC""").fetchall()
    return render_template("index.html", listings=rows, user_name=session.get("full_name"))

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        university_id = request.form.get("university_id", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not full_name or not university_id or not email or not password:
            flash("Please complete every field.", "error")
            return redirect(url_for("signup"))
        if not email.endswith(ALLOWED_DOMAIN):
            flash("Use your MAJU email address ending in @maju.edu.pk.", "error")
            return redirect(url_for("signup"))
        if len(password) < 8:
            flash("Choose a password with at least 8 characters.", "error")
            return redirect(url_for("signup"))
        code = f"{secrets.randbelow(1000000):06d}"
        now = utcnow()
        with db() as conn:
            existing = conn.execute("SELECT id FROM users WHERE email=? OR university_id=?", (email, university_id)).fetchone()
            if existing:
                flash("An account with this email or university ID already exists.", "error")
                return redirect(url_for("signup"))
            previous = conn.execute("SELECT last_sent_at FROM otps WHERE email=?", (email,)).fetchone()
            if previous:
                last = datetime.fromisoformat(previous["last_sent_at"])
                if (now - last).total_seconds() < RESEND_WAIT_SECONDS:
                    flash("Please wait before requesting another code.", "error")
                    return redirect(url_for("signup"))
            conn.execute("""INSERT OR REPLACE INTO otps(email, code_hash, expires_at, last_sent_at)
                VALUES(?,?,?,?)""", (email, hash_otp(code), (now + timedelta(minutes=OTP_TTL_MINUTES)).isoformat(), now.isoformat()))
            conn.execute("""INSERT OR REPLACE INTO users(full_name, university_id, email, password_hash, verified, created_at)
                VALUES(?,?,?,?,0,?)""", (full_name, university_id, email, generate_password_hash(password), now.isoformat()))
        try:
            sent = send_otp_email(email, code)
        except Exception as exc:
            app.logger.exception("Could not send OTP email")
            flash("Email sending failed. Check SMTP settings and try again.", "error")
            return redirect(url_for("signup"))
        session["pending_email"] = email
        flash("Verification code sent to your MAJU email." if sent else "Demo mode: verification code printed in the terminal.", "success")
        return redirect(url_for("verify"))
    return render_template("auth.html", mode="signup")

@app.route("/verify", methods=["GET", "POST"])
def verify():
    email = session.get("pending_email")
    if not email:
        return redirect(url_for("signup"))
    if request.method == "POST":
        code = request.form.get("code", "").strip()
        with db() as conn:
            record = conn.execute("SELECT * FROM otps WHERE email=?", (email,)).fetchone()
            if not record:
                flash("No active verification code. Please register again.", "error")
                return redirect(url_for("signup"))
            expires = datetime.fromisoformat(record["expires_at"])
            if utcnow() > expires:
                conn.execute("DELETE FROM otps WHERE email=?", (email,))
                flash("That code has expired. Please register again.", "error")
                return redirect(url_for("signup"))
            if not secrets.compare_digest(hash_otp(code), record["code_hash"]):
                flash("Incorrect verification code.", "error")
                return redirect(url_for("verify"))
            conn.execute("UPDATE users SET verified=1 WHERE email=?", (email,))
            conn.execute("DELETE FROM otps WHERE email=?", (email,))
        session.pop("pending_email", None)
        flash("Email verified. You can now log in.", "success")
        return redirect(url_for("login"))
    return render_template("verify.html", email=email)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with db() as conn:
            user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if not user or not check_password_hash(user["password_hash"], password):
            flash("Email or password is incorrect.", "error")
        elif not user["verified"]:
            session["pending_email"] = email
            flash("Please verify your email before logging in.", "error")
            return redirect(url_for("verify"))
        else:
            session.clear()
            session["user_id"] = user["id"]
            session["full_name"] = user["full_name"]
            flash("Welcome to UniSwap.", "success")
            return redirect(url_for("index"))
    return render_template("auth.html", mode="login")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))

@app.route("/listing", methods=["POST"])
@login_required
def create_listing():
    title = request.form.get("title", "").strip()
    category = request.form.get("category", "Other")
    exchange_type = request.form.get("exchange_type", "Sale")
    condition = request.form.get("condition", "Good")
    description = request.form.get("description", "").strip()
    try:
        price = max(0, int(request.form.get("price", "0") or 0))
    except ValueError:
        price = 0
    if not title:
        flash("Item name is required.", "error")
        return redirect(url_for("index"))
    image_filename = None
    file = request.files.get("image")
    if file and file.filename:
        filename = secure_filename(file.filename)
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext not in ALLOWED_IMAGE_EXTENSIONS:
            flash("Use a PNG, JPG or WEBP image.", "error")
            return redirect(url_for("index"))
        os.makedirs(os.path.join(APP_DIR, "static", "uploads"), exist_ok=True)
        image_filename = f"{secrets.token_hex(8)}.{ext}"
        file.save(os.path.join(APP_DIR, "static", "uploads", image_filename))
    with db() as conn:
        conn.execute("""INSERT INTO listings(user_id,title,category,exchange_type,price,condition,description,image_filename,created_at)
            VALUES(?,?,?,?,?,?,?,?,?)""", (session["user_id"], title, category, exchange_type, price, condition, description, image_filename, utcnow().isoformat()))
    flash("Your listing has been published.", "success")
    return redirect(url_for("index"))

@app.route("/my-listings")
@login_required
def my_listings():
    with db() as conn:
        rows = conn.execute("SELECT * FROM listings WHERE user_id=? ORDER BY created_at DESC", (session["user_id"],)).fetchall()
    return render_template("my_listings.html", listings=rows)

@app.route("/listing/<int:listing_id>/delete", methods=["POST"])
@login_required
def delete_listing(listing_id):
    with db() as conn:
        row = conn.execute("SELECT image_filename FROM listings WHERE id=? AND user_id=?", (listing_id, session["user_id"])).fetchone()
        if not row:
            flash("Listing not found or you do not own it.", "error")
        else:
            conn.execute("DELETE FROM listings WHERE id=? AND user_id=?", (listing_id, session["user_id"]))
            if row["image_filename"]:
                try:
                    os.remove(os.path.join(APP_DIR, "static", "uploads", row["image_filename"]))
                except OSError:
                    pass
            flash("Listing deleted.", "success")
    return redirect(url_for("my_listings"))

init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
    
