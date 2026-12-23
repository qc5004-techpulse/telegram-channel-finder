# -*- coding: utf-8 -*-
"""تخزين جلسة تليجرام (StringSession) بعيد عن القرص.

القرص على الاستضافة مؤقت (بيتمسح مع كل إعادة تشغيل)، فبنحفظ الجلسة في Supabase
عبر REST API. لو Supabase مش متظبّط، بنرجع لمتغير البيئة TG_SESSION (قراءة بس).
"""

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


class SessionStore:
    def __init__(self, supabase_url="", supabase_key="", table="tg_session", row_id=1,
                 env_session="", timeout=15):
        self.supabase_url = (supabase_url or "").rstrip("/")
        self.supabase_key = supabase_key or ""
        self.table = table or "tg_session"
        self.row_id = int(row_id or 1)
        self.timeout = timeout
        self._cache = (env_session or "").strip()
        self._lock = threading.Lock()
        self.last_error = None

    # ---------- أدوات داخلية ----------
    @property
    def remote_enabled(self):
        return bool(self.supabase_url and self.supabase_key)

    def _endpoint(self, query=""):
        url = "%s/rest/v1/%s" % (self.supabase_url, self.table)
        if query:
            url += "?" + query
        return url

    def _headers(self, extra=None):
        headers = {
            "apikey": self.supabase_key,
            "Authorization": "Bearer " + self.supabase_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if extra:
            headers.update(extra)
        return headers

    def _request(self, method, url, data=None, headers=None):
        body = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(url, data=body, method=method,
                                     headers=self._headers(headers))
        with urllib.request.urlopen(req, timeout=self.timeout) as response:
            raw = response.read().decode("utf-8", "replace")
        return raw

    # ---------- القراءة ----------
    def load(self):
        """يقرأ الجلسة من Supabase (مع fallback للكاش/متغير البيئة)."""
        if not self.remote_enabled:
            self.last_error = "Supabase غير متظبّط (SUPABASE_URL/SUPABASE_KEY ناقصين)."
            return self._cache
        query = "id=eq.%d&select=session" % self.row_id
        try:
            raw = self._request("GET", self._endpoint(query))
            rows = json.loads(raw) if raw.strip() else []
            value = (rows[0].get("session") or "") if rows else ""
            with self._lock:
                if value:
                    self._cache = value
            self.last_error = None
            return value or self._cache
        except Exception as exc:  # noqa: BLE001
            self.last_error = "قراءة الجلسة من Supabase فشلت: %s" % exc
            return self._cache

    # ---------- الكتابة ----------
    def save(self, value):
        value = (value or "").strip()
        with self._lock:
            self._cache = value
        if not self.remote_enabled:
            return False
        payload = [{
            "id": self.row_id,
            "session": value,
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }]
        query = "on_conflict=id"
        headers = {"Prefer": "resolution=merge-duplicates,return=minimal"}
        try:
            self._request("POST", self._endpoint(query), data=payload, headers=headers)
            self.last_error = None
            return True
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:300]
            except Exception:  # noqa: BLE001
                pass
            self.last_error = "حفظ الجلسة في Supabase فشل (%s): %s" % (exc.code, detail)
            return False
        except Exception as exc:  # noqa: BLE001
            self.last_error = "حفظ الجلسة في Supabase فشل: %s" % exc
            return False

    # ---------- صفوف عامة (إعدادات التطبيق) ----------
    def load_row(self, row_id):
        """يقرأ قيمة صف معيّن (بنستخدمه لحفظ API_ID/API_HASH بعد أول إعداد)."""
        if not self.remote_enabled:
            return ""
        query = "id=eq.%d&select=session" % int(row_id)
        try:
            raw = self._request("GET", self._endpoint(query))
            rows = json.loads(raw) if raw.strip() else []
            return (rows[0].get("session") or "") if rows else ""
        except Exception as exc:  # noqa: BLE001
            self.last_error = "قراءة إعدادات التطبيق فشلت: %s" % exc
            return ""

    def save_row(self, row_id, value):
        if not self.remote_enabled:
            self.last_error = "Supabase غير متظبّط."
            return False
        payload = [{
            "id": int(row_id),
            "session": value or "",
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }]
        try:
            self._request("POST", self._endpoint("on_conflict=id"), data=payload,
                          headers={"Prefer": "resolution=merge-duplicates,return=minimal"})
            self.last_error = None
            return True
        except Exception as exc:  # noqa: BLE001
            self.last_error = "حفظ إعدادات التطبيق فشل: %s" % exc
            return False

    # ---------- مساعدات ----------
    def current(self):
        with self._lock:
            return self._cache

    def describe(self):
        return {
            "remote": self.remote_enabled,
            "has_session": bool(self.current()),
            "last_error": self.last_error,
        }
