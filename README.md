# Barber Booking Web Application

تطبيق ويب متكامل لحجز مواعيد الحلاق ومعرفة الأوقات المتوفرة مباشرة، مع واجهة ثنائية اللغة (العربية RTL والإنجليزية LTR) ولوحة تحكم كاملة للحلاق.

## التشغيل المحلي

```powershell
cd C:\Users\moham\.gemini\antigravity\scratch\barber-booking
python app.py
```

ثم افتح المتصفح على:
- **صفحة الزبائن (الحجز وإدارة الموعد):** `http://127.0.0.1:8000/`
- **لوحة تحكم الحلاق:** `http://127.0.0.1:8000/admin` (رمز الدخول الافتراضي: `1234`)

## النشر المجاني الدائم 24/7 (Render + Neon PostgreSQL)

1. أنشئ قاعدة بيانات مجانية على [Neon](https://neon.tech) وانسخ رابط الاتصال `DATABASE_URL` (`postgresql://...`).
2. ارفع مجلد المشروع إلى مستودع على **GitHub**.
3. من [Render](https://render.com) اختر **New + ← Web Service** واربط مستودع GitHub.
4. أضف متغيرات البيئة (Environment Variables):
   - `DATABASE_URL` = رابط Neon الذي نسخته.
   - `APP_TIMEZONE` = `Asia/Baghdad` (أو منطقتك الزمنية).
5. اضغط **Deploy** — سيعطيك Render رابطاً ثابتاً مثل `https://barber-booking.onrender.com` ترسله للزبائن على واتساب ويعمل 24 ساعة حتى لو أطفأت حاسوبك.

> **مهم:** ادخل فوراً إلى `https://رابطك/admin` بالرمز `1234` وغيّر رمز الدخول من **إعدادات المحل** قبل مشاركة الرابط مع الزبائن.

## تشغيل الاختبارات

```powershell
python -m unittest discover -s tests -v
```
