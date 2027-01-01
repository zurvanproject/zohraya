# راه‌اندازی بازیابی ناسورایا روی لینوکس

این شاخه ابزار انتقال است. کلید و دادهٔ واقعی را بیرون از مخزن و جدا از هم نگه دارید. Python 3.10+ و Git لازم‌اند. برای ZIP بستهٔ cryptography و برای مخزن راه دور restic لازم است. نمونهٔ Debian 12 یا Ubuntu 24.04 با دسترسی نصب بسته‌ها

```bash
sudo apt-get update
sudo apt-get install -y git python3 python3-cryptography restic
umask 077
git clone --branch recovery/shell-migration-20270101 --single-branch https://github.com/zurvanproject/zohraya.git nasu-rescue
cd nasu-rescue
git checkout --detach ac867403d95397c738a593d7a1e207081680a1b7
python3 -I -B recover.py --help
```

این نسخهٔ ثابت شامل ابزار و آزمون‌هاست. مراحل بازیابی را با کاربر عادی و در فضای خصوصی اجرا کنید. یکی از مسیرهای زیر را انتخاب کنید. مقصد نباید موجود باشد.

## فایل درایو یا خروجی مستقیم SQLite

فایل را بدون استخراج در پوشهٔ خانگی بگذارید. مسیر کلید همان نسخه را جایگزین کنید. سطح دسترسی کلید ۶۰۰ باشد. اگر کلید PEM گیرنده را دارید به جای گزینهٔ local-key از --private-key استفاده کنید.

```bash
python3 -I -B recover.py --archive "$HOME/Nasuraya-Recovery-20270101.zip" --local-key /secure/version.key --destination "$HOME/nasu-db"
```

RESTORED_INACTIVE یعنی داده‌ها احراز و بررسی شده‌اند. تاریخ و فهرست موجود و غایب را در nasu-db/manifest.json بررسی کنید. این مسیر مدل، سرویس و کد اجرایی سرور پیشین را منتقل نمی‌کند. [روش تولید نسخه](docs/PORTABLE_SQLITE_FA.md)

## نسخهٔ کامل‌تر با کد و داده

از قبل RESTIC_REPOSITORY و RESTIC_PASSWORD_FILE را در محیط خصوصی تنظیم کنید. شناسهٔ کامل و مورد اعتماد را در SNAP قرار دهید. از میان دو فرمان فقط یکی را اجرا کنید. دومی برای پوشهٔ بازیابی‌شدهٔ مورد اعتماد است.

```bash
python3 -I -B recover.py --snapshot "$SNAP" --destination "$HOME/nasu-cold"
python3 -I -B recover.py --source "$HOME/restored/snapshot" --destination "$HOME/nasu-cold"
```

عمر مجاز نسخه در این فرمان ۴۸ ساعت است. در صورت STAGED_INACTIVE فایل receipt.json را با کامیت مورد انتظار مقایسه کنید. کد در code و داده در snapshot است. وجود مدل، تنظیمات و سلامت پاسخ فارسی را جدا بررسی کنید. [راهنمای انتقال](docs/SHELL_MIGRATION_FA.md)

هیچ‌کدام از فرمان‌ها زمان‌بند را روشن نمی‌کند. تا پیش از تأیید مالک، آزمون مدل و توقف نویسنده‌های مبدأ، مقصد را غیرفعال نگه دارید. در صورت STOPPED مسیرها، مجوز، کلید متناظر، تازگی و خالی بودن نام مقصد را بررسی کنید. نسخهٔ اصلی را حفظ کنید.

## آزمون بدون دادهٔ شخصی

```bash
python3 -B -m unittest discover -s tests -p 'test_nasu_recover_entry.py'
```

این آزمون از Git و SQLite واقعی و انتقال Restic شبیه‌سازی‌شده استفاده می‌کند.
