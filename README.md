# باحث قنوات تليجرام — نسخة الويب

تطبيق Flask + Telethon للبحث عن قنوات تليجرام بكلمة ومدى سعر، والبحث عن نص ومعرفة مصدره، مع تصدير Excel.

## التشغيل على استضافة (Render)

- Build: `pip install -r requirements.txt`
- Start: `gunicorn -w 1 --threads 8 --timeout 600 -b 0.0.0.0:$PORT app:app`

### متغيرات البيئة المطلوبة

| المتغير | الوصف |
| --- | --- |
| `APP_PASSWORD` | باسورد صفحة الدخول (لو مش موجود التطبيق يرفض يشتغل) |
| `SECRET_KEY` | مفتاح توقيع كوكيز الجلسة |
| `TG_API_ID` / `TG_API_HASH` | من my.telegram.org |
| `SUPABASE_URL` / `SUPABASE_KEY` | لحفظ جلسة تليجرام (service_role key) |
| `MOCK_MODE` | `1` لتجربة ببيانات وهمية، `0` للتشغيل الحقيقي |

مفيش أي مفتاح أو جلسة في الكود أو في الريبو.
