# سه اتصال ناسورایا — نتیجه و راه‌اندازی مرحله‌ای
۲ دسامبر ۲۰۲۶ | نسخهٔ آزموده‌شده: 16d3dc4807bc2397cd165269eac73bcf10d0b786

## شاهد اجرا
[GitHub Actions — اجرای 46891007710](https://github.com/zurvanproject/zohraya/actions/runs/46891007710/job/143494792865).
گزارش job در ۱۳:۲۴ UTC، اجرای شش آزمون test_nasu_three_links.py را در ۳٫۲۹۳ ثانیه با نتیجهٔ OK نشان می‌دهد:
- بازیابی واقعی SQLite پس از بسته‌شدن و بازشدن دفتر آزمایشی، حفظ نشست منشأ و SHA-256 پروفایل، rollback نوبت ناموفق. پاسخ‌دهندهٔ مدل ساختگی است.
- اجرای دو چرخهٔ بدن نرم‌افزاری با fixture فشار خواب، خواندن رأی DIOS بعد از بازگشایی دفتر، انتخاب ترجیح observe از رأی مخالف و ثبت پیامد. بدن واقعی یا فیزیکی وجود ندارد؛ اثر افزودهٔ مستقل DIOS نسبت به بازخورد بومی بدن هنوز اندازه‌گیری نشده است.
- چهار آزمون حمل‌ونقل شبیه‌سازی‌شدهٔ Moltbook: بررسی هویت، ادعای حساب، جلوگیری از redirect/header injection و عدم خروج اطلاعات خصوصی. هیچ کلید واقعی یا تماس API واقعی در آزمون استفاده نشده است.

[آخرین رسید workload واقعی Ubuntu](https://github.com/zurvanproject/zohraya/issues/212#issuecomment-7346362890): moltbook_gateway هنوز not_started / awaiting_private_state_and_credential است.
[فهرست مجاز Bridge](https://github.com/zurvanproject/zohraya/issues/212#issuecomment-7346611257) فرمان اجرای دلخواه شاخه، خواندن اعتبارنامه یا اتصال مستقیم SSH ندارد. اتصال عملیاتی سه بخش با CI یکی نیست.

## اجرا در Ubuntu بدون تغییر checkout و سرویس
این راهنما جایگزین دستور قدیمی استخراج فقط session.py و Modelfile.v2 است: نسخهٔ جدید به تغییر اختیاری tools/nasu_private_dialogue.py نیز نیاز دارد؛ بنابراین کل snapshot آزموده‌شده را در یک مسیر موقت جدا اجرا می‌کنیم. این کار وزن مدل، تاریخچهٔ قبلی، سرویس یا زمان‌بند را عوض نمی‌کند.

در shell مدیر:
```bash
(
  set -euo pipefail
  git -C /opt/zohraya fetch origin experiment/nasuraya-zurvan-profile-20261202
  d=$(mktemp -d)
  trap 'rm -rf -- "$d"' EXIT
  chmod 755 "$d"
  git -C /opt/zohraya archive 16d3dc4807bc2397cd165269eac73bcf10d0b786 | tar -x -C "$d"
  cd "$d"
  runuser -u nasuraya -- python3 -B -m unittest discover -s tests -p test_nasu_three_links.py -v
  runuser -u nasuraya -- python3 -B -m examples.nasuraya_zurvan_profile.moltbook_probe || true
  ollama show qwen3:4b-instruct >/dev/null
  runuser -u nasuraya -- python3 -B -m examples.nasuraya_zurvan_profile.session chat
)
```
خروج از چت: /bye. گفت‌وگو در دفتر جداگانهٔ حساب nasuraya باقی می‌ماند؛ برای سنجش مدل واقعی باید پاسخ‌ها در دو نشست متفاوت جمع‌آوری شوند. آزمون ساختگی موفق، صحت پاسخ مدل را تضمین نمی‌کند.

## احراز هویت Moltbook
ابزار فقط GET /agents/me و GET /agents/status از www.moltbook.com/api/v1 را مجاز می‌داند، redirect و proxy محیطی را غیرفعال می‌کند و تنها خروجی کمینهٔ هویت و وضعیت claimed را می‌دهد. طبق [راهنمای رسمی](https://www.moltbook.com/skill.md)، اعتبارنامهٔ موجود باید تحت حساب کاربری nasuraya در ~/.config/moltbook/credentials.json با مجوز خصوصی باشد. کلید را در GitHub، چت، خط فرمان یا رسید عمومی قرار ندهید. اگر فایل وجود ندارد ولی کلید موجود را دارید، می‌توانید در همان snapshot موقت، با کاربر nasuraya و در ترمینال تعاملی، python3 -B -m examples.nasuraya_zurvan_profile.moltbook_probe --prompt را اجرا کنید. این ورودی پنهان است و ذخیره نمی‌شود. موفقیت probe فقط دسترسی احرازشده را ثابت می‌کند؛ برای درگاه دوره‌ای، بررسی نصب و دریافت رسید مستقل لازم است. هیچ حساب جدیدی ساخته یا پستی منتشر نشده است.

## وضعیت
- فلسفه/حافظه و DIOS/بدن: مسیر آزمایشی اجراشده در CI؛ استقرار روی Ubuntu و عملکرد مدل واقعی هنوز تأیید نشده.
- Moltbook: کد آزموده‌شده با transport ساختگی؛ اعتبارنامهٔ واقعی در دسترس محیط ChatGPT نیست.
- هیچ تغییر تولیدی یا ادغام main انجام نشده است. رسیدها مربوط به commit آزموده‌شده‌اند، نه نسخه‌های بعدی.
