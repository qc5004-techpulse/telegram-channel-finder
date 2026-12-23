# -*- coding: utf-8 -*-
"""التعامل مع تليجرام (Telethon) من غير ما نوقف الويب.

كل أوامر Telethon غير متزامنة، فبنشغّلها في thread فيه event loop خاص بيها،
و Flask بينادي عليها بشكل عادي (synchronous).
"""

import asyncio
import threading
import time

from price_parser import extract_prices, prices_in_range

try:  # Telethon مش لازم يكون متسطّب في وضع mock
    from telethon import TelegramClient, errors
    from telethon.sessions import StringSession
    from telethon.tl.functions.channels import GetFullChannelRequest
    from telethon.tl.functions.contacts import SearchRequest
    from telethon.tl.types import Channel
    TELETHON_AVAILABLE = True
except Exception:  # pragma: no cover
    TELETHON_AVAILABLE = False


class TelegramError(Exception):
    """خطأ مفهوم للمستخدم."""


class FloodWaitError(TelegramError):
    def __init__(self, seconds):
        self.seconds = int(seconds)
        super().__init__(
            "تليجرام طلب مننا نستنى %d ثانية قبل أي طلب جديد (FloodWait). "
            "استنى المدة دي وبعدها جرّب تاني، وقلّل عدد القنوات أو زوّد التأخير من الإعدادات." % self.seconds
        )


class TelegramService:
    """كل الجلسة (StringSession) بتتحفظ في SessionStore بعيد عن القرص."""

    def __init__(self, api_id, api_hash, session_store=None):
        self.api_id = api_id
        self.api_hash = api_hash
        self._store = session_store
        self._loop = None
        self._thread = None
        self._client = None
        self._phone = None
        self._phone_code_hash = None
        self._lock = threading.Lock()

    # ---------- تشغيل الـ event loop ----------
    def _ensure_loop(self):
        if self._loop is not None and self._loop.is_running():
            return
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()

    def _run(self, coro, timeout=180):
        self._ensure_loop()
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result(timeout=timeout)

    def _require_config(self):
        if not self.api_id or not self.api_hash:
            raise TelegramError(
                "مفيش API ID / API Hash. اعمل ملف .env فيه TG_API_ID و TG_API_HASH "
                "(تجيبه من my.telegram.org) وشغّل التطبيق تاني."
            )
        if not TELETHON_AVAILABLE:
            raise TelegramError("مكتبة Telethon مش متسطّبة. شغّل: pip install -r requirements.txt")

    async def _get_client(self):
        if self._client is None:
            saved = ""
            if self._store is not None:
                saved = self._store.current()
            self._client = TelegramClient(StringSession(saved), int(self.api_id), self.api_hash)
        if not self._client.is_connected():
            await self._client.connect()
        return self._client

    def reset_client(self):
        """يقفل العميل الحالي عشان يتبني من جديد بمفاتيح تانية."""
        client = self._client
        self._client = None
        if client is None:
            return

        async def _close():
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001
                pass

        try:
            self._run(_close(), timeout=20)
        except Exception:  # noqa: BLE001
            pass

    def _persist(self):
        """يحفظ الجلسة الحالية في التخزين البعيد (Supabase)."""
        if self._store is None or self._client is None:
            return
        try:
            self._store.save(self._client.session.save())
        except Exception:  # noqa: BLE001
            pass

    # ---------- تسجيل الدخول ----------
    def status(self):
        self._require_config()

        async def _status():
            client = await self._get_client()
            return await client.is_user_authorized()

        return {"authorized": bool(self._run(_status(), timeout=60)), "phone": self._phone}

    def send_code(self, phone):
        self._require_config()
        phone = (phone or "").strip()
        if not phone:
            raise TelegramError("اكتب رقم الموبايل بصيغة دولية، مثال: +201001234567")

        async def _send():
            client = await self._get_client()
            if await client.is_user_authorized():
                return {"authorized": True}
            sent = await client.send_code_request(phone)
            self._phone = phone
            self._phone_code_hash = sent.phone_code_hash
            return {"authorized": False, "code_sent": True}

        try:
            return self._run(_send(), timeout=120)
        except FloodWaitError:
            raise
        except Exception as exc:
            raise self._translate(exc)

    def verify_code(self, code):
        self._require_config()
        code = (code or "").strip().replace(" ", "")
        if not code:
            raise TelegramError("اكتب الكود اللي وصلّك على تليجرام.")
        if not self._phone:
            raise TelegramError("مفيش رقم مسجّل في الجلسة الحالية. ابدأ من الأول واكتب رقمك.")

        async def _verify():
            client = await self._get_client()
            try:
                await client.sign_in(phone=self._phone, code=code, phone_code_hash=self._phone_code_hash)
            except errors.SessionPasswordNeededError:
                return {"authorized": False, "needs_password": True}
            authorized = await client.is_user_authorized()
            if authorized:
                self._persist()
            return {"authorized": authorized}

        try:
            return self._run(_verify(), timeout=120)
        except FloodWaitError:
            raise
        except Exception as exc:
            raise self._translate(exc)

    def verify_password(self, password):
        self._require_config()
        if not password:
            raise TelegramError("اكتب باسورد التحقق بخطوتين (2FA).")

        async def _verify():
            client = await self._get_client()
            await client.sign_in(password=password)
            authorized = await client.is_user_authorized()
            if authorized:
                self._persist()
            return {"authorized": authorized}

        try:
            return self._run(_verify(), timeout=120)
        except FloodWaitError:
            raise
        except Exception as exc:
            raise self._translate(exc)

    def logout(self):
        self._require_config()

        async def _logout():
            client = await self._get_client()
            await client.log_out()
            self._persist()
            return {"authorized": False}

        return self._run(_logout(), timeout=60)

    # ---------- البحث ----------
    def search(self, keyword, min_price=None, max_price=None,
               max_channels=20, delay=1.5, messages_per_channel=50, search_limit=40,
               progress=None):
        self._require_config()
        keyword = (keyword or "").strip()
        if not keyword:
            raise TelegramError("اكتب كلمة البحث الأول (مثال: مكتب هدوم شبابي).")

        def _progress(text):
            if progress:
                try:
                    progress(text)
                except Exception:
                    pass

        async def _search():
            client = await self._get_client()
            if not await client.is_user_authorized():
                raise TelegramError("مش مسجّل دخول. سجّل رقمك وكود تليجرام الأول.")

            _progress("بندور على القنوات بكلمة «%s»…" % keyword)
            found = await client(SearchRequest(q=keyword, limit=int(search_limit)))
            chats = [c for c in found.chats if isinstance(c, Channel) and getattr(c, "username", None)]

            # قنوات ومجموعات عامة بس (لينك t.me/username موجود)
            results = []
            scanned = 0
            for chat in chats:
                if scanned >= int(max_channels):
                    break
                scanned += 1
                _progress("بنفحص %d من %d: %s" % (scanned, min(len(chats), int(max_channels)), chat.title))
                await asyncio.sleep(max(0.0, float(delay)))

                subscribers = getattr(chat, "participants_count", None) or 0
                about = ""
                try:
                    full = await client(GetFullChannelRequest(channel=chat))
                    full_chat = getattr(full, "full_chat", None)
                    if full_chat is not None:
                        subscribers = getattr(full_chat, "participants_count", subscribers) or subscribers
                        about = getattr(full_chat, "about", "") or ""
                except errors.FloodWaitError as exc:
                    raise FloodWaitError(exc.seconds)
                except Exception:
                    pass  # القناة ممكن تكون مقفولة أو اتشالت، بنكمل

                prices = []
                samples = []
                messages_scanned = 0
                try:
                    async for message in client.iter_messages(chat, limit=int(messages_per_channel)):
                        messages_scanned += 1
                        text = getattr(message, "message", None)
                        for value, snippet in extract_prices(text):
                            if value not in prices:
                                prices.append(value)
                            if len(samples) < 3 and snippet not in [s["text"] for s in samples]:
                                samples.append({"price": value, "text": snippet})
                except errors.FloodWaitError as exc:
                    raise FloodWaitError(exc.seconds)
                except Exception:
                    pass

                prices.sort()
                matched = prices_in_range(prices, min_price, max_price)
                results.append({
                    "title": chat.title,
                    "username": chat.username,
                    "link": "https://t.me/" + chat.username,
                    "subscribers": int(subscribers or 0),
                    "about": about,
                    "prices": prices,
                    "samples": samples,
                    "matched_prices": matched,
                    "status": "match" if matched else ("no_range" if prices else "no_price"),
                    "messages_scanned": messages_scanned,
                })
                await asyncio.sleep(max(0.0, float(delay)))

            order = {"match": 0, "no_range": 1, "no_price": 2}
            results.sort(key=lambda item: (order[item["status"]], -item["subscribers"]))
            _progress("خلصنا: %d قناة اتفحصت." % len(results))
            return results

        try:
            return self._run(_search(), timeout=600)
        except FloodWaitError:
            raise
        except Exception as exc:
            raise self._translate(exc)

    # ---------- البحث عن نص ----------
    def search_text(self, text, limit=100, delay=1.0, max_channels=30, progress=None):
        """يدور على نص في القنوات العامة ويجمّع النتايج لكل قناة."""
        from text_utils import build_queries, similarity, verdict

        self._require_config()
        if not (text or "").strip():
            raise TelegramError("الصق النص اللي عايز تدور عليه الأول.")
        queries = build_queries(text)
        if not queries:
            raise TelegramError("النص مش فيه كلام كفاية للبحث. الصق جملة كاملة.")

        def _progress(message):
            if progress:
                try:
                    progress(message)
                except Exception:
                    pass

        async def _run():
            client = await self._get_client()
            if not await client.is_user_authorized():
                raise TelegramError("مش مسجّل دخول. سجّل رقمك وكود تليجرام الأول.")

            used_query = None
            collected = {}
            total_messages = 0

            for query in queries:
                _progress("بندور على «%s» في تليجرام…" % query)
                found_any = False
                try:
                    async for message in client.iter_messages(None, search=query, limit=int(limit)):
                        body = getattr(message, "message", None)
                        if not body:
                            continue
                        found_any = True
                        total_messages += 1

                        entity = getattr(message, "chat", None)
                        if entity is None:
                            try:
                                entity = await client.get_entity(message.peer_id)
                                await asyncio.sleep(max(0.2, float(delay) / 2))
                            except errors.FloodWaitError as exc:
                                raise FloodWaitError(exc.seconds)
                            except Exception:
                                continue

                        username = getattr(entity, "username", None) or ""
                        title = getattr(entity, "title", None) or getattr(entity, "username", None) or "قناة"
                        key = username.lower() if username else "id:%s" % getattr(entity, "id", title)

                        score = similarity(text, body)
                        entry = collected.get(key)
                        if entry is None:
                            collected[key] = {
                                "title": title,
                                "username": username,
                                "link": ("https://t.me/" + username) if username else "",
                                "score": round(score, 3),
                                "verdict": verdict(score),
                                "matches": 1,
                                "snippet": body[:400],
                                "date": message.date.isoformat() if getattr(message, "date", None) else "",
                            }
                        else:
                            entry["matches"] += 1
                            if score > entry["score"]:
                                entry.update({
                                    "score": round(score, 3),
                                    "verdict": verdict(score),
                                    "snippet": body[:400],
                                    "date": message.date.isoformat() if getattr(message, "date", None) else "",
                                })
                except errors.FloodWaitError as exc:
                    raise FloodWaitError(exc.seconds)

                used_query = query
                if found_any:
                    break
                await asyncio.sleep(max(0.0, float(delay)))

            results = sorted(collected.values(), key=lambda row: (-row["score"], -row["matches"]))
            results = results[:int(max_channels)]
            _progress("خلصنا: %d قناة فيها كلام قريب من النص." % len(results))
            return {"query": used_query, "results": results, "messages_scanned": total_messages}

        try:
            return self._run(_run(), timeout=600)
        except FloodWaitError:
            raise
        except Exception as exc:
            raise self._translate(exc)

    # ---------- ترجمة الأخطاء لعربي مفهوم ----------
    @staticmethod
    def _translate(exc):
        if isinstance(exc, TelegramError):
            return exc
        if TELETHON_AVAILABLE and isinstance(exc, errors.FloodWaitError):
            return FloodWaitError(exc.seconds)
        if TELETHON_AVAILABLE and isinstance(exc, errors.PhoneCodeInvalidError):
            return TelegramError("الكود غلط. راجع الكود اللي وصلك وجرّب تاني.")
        if TELETHON_AVAILABLE and isinstance(exc, errors.PhoneCodeExpiredError):
            return TelegramError("الكود انتهت صلاحيته. اطلب كود جديد.")
        if TELETHON_AVAILABLE and isinstance(exc, errors.PasswordHashInvalidError):
            return TelegramError("باسورد التحقق بخطوتين غلط.")
        if TELETHON_AVAILABLE and isinstance(exc, errors.PhoneNumberInvalidError):
            return TelegramError("رقم الموبايل مش صحيح. اكتبه بالصيغة الدولية: +201001234567")
        return TelegramError("حصل خطأ مع تليجرام: %s" % exc)
