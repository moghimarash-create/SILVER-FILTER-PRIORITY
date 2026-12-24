# SILVER-FILTER-PRIORITY (XAGUSD · Silver · نقره)

موتور مستقل ۹۴ ستونی فیلتر اولویت، کشف همزادها (Strict Walk-Forward بدون نشت داده) و استراتژی کالشی `DUAL_ATM_PULLBACK_V1` مخصوص **نقره (`XAGUSD`)**، کاملاً ایزوله از سرویس طلا.

## مشخصات کلیدی (`backend/asset_config.py`)
- **دارایی:** `XAGUSD` (`Silver` / `نقره`) با دقت استاندارد `PRICE_DECIMALS = 2` (گرد کردن ۲ رقم اعشار برای تمام قیمت‌ها، استرایک‌ها، `P0` و پروجکشن تسویه)
- **سری‌های رسمی فعال در Kalshi API v2:**
  - افق روزانه: `KXSILVERD` (گام استرایک اعشاری `$0.25` از نوع `T`-strike، مانند `KXSILVERD-26DEC2413-T42.25`)
  - افق هفتگی: `KXSILVERW` (گام استرایک `$1.00` از نوع `T`-strike، مانند `KXSILVERW-26DEC2413-T41.99`)
- **ایزولاسیون کامل اکانت مشترک Kalshi:** فیلترینگ سخت‌گیرانه فقط روی `KXSILVERD` و `KXSILVERW` (بدون کوچک‌ترین تداخل با سفارش‌ها و پوزیشن‌های `KXGOLDD` / `KXGOLDW`)
- **استراتژی `DUAL_ATM_PULLBACK_V1`:**
  - فقط قراردادهای `T`-strike با اسپرد `<= 12¢`
  - پله اول (`ATM_50`): بازه ایده‌آل `[42, 60]¢` (فال‌بک `[38, 64]¢`)، اجرای ۵ ثانیه‌ای Maker-First بدون حد سود (نگهداری تا تسویه)
  - پله دوم (`PULLBACK_LIMIT`): دقیقاً ۱ براکت همسایه در جهت اصلاح مقطعی با گارد عدم تقاطع `clamp(min(target, side_bid_2 - 2, side_ask_2 - 3), 35, 48)` و انقضای خودکار `11:30 ET`
- **حالت پیش‌فرض ایمن اتوپایلوت:** `execution_mode = "DRY_RUN"` و `enabled = False`، همراه با استارت تمیز دیتابیس خالی تا زمان آپلود فایل `.xlsx` نقره.

## اجرا و تست محلی
```bash
.venv/bin/pytest -v
npm --prefix frontend run build
.venv/bin/uvicorn backend.main:app --host 0.0.0.0 --port 8088
```
