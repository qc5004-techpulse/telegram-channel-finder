# -*- coding: utf-8 -*-
"""باحث قنوات تليجرام — نسخة الويب (Flask + Telethon) جاهزة للاستضافة.

التشغيل محلياً:
    pip install -r requirements.txt
    python app.py            →  http://127.0.0.1:5000

التشغيل على الاستضافة:
    gunicorn -w 1 --threads 8 --timeout 600 -b 0.0.0.0:$PORT app:app

كل الإعدادات من متغيرات البيئة (مفيش أي مفتاح في الكود):
    APP_PASSWORD        باسورد صفحة الدخول (لازم يكون موجود وإلا التطبيق يرفض يشتغل)
    SECRET_KEY          مفتاح توقيع كوكيز الجلسة (ثابت بين إعادة التشغيل)
    TG_API_ID           API ID من my.telegram.org
    TG_API_HASH         API Hash من my.telegram.org
    SUPABASE_URL        رابط مشروع Supabase (لحفظ جلسة تليجرام)
    SUPABASE_KEY        service_role key (سيرفر بس — مبيطلعش للواجهة)
    TG_SESSION          (اختياري) StringSession جاهز يبدأ بيه التطبيق
    MOCK_MODE=1         (اختياري) وضع تجربة ببيانات وهمية
"""

import base64
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sys
import threading
import time
import uuid
from pathlib import Path

from flask import (Flask, abort, jsonify, redirect, render_template, request,
                   send_file, session, url_for)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"


def load_env(*paths):
    """قارئ بسيط لملفات .env.

    محلياً: .env في فولدر المشروع.
    على الاستضافة: Render بتركّب الـ Secret Files في /etc/secrets/<filename>.
    متغيرات البيئة الحقيقية دايمًا ليها الأولوية (setdefault).
    """
    for path in paths:
        file_path = Path(path)
        if not file_path.exists():
            continue
        for raw_line in file_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


load_env(BASE_DIR / ".env", "/etc/secrets/.env", "/etc/secrets/app.env")

DEFAULT_SETTINGS = {
    "max_channels": 20,
    "delay_seconds": 1.5,
    "messages_per_channel": 50,
    "search_limit": 40,
}

DEFAULT_FACEBOOK_URL = "https://www.facebook.com/share/1JsXv1JnS8/"
FACEBOOK_URL = (os.environ["FACEBOOK_URL"].strip()
                if "FACEBOOK_URL" in os.environ
                else DEFAULT_FACEBOOK_URL)
CREDIT_NAME = os.environ.get("CREDIT_NAME", "م. محمود الحسيني").strip()

MOCK_MODE = (
    "--mock" in sys.argv
    or os.environ.get("MOCK_MODE", "").strip().lower() in ("1", "true", "yes", "on")
)

APP_PASSWORD = os.environ.get("APP_PASSWORD", "").strip()
SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()
if not SECRET_KEY:
    # لو مش متظبّط، الجلسة هتتكسر مع كل إعادة تشغيل — بنولّد واحد مؤقت.
    SECRET_KEY = secrets.token_hex(32)

SESSION_DAYS = int(os.environ.get("SESSION_DAYS", "30"))

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False
app.config["SECRET_KEY"] = SECRET_KEY
app.config["PERMANENT_SESSION_LIFETIME"] = 60 * 60 * 24 * SESSION_DAYS
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "1") not in ("0", "false", "no")

from mock_data import mock_search, mock_text_search  # noqa: E402
from session_store import SessionStore  # noqa: E402
from telegram_service import TelegramError, TelegramService  # noqa: E402

session_store = SessionStore(
    supabase_url=os.environ.get("SUPABASE_URL", ""),
    supabase_key=os.environ.get("SUPABASE_KEY", ""),
    table=os.environ.get("SUPABASE_TABLE", "tg_session"),
    env_session=os.environ.get("TG_SESSION", ""),
)
if not MOCK_MODE:
    try:
        session_store.load()
        load_saved_credentials()
        load_password_hash()
    except Exception:  # noqa: BLE001
        pass

CONFIG_ROW_ID = 2  # صف إعدادات التطبيق (API_ID/API_HASH) في نفس الجدول
PASSWORD_ROW_ID = 3  # صف باسورد الموقع (لو المستخدم غيّره من داخل الموقع)
_password_state = {"salt": None, "hash": None}


def _hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return base64.b64encode(salt).decode(), base64.b64encode(digest).decode()


def load_password_hash():
    raw = session_store.load_row(PASSWORD_ROW_ID)
    if not raw:
        return
    try:
        data = json.loads(raw)
        salt = data.get("salt") or ""
        digest = data.get("hash") or ""
    except Exception:  # noqa: BLE001
        return
    if salt and digest:
        _password_state["salt"] = salt
        _password_state["hash"] = digest


def verify_password(given):
    """بيتحقق من باسورد الموقع: الباسورد المخصص (لو اتغير من الموقع) أو متغير البيئة."""
    if not given:
        return False
    if _password_state["salt"] and _password_state["hash"]:
        _, digest = _hash_password(given, base64.b64decode(_password_state["salt"]))
        return hmac.compare_digest(digest, _password_state["hash"])
    return bool(APP_PASSWORD) and hmac.compare_digest(given, APP_PASSWORD)


def save_new_password(new_password):
    salt_b64, digest_b64 = _hash_password(new_password)
    if not session_store.save_row(PASSWORD_ROW_ID, json.dumps({"salt": salt_b64, "hash": digest_b64})):
        return False
    _password_state["salt"] = salt_b64
    _password_state["hash"] = digest_b64
    return True


def _apply_credentials(api_id, api_hash):
    api_id = str(api_id or "").strip()
    api_hash = str(api_hash or "").strip()
    if not (api_id and api_hash):
        return False
    if service.api_id != api_id or service.api_hash != api_hash:
        service.reset_client()
    service.api_id = api_id
    service.api_hash = api_hash
    return True


def load_saved_credentials():
    """لو المفاتيح مش في متغيرات البيئة، نجيبها من اللي اتحفظ في الموقع."""
    if service.api_id and service.api_hash:
        return True
    raw = session_store.load_row(CONFIG_ROW_ID)
    if not raw:
        return False
    try:
        data = json.loads(raw)
    except Exception:  # noqa: BLE001
        return False
    return _apply_credentials(data.get("api_id"), data.get("api_hash"))


service = TelegramService(
    api_id=(os.environ.get("TG_API_ID") or os.environ.get("API_ID") or "").strip(),
    api_hash=(os.environ.get("TG_API_HASH") or os.environ.get("API_HASH") or "").strip(),
    session_store=session_store,
)


# ------------------------- الإعدادات (في الذاكرة) -------------------------
_settings_lock = threading.Lock()
_settings = dict(DEFAULT_SETTINGS)
_settings_loaded = False
SETTINGS_FILE = DATA_DIR / "settings.json"


def load_settings():
    global _settings_loaded
    with _settings_lock:
        if not _settings_loaded:
            _settings_loaded = True
            try:
                if SETTINGS_FILE.exists():
                    _settings.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001
                pass
        return dict(_settings)


def save_settings(settings):
    global _settings
    with _settings_lock:
        _settings = dict(settings)
        try:
            DATA_DIR.mkdir(exist_ok=True)
            SETTINGS_FILE.write_text(json.dumps(_settings, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass  # القرص مؤقت على الاستضافة — الإعدادات بتفضل في الذاكرة


def clean_number(value, default=None, integer=False):
    if value in (None, ""):
        return default
    try:
        number = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return default
    return int(number) if integer else number


# ------------------------- بوابة الباسورد -------------------------
_attempts = {}
_attempts_lock = threading.Lock()
MAX_ATTEMPTS = 10
ATTEMPT_WINDOW = 10 * 60


def _client_ip():
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "?"


def _too_many_attempts():
    ip = _client_ip()
    now = time.time()
    with _attempts_lock:
        record = _attempts.get(ip)
        if not record or now - record["start"] > ATTEMPT_WINDOW:
            _attempts[ip] = {"count": 0, "start": now}
            return False
        return record["count"] >= MAX_ATTEMPTS


def _note_attempt():
    ip = _client_ip()
    now = time.time()
    with _attempts_lock:
        record = _attempts.get(ip)
        if not record or now - record["start"] > ATTEMPT_WINDOW:
            record = {"count": 0, "start": now}
            _attempts[ip] = record
        record["count"] += 1


PUBLIC_ENDPOINTS = {"login", "static", "healthz"}


@app.before_request
def _gate():
    if not APP_PASSWORD:
        # مفيش باسورد متظبّط → مقفول بالكامل (أأمن من إنه يبقى مفتوح للكل).
        return ("التطبيق مش متظبّط: لازم APP_PASSWORD في متغيرات البيئة.",
                503, {"Content-Type": "text/plain; charset=utf-8"})
    if request.endpoint in PUBLIC_ENDPOINTS:
        return None
    if session.get("auth"):
        return None
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "error": "الجلسة انتهت. سجّل دخول تاني.", "login": True}), 401
    return redirect(url_for("login"))


@app.route("/healthz")
def healthz():
    return jsonify({"ok": True})


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if _too_many_attempts():
            error = "محاولات كتير غلط. استنى ١٠ دقايق وجرّب تاني."
        else:
            given = (request.form.get("password") or "").strip()
            if verify_password(given):
                session.clear()
                session.permanent = True
                session["auth"] = True
                return redirect(url_for("index"))
            _note_attempt()
            error = "الباسورد غلط."
    return render_template("login.html", error=error, credit_name=CREDIT_NAME)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/settings/password", methods=["GET", "POST"])
def settings_password():
    message = None
    error = None
    if request.method == "POST":
        current = (request.form.get("current") or "").strip()
        new_password = (request.form.get("new") or "").strip()
        confirm = (request.form.get("confirm") or "").strip()
        if not verify_password(current):
            error = "الباسورد الحالي غلط."
        elif len(new_password) < 10:
            error = "الباسورد الجديد لازم يكون ١٠ حروف على الأقل."
        elif new_password != confirm:
            error = "الباسورد الجديد وتأكيده مش زي بعض."
        elif save_new_password(new_password):
            message = "تم تغيير الباسورد. استخدم الباسورد الجديد من المرة الجاية."
        else:
            error = "مش قادر أحفظ الباسورد الجديد: %s" % (session_store.last_error or "")
    return render_template("password.html", error=error, message=message, credit_name=CREDIT_NAME)


# ------------------------- الصفحة -------------------------
@app.route("/")
def index():
    settings = load_settings()
    return render_template(
        "index.html",
        settings=settings,
        mock_mode=MOCK_MODE,
        has_credentials=bool(service.api_id and service.api_hash),
        facebook_url=FACEBOOK_URL,
        credit_name=CREDIT_NAME,
    )


@app.route("/api/status")
def api_status():
    settings = load_settings()
    if not (service.api_id and service.api_hash):
        try:
            load_saved_credentials()
        except Exception:  # noqa: BLE001
            pass
    status = {"mock_mode": MOCK_MODE, "has_credentials": bool(service.api_id and service.api_hash),
              "authorized": False, "error": None, "settings": settings,
              "session_store": session_store.describe()}
    if MOCK_MODE:
        status["authorized"] = True
    elif status["has_credentials"]:
        try:
            status["authorized"] = service.status()["authorized"]
        except TelegramError as exc:
            status["error"] = str(exc)
    return jsonify(status)


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    settings = load_settings()
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        max_channels = clean_number(payload.get("max_channels"), settings["max_channels"], integer=True)
        delay = clean_number(payload.get("delay_seconds"), settings["delay_seconds"])
        messages = clean_number(payload.get("messages_per_channel"), settings["messages_per_channel"], integer=True)
        settings["max_channels"] = max(1, min(200, int(max_channels)))
        settings["delay_seconds"] = max(0.5, min(30.0, float(delay)))
        settings["messages_per_channel"] = max(10, min(200, int(messages)))
        save_settings(settings)
    return jsonify(settings)


# ------------------------- إعداد أول مرة (API_ID / API_HASH) -------------------------
@app.route("/api/setup", methods=["POST"])
def api_setup():
    payload = request.get_json(silent=True) or {}
    api_id = str(payload.get("api_id") or "").strip()
    api_hash = str(payload.get("api_hash") or "").strip()
    if not api_id.isdigit() or not (4 <= len(api_id) <= 12):
        return jsonify({"ok": False, "error": "API ID لازم يكون أرقام بس (زي 1234567)."}), 400
    if not re.fullmatch(r"[0-9a-fA-F]{32}", api_hash):
        return jsonify({"ok": False, "error": "API HASH لازم يكون 32 حرف/رقم (زي 0123456789abcdef0123456789abcdef)."}), 400
    if not session_store.remote_enabled:
        return jsonify({"ok": False, "error": "التخزين السحابي مش متظبّط على السيرفر، فمش هينفع أحفظ المفاتيح."}), 500
    saved = session_store.save_row(CONFIG_ROW_ID, json.dumps({"api_id": api_id, "api_hash": api_hash}))
    if not saved:
        return jsonify({"ok": False, "error": "مش قادر أحفظ المفاتيح: %s" % (session_store.last_error or "")}), 500
    _apply_credentials(api_id, api_hash)
    return jsonify({"ok": True, "has_credentials": True})


# ------------------------- تسجيل الدخول لتليجرام -------------------------
@app.route("/api/auth/send-code", methods=["POST"])
def api_send_code():
    if MOCK_MODE:
        return jsonify({"ok": True, "code_sent": True, "mock": True})
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify({"ok": True, **service.send_code(payload.get("phone"))})
    except TelegramError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/auth/verify-code", methods=["POST"])
def api_verify_code():
    if MOCK_MODE:
        return jsonify({"ok": True, "authorized": True, "mock": True})
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify({"ok": True, **service.verify_code(payload.get("code"))})
    except TelegramError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/auth/verify-password", methods=["POST"])
def api_verify_password():
    if MOCK_MODE:
        return jsonify({"ok": True, "authorized": True, "mock": True})
    payload = request.get_json(silent=True) or {}
    try:
        return jsonify({"ok": True, **service.verify_password(payload.get("password"))})
    except TelegramError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    if MOCK_MODE:
        return jsonify({"ok": True, "authorized": False, "mock": True})
    try:
        result = service.logout()
    except TelegramError as exc:
        result = {"authorized": False}
    # نمسح الجلسة من التخزين البعيد مهما حصل، ونقفل العميل
    cleared = session_store.save("")
    service.reset_client()
    return jsonify({"ok": True, "authorized": False, "session_cleared": bool(cleared) or not session_store.remote_enabled})


# ------------------------- وظايف شغالة في الخلفية -------------------------
# البحث في تليجرام ممكن ياخد دقايق، والبروكسي على الاستضافة بيقطع الطلبات الطويلة.
# فبنشغّل البحث في thread ونرجّع job_id، والواجهة بتسأل عن حالته كل ثانية ونص.
JOBS = {}
JOBS_LOCK = threading.Lock()
MAX_JOBS = 40


def _prune_jobs():
    if len(JOBS) <= MAX_JOBS:
        return
    ordered = sorted(JOBS.values(), key=lambda job: job["started"])
    for job in ordered[:len(JOBS) - MAX_JOBS]:
        JOBS.pop(job["id"], None)


def _new_job(kind):
    job_id = uuid.uuid4().hex
    with JOBS_LOCK:
        _prune_jobs()
        JOBS[job_id] = {
            "id": job_id,
            "kind": kind,
            "status": "running",
            "logs": [],
            "result": None,
            "error": None,
            "started": time.time(),
            "finished": None,
        }
    return job_id


def _job_logger(job_id):
    def _log(message):
        with JOBS_LOCK:
            job = JOBS.get(job_id)
            if job is not None:
                job["logs"].append(str(message))
                if len(job["logs"]) > 200:
                    del job["logs"][:-200]
    return _log


def _finish_job(job_id, result=None, error=None):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            return
        job["finished"] = time.time()
        if error:
            job["status"] = "error"
            job["error"] = error
        else:
            job["status"] = "done"
            job["result"] = result


def _run_in_thread(target, job_id, *args):
    def _wrapper():
        try:
            target(job_id, *args)
        except TelegramError as exc:
            _finish_job(job_id, error=str(exc))
        except Exception as exc:  # noqa: BLE001
            _finish_job(job_id, error="حصل خطأ غير متوقع: %s" % exc)

    thread = threading.Thread(target=_wrapper, daemon=True)
    thread.start()


# ------------------------- البحث بكلمة ومدى سعر -------------------------
def _channels_job(job_id, params):
    log = _job_logger(job_id)
    keyword = params["keyword"]
    min_price = params["min_price"]
    max_price = params["max_price"]
    settings = load_settings()
    started = time.time()
    if MOCK_MODE:
        results = mock_search(keyword, min_price, max_price,
                              max_channels=params["max_channels"],
                              delay=min(params["delay"], 0.4),
                              messages_per_channel=settings["messages_per_channel"],
                              search_limit=settings["search_limit"],
                              progress=log)
    else:
        results = service.search(
            keyword=keyword,
            min_price=min_price,
            max_price=max_price,
            max_channels=params["max_channels"],
            delay=params["delay"],
            messages_per_channel=settings["messages_per_channel"],
            search_limit=settings["search_limit"],
            progress=log,
        )
    matched = [row for row in results if row["status"] == "match"]
    _finish_job(job_id, result={
        "ok": True,
        "mock": MOCK_MODE,
        "keyword": keyword,
        "min_price": min_price,
        "max_price": max_price,
        "elapsed_seconds": round(time.time() - started, 1),
        "scanned": len(results),
        "matched_count": len(matched),
        "results": results,
        "logs": list(JOBS.get(job_id, {}).get("logs", [])),
    })


def _validate_channels_request(payload):
    keyword = (payload.get("keyword") or "").strip()
    if not keyword:
        return None, "اكتب كلمة البحث الأول."
    min_price = clean_number(payload.get("min_price"))
    max_price = clean_number(payload.get("max_price"))
    if min_price is not None and max_price is not None and min_price > max_price:
        return None, "أقل سعر أكبر من أعلى سعر. راجع الأرقام."
    settings = load_settings()
    max_channels = int(clean_number(payload.get("max_channels"), settings["max_channels"], integer=True))
    delay = float(clean_number(payload.get("delay_seconds"), settings["delay_seconds"]))
    return {
        "keyword": keyword,
        "min_price": min_price,
        "max_price": max_price,
        "max_channels": max(1, min(200, max_channels)),
        "delay": max(0.5, min(30.0, delay)),
    }, None


@app.route("/api/search/start", methods=["POST"])
def api_search_start():
    params, error = _validate_channels_request(request.get_json(silent=True) or {})
    if error:
        return jsonify({"ok": False, "error": error}), 400
    if not MOCK_MODE and not (service.api_id and service.api_hash):
        return jsonify({"ok": False, "error": "مفيش API ID / API Hash متظبّطين على السيرفر."}), 400
    job_id = _new_job("channels")
    _run_in_thread(_channels_job, job_id, params)
    return jsonify({"ok": True, "job_id": job_id})


@app.route("/api/search", methods=["POST"])
def api_search():
    """نسخة متزامنة (للتجربة من غير الواجهة)."""
    params, error = _validate_channels_request(request.get_json(silent=True) or {})
    if error:
        return jsonify({"ok": False, "error": error}), 400
    job_id = _new_job("channels")
    try:
        _channels_job(job_id, params)
    except TelegramError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "error": "حصل خطأ غير متوقع: %s" % exc}), 500
    return jsonify(JOBS[job_id]["result"])


@app.route("/api/job/<job_id>")
def api_job(job_id):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            return jsonify({"ok": False, "error": "الوظيفة دي مش موجودة (السيرفر نام أو المهمة خلصت من زمان)."}), 404
        payload = {
            "ok": True,
            "id": job["id"],
            "kind": job["kind"],
            "status": job["status"],
            "logs": list(job["logs"][-40:]),
            "elapsed_seconds": round((job["finished"] or time.time()) - job["started"], 1),
        }
        if job["status"] == "done":
            payload["result"] = job["result"]
        if job["status"] == "error":
            payload["error"] = job["error"]
    return jsonify(payload)


# ------------------------- البحث عن نص -------------------------
def _text_job(job_id, params):
    log = _job_logger(job_id)
    settings = load_settings()
    started = time.time()
    if MOCK_MODE:
        result = mock_text_search(params["text"], max_channels=params["max_channels"],
                                  limit=params["limit"],
                                  delay=min(settings["delay_seconds"], 0.4), progress=log)
    else:
        result = service.search_text(params["text"], limit=params["limit"],
                                     delay=settings["delay_seconds"],
                                     max_channels=params["max_channels"], progress=log)
    _finish_job(job_id, result={
        "ok": True,
        "mock": MOCK_MODE,
        "query": result.get("query"),
        "results": result.get("results", []),
        "messages_scanned": result.get("messages_scanned", 0),
        "elapsed_seconds": round(time.time() - started, 1),
        "logs": list(JOBS.get(job_id, {}).get("logs", [])),
    })


def _validate_text_request(payload):
    text = (payload.get("text") or "").strip()
    if len(text) < 8:
        return None, "الصق نص أطول شوية (8 حروف على الأقل) عشان نقدر ندور عليه."
    limit = int(clean_number(payload.get("limit"), 100, integer=True))
    max_channels = int(clean_number(payload.get("max_channels"), 15, integer=True))
    return {
        "text": text,
        "limit": max(20, min(300, limit)),
        "max_channels": max(1, min(50, max_channels)),
    }, None


@app.route("/api/search-text/start", methods=["POST"])
def api_search_text_start():
    params, error = _validate_text_request(request.get_json(silent=True) or {})
    if error:
        return jsonify({"ok": False, "error": error}), 400
    if not MOCK_MODE and not (service.api_id and service.api_hash):
        return jsonify({"ok": False, "error": "مفيش API ID / API Hash متظبّطين على السيرفر."}), 400
    job_id = _new_job("text")
    _run_in_thread(_text_job, job_id, params)
    return jsonify({"ok": True, "job_id": job_id})


@app.route("/api/search-text", methods=["POST"])
def api_search_text():
    """نسخة متزامنة (للتجربة من غير الواجهة)."""
    params, error = _validate_text_request(request.get_json(silent=True) or {})
    if error:
        return jsonify({"ok": False, "error": error}), 400
    job_id = _new_job("text")
    try:
        _text_job(job_id, params)
    except TelegramError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "error": "حصل خطأ غير متوقع: %s" % exc}), 500
    return jsonify(JOBS[job_id]["result"])


# ------------------------- تصدير Excel -------------------------
STATUS_LABELS = {"match": "مطابق للسعر", "no_range": "سعر بره المدى", "no_price": "مفيش سعر واضح"}


@app.route("/api/export", methods=["POST"])
def api_export():
    payload = request.get_json(silent=True) or {}
    results = payload.get("results") or []
    if not results:
        return jsonify({"ok": False, "error": "مفيش نتائج تتصدّر. اعمل بحث الأول."}), 400
    if payload.get("kind") == "text":
        return export_text_results(payload)

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    keyword = payload.get("keyword") or ""
    min_price = payload.get("min_price")
    max_price = payload.get("max_price")

    workbook = Workbook()
    header_font = Font(bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill("solid", fgColor="1F6F5C")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    right = Alignment(horizontal="right", vertical="center", wrap_text=True)

    def fill_sheet(sheet, rows):
        headers = ["اسم القناة", "اللينك", "عدد المشتركين", "أمثلة أسعار", "حالة مطابقة السعر",
                   "كل الأسعار اللي اتلقطت", "رسائل مفحوصة", "الوصف"]
        sheet.append(headers)
        for column in range(1, len(headers) + 1):
            cell = sheet.cell(row=1, column=column)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = center
        for row in rows:
            samples = " | ".join("%s — %s" % (sample["price"], sample["text"]) for sample in row.get("samples", []))
            prices = ", ".join(str(price) for price in row.get("prices", []))
            sheet.append([
                row.get("title", ""),
                row.get("link", ""),
                row.get("subscribers", 0),
                samples,
                STATUS_LABELS.get(row.get("status"), ""),
                prices,
                row.get("messages_scanned", 0),
                row.get("about", ""),
            ])
            line = sheet.max_row
            for column in range(1, len(headers) + 1):
                sheet.cell(row=line, column=column).alignment = right
            link_cell = sheet.cell(row=line, column=2)
            if row.get("link"):
                link_cell.hyperlink = row["link"]
                link_cell.font = Font(color="0B62A4", underline="single")
            sheet.cell(row=line, column=3).number_format = "#,##0"
        widths = [30, 34, 14, 46, 18, 26, 14, 50]
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.freeze_panes = "A2"
        sheet.sheet_view.rightToLeft = True

    matched_rows = [row for row in results if row.get("status") == "match"]
    first = workbook.active
    first.title = "المطابقة"
    fill_sheet(first, matched_rows)
    fill_sheet(workbook.create_sheet("كل النتائج"), results)

    info = workbook.create_sheet("معلومات البحث")
    info.append(["كلمة البحث", keyword])
    info.append(["أقل سعر", min_price if min_price is not None else "بدون"])
    info.append(["أعلى سعر", max_price if max_price is not None else "بدون"])
    info.append(["عدد القنوات المطابقة", len(matched_rows)])
    info.append(["عدد القنوات المفحوصة", len(results)])
    for row in info.iter_rows(min_row=1, max_row=info.max_row, min_col=1, max_col=2):
        row[0].font = Font(bold=True)
        row[0].alignment = right
        row[1].alignment = right
    info.column_dimensions["A"].width = 26
    info.column_dimensions["B"].width = 40
    info.sheet_view.rightToLeft = True

    stream = io.BytesIO()
    workbook.save(stream)
    stream.seek(0)
    filename = "telegram_channels_%s.xlsx" % (keyword.replace(" ", "_") or "results")
    return send_file(
        stream,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )


def export_text_results(payload):
    """تصدير نتايج «ابحث عن نص» لملف Excel."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from text_utils import VERDICT_LABELS

    rows = payload.get("results") or []
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "نتايج النص"

    headers = ["القناة", "اللينك", "نسبة التشابه", "التقييم", "مقتطف الرسالة", "التاريخ", "عدد المطابقات"]
    sheet.append(headers)
    header_font = Font(bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill("solid", fgColor="1F6F5C")
    for column in range(1, len(headers) + 1):
        cell = sheet.cell(row=1, column=column)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    right = Alignment(horizontal="right", vertical="center", wrap_text=True)
    for row in rows:
        sheet.append([
            row.get("title", ""),
            row.get("link", ""),
            "%d%%" % round(float(row.get("score", 0)) * 100),
            VERDICT_LABELS.get(row.get("verdict"), ""),
            row.get("snippet", ""),
            (row.get("date") or "")[:19].replace("T", " "),
            row.get("matches", 0),
        ])
        line = sheet.max_row
        for column in range(1, len(headers) + 1):
            sheet.cell(row=line, column=column).alignment = right
        link_cell = sheet.cell(row=line, column=2)
        if row.get("link"):
            link_cell.hyperlink = row["link"]
            link_cell.font = Font(color="0B62A4", underline="single")

    for index, width in enumerate([30, 34, 14, 16, 70, 20, 14], start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    sheet.sheet_view.rightToLeft = True

    stream = io.BytesIO()
    workbook.save(stream)
    stream.seek(0)
    return send_file(
        stream,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name="telegram_text_search.xlsx",
    )


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    print("=" * 60)
    print("  باحث قنوات تليجرام — شغّال على http://%s:%d" % (host, port))
    if MOCK_MODE:
        print("  وضع التجربة (mock): مفيش اتصال بتليجرام، البيانات وهمية.")
    elif not (service.api_id and service.api_hash):
        print("  تنبيه: مفيش TG_API_ID / TG_API_HASH — مش هتقدر تسجّل دخول.")
    print("=" * 60)
    app.run(host=host, port=port, debug=False, threaded=True)
