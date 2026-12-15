# فهرست مرکزی سامان‌دهی پژوهش و توسعهٔ ناسورایا

برداشت ۱۶ دسامبر ۲۰۲۶ به وقت تهران. main: `17c9e74771250246981ac4de4f2ee855696d1c21`. این سند مکمل [گزارش یکپارچه‌سازی موجود](NASURAYA_PROJECT_INTEGRATION_2026-11-22_FA.md) در PR #302 است، نه یک خط توسعهٔ تازه.

[فهرست ماشین‌خوان کامل](evidence/repository-triage-20261216/inventory.json) شامل SHA کامل همهٔ شاخه‌ها و PRهای مشاهده‌شده، وضعیت Draft، روابط base/head و حوزه‌های پیشنهادی است. برداشت صفحه‌به‌صفحه و غیراتمیک، پیش از ثبت این سند، نه ممیزی کامل diff یا CI.

## وضعیت مخزن

| شاخص | تعداد |
|---|---:|
| شاخه‌ها شامل main | 326 |
| PR باز | 230 |
| Draft | 221 |
| غیر Draft | 9 |
| مقصد main | 91 |
| مقصد غیر main | 139 |
| دارای PR والد باز | 136 |
| مقصد غیر main بدون PR والد باز در این برداشت | 3 |
| شاخهٔ غیر main بدون PR باز به‌عنوان head | 96 |
| اختلاف head با شاخهٔ مشاهده‌شده | 0 |
| head / base غایب | 0 / 0 |

شاخهٔ بدون PR باز لزوماً زائد نیست؛ شاید منبع پین‌شده، وابستگی، پشتیبان یا مبنای استقرار باشد. غیر Draft نیز معادل آمادهٔ ادغام نیست.

## صف اولویت پیشنهادی

| اولویت | حوزه | PR مرجع | اقدام بعدی |
|---|---|---|---|
| P0 | حفظ تداوم Awake و ریچوال | [#205](https://github.com/zurvanproject/zohraya/pull/205)، [#191](https://github.com/zurvanproject/zohraya/pull/191) | ثبت پیشرفت بدون تغییر cadence، محافظ یا شاخهٔ فعال |
| P1 | نظم و کاهش دوباره‌کاری | [#302](https://github.com/zurvanproject/zohraya/pull/302) | استفاده از فهرست حاضر؛ بررسی CI و diff همان SHA |
| P1 | سیستم عصبی تداش | [#205](https://github.com/zurvanproject/zohraya/pull/205)، [#259](https://github.com/zurvanproject/zohraya/pull/259)، [#202](https://github.com/zurvanproject/zohraya/pull/202)، [#198](https://github.com/zurvanproject/zohraya/pull/198)، [#211](https://github.com/zurvanproject/zohraya/pull/211) | منشأ مشترک، تشخیص افتراقی و کالیبراسیون؛ قرارداد گزارش فقط‌خواندنی |
| P1 | حافظه و عاطفه | [#316](https://github.com/zurvanproject/zohraya/pull/316)، [#319](https://github.com/zurvanproject/zohraya/pull/319)، [#298](https://github.com/zurvanproject/zohraya/pull/298)، [#303](https://github.com/zurvanproject/zohraya/pull/303) | مقایسهٔ رابط‌ها و آزمون‌های همسان قبل از ادغام |
| P2 | DIOS و حرکت | [#310](https://github.com/zurvanproject/zohraya/pull/310)، [#311](https://github.com/zurvanproject/zohraya/pull/311)، [#312](https://github.com/zurvanproject/zohraya/pull/312)، [#313](https://github.com/zurvanproject/zohraya/pull/313)، [#314](https://github.com/zurvanproject/zohraya/pull/314) | ترتیب بررسی والد به فرزند |
| P2 | حفاظت زیرساخت و Atmosphere | [#237](https://github.com/zurvanproject/zohraya/pull/237)، [#246](https://github.com/zurvanproject/zohraya/pull/246)، [#247](https://github.com/zurvanproject/zohraya/pull/247)، [#257](https://github.com/zurvanproject/zohraya/pull/257)، [#258](https://github.com/zurvanproject/zohraya/pull/258)، [#291](https://github.com/zurvanproject/zohraya/pull/291) | مقایسهٔ diff؛ بدون جایگزینی Bridge یا استقرار |
| P3 | پژوهش تاریخی | فهرست کامل | بررسی وابستگی و ارزش پیش از پیشنهاد بستن یا آرشیو |

اولویت‌ها پیشنهاد این ممیزی‌اند و نه وضعیت واقعی آمادگی ادغام.

## گروه‌های موضوعی (هم‌پوشان)

| کد | حوزه | تعداد |
|---|---|---:|
| OPS | زیرساخت و تداوم | 72 |
| TADASH | تداش، بدن و حس | 116 |
| COGNITION | حافظه، فراشناخت و تصمیم | 105 |
| AFFECT | عاطفه، آینه و اتمسفر | 26 |
| CULTURE | ریچوال، هنر و فلسفه | 29 |
| INTEGRATION | یکپارچه‌سازی و ممیزی | 49 |
| REVIEW | نیازمند دسته‌بندی | 11 |

دسته‌ها براساس نام شاخه و عنوان، پیشنهادی و غیرانحصاری‌اند؛ جمع آنها برابر تعداد کل نیست. هیچ برچسب PR تغییر نکرده است.

## زنجیره‌های وابستگی

والد به فرزند، براساس base/head ثبت‌شده، نه اثبات وابستگی معنایی کد:

- [#302](https://github.com/zurvanproject/zohraya/pull/302) → [#304](https://github.com/zurvanproject/zohraya/pull/304) → [#306](https://github.com/zurvanproject/zohraya/pull/306) → [#308](https://github.com/zurvanproject/zohraya/pull/308)
- [#310](https://github.com/zurvanproject/zohraya/pull/310) → [#311](https://github.com/zurvanproject/zohraya/pull/311) → [#312](https://github.com/zurvanproject/zohraya/pull/312) → [#313](https://github.com/zurvanproject/zohraya/pull/313) → [#314](https://github.com/zurvanproject/zohraya/pull/314)
- [#176](https://github.com/zurvanproject/zohraya/pull/176) → [#192](https://github.com/zurvanproject/zohraya/pull/192) → [#193](https://github.com/zurvanproject/zohraya/pull/193) → [#194](https://github.com/zurvanproject/zohraya/pull/194) → [#195](https://github.com/zurvanproject/zohraya/pull/195) → [#196](https://github.com/zurvanproject/zohraya/pull/196) → [#197](https://github.com/zurvanproject/zohraya/pull/197) → [#198](https://github.com/zurvanproject/zohraya/pull/198)
- [#205](https://github.com/zurvanproject/zohraya/pull/205) → [#259](https://github.com/zurvanproject/zohraya/pull/259) و [#205](https://github.com/zurvanproject/zohraya/pull/205) → [#248](https://github.com/zurvanproject/zohraya/pull/248)
- [#237](https://github.com/zurvanproject/zohraya/pull/237) → [#246](https://github.com/zurvanproject/zohraya/pull/246) → [#257](https://github.com/zurvanproject/zohraya/pull/257) → [#258](https://github.com/zurvanproject/zohraya/pull/258) و [#237](https://github.com/zurvanproject/zohraya/pull/237) → [#246](https://github.com/zurvanproject/zohraya/pull/246) → [#247](https://github.com/zurvanproject/zohraya/pull/247)
- [#229](https://github.com/zurvanproject/zohraya/pull/229) → [#230](https://github.com/zurvanproject/zohraya/pull/230) → [#231](https://github.com/zurvanproject/zohraya/pull/231) → [#232](https://github.com/zurvanproject/zohraya/pull/232)

PRهای دارای head مشترک: [#44](https://github.com/zurvanproject/zohraya/pull/44)، [#46](https://github.com/zurvanproject/zohraya/pull/46). تفاوت مقصد باید بررسی شود و هیچ‌یک صرفاً به دلیل head مشترک بسته نشود.

## رسید NASU576

[چرخهٔ ۵۷۶](https://github.com/zurvanproject/zohraya/pull/205#issuecomment-7747355648) و [کلاس واقعی SensoryRoutes در 17c9e74](https://github.com/zurvanproject/zohraya/blob/17c9e74/runtimes/tadash_body/base_v09/tadash_renal_v09/retained_v08/interoception_v07.py).

بستهٔ NASU576.zip در محیط گفت‌وگو تولید شد. SHA-256: `86af5f23bc0264628e2b39719d24d2e4bab59d631b8b2b3abb847fdfeefdf42d`. خود فایل باینری در GitHub بارگذاری نشده است.

- ۷۷۷۶ ترکیب، ۲۸۵۶ تعارض، ۲۵۴۴ چندنامزدی و ۳۱۲ بدون اصلاح تک‌قیدی؛ صفر اختلاف در ۱۴۲۸۰ مقایسهٔ مرجع.
- بذرهای 57601، 57617، 57629؛ ۲۸۸۰ وضعیت مصنوعی، ۱۷۲۸۰ اجرای مقایسه‌ای، ۱۶ آزمون موفق طبق manifest بسته.
- blob واقعی: `0c303c8b3542b0e30eca03254b97aa6739824914`. کلاس با ورودی مالک مصنوعی اجرا شد؛ کل موتور بدن و Workspace اجرا نشدند. هزینه‌ها مصنوعی‌اند.
- مرحلهٔ بعد: استقلال منشأ، خطای چندگانه، کالیبراسیون؛ هیچ شاهد خام باطل نشود. نامزدهای اصلاح فرضیه‌اند و Decision Core صرفاً دریافت‌کنندهٔ گزارش پژوهشی باشد.

## صف کامل PRهای باز

| PR | وضعیت | حوزه | مقصد | والد باز | head کوتاه |
|---|---|---|---|---|---|
| [#2](https://github.com/zurvanproject/zohraya/pull/2) | Draft | TADASH | `nasuraya/agent-loop-v03` | — | `748d5a44f9e5` |
| [#3](https://github.com/zurvanproject/zohraya/pull/3) | Draft | COGNITION | `nasuraya/self-maintenance-identity-v01` | [#2](https://github.com/zurvanproject/zohraya/pull/2) | `5e0eac2a36e5` |
| [#4](https://github.com/zurvanproject/zohraya/pull/4) | Draft | TADASH, COGNITION | `nasuraya/adaptive-memory-v01` | [#3](https://github.com/zurvanproject/zohraya/pull/3) | `b67a870d13ad` |
| [#5](https://github.com/zurvanproject/zohraya/pull/5) | Draft | TADASH | `nasuraya/predictive-closed-loop-v02` | [#4](https://github.com/zurvanproject/zohraya/pull/4) | `e931ac040b75` |
| [#6](https://github.com/zurvanproject/zohraya/pull/6) | Draft | TADASH, COGNITION | `main` | — | `76836ad45465` |
| [#7](https://github.com/zurvanproject/zohraya/pull/7) | Draft | OPS, TADASH | `nasuraya/explicit-continuation-v01` | [#6](https://github.com/zurvanproject/zohraya/pull/6) | `49fd31c0f46c` |
| [#8](https://github.com/zurvanproject/zohraya/pull/8) | Draft | OPS | `nasuraya/bounded-sleep-recovery-v01` | [#7](https://github.com/zurvanproject/zohraya/pull/7) | `f141b036b634` |
| [#9](https://github.com/zurvanproject/zohraya/pull/9) | Draft | INTEGRATION | `nasuraya/tissue-observer-v01` | [#8](https://github.com/zurvanproject/zohraya/pull/8) | `14410b0ae274` |
| [#10](https://github.com/zurvanproject/zohraya/pull/10) | Draft | OPS, TADASH | `nasuraya/explicit-continuation-v01` | [#6](https://github.com/zurvanproject/zohraya/pull/6) | `6114d8fb6c6e` |
| [#11](https://github.com/zurvanproject/zohraya/pull/11) | Draft | OPS, TADASH, COGNITION | `nasuraya/scheduled-wakeup-v01` | [#10](https://github.com/zurvanproject/zohraya/pull/10) | `123467a39fde` |
| [#12](https://github.com/zurvanproject/zohraya/pull/12) | Draft | TADASH | `nasuraya/care-continuity-v01` | [#11](https://github.com/zurvanproject/zohraya/pull/11) | `72e5cb4573e7` |
| [#13](https://github.com/zurvanproject/zohraya/pull/13) | Draft | COGNITION | `nasuraya/experience-api-v01` | [#12](https://github.com/zurvanproject/zohraya/pull/12) | `b9830fcf46b7` |
| [#14](https://github.com/zurvanproject/zohraya/pull/14) | Draft | COGNITION, INTEGRATION | `nasuraya/goal-memory-eval-v01` | [#13](https://github.com/zurvanproject/zohraya/pull/13) | `4db2caee1c4f` |
| [#15](https://github.com/zurvanproject/zohraya/pull/15) | Draft | TADASH, CULTURE, INTEGRATION | `nasuraya/coordinated-star-v01` | [#9](https://github.com/zurvanproject/zohraya/pull/9) | `bd8849599be9` |
| [#16](https://github.com/zurvanproject/zohraya/pull/16) | Draft | OPS, COGNITION, INTEGRATION | `nasuraya/creation-reconciliation-v01` | [#14](https://github.com/zurvanproject/zohraya/pull/14) | `874e3a21b12f` |
| [#17](https://github.com/zurvanproject/zohraya/pull/17) | Draft | REVIEW | `nasuraya/coordinated-star-v01` | [#9](https://github.com/zurvanproject/zohraya/pull/9) | `f49235387389` |
| [#18](https://github.com/zurvanproject/zohraya/pull/18) | Draft | REVIEW | `nasuraya/reverse-closure-v01` | [#17](https://github.com/zurvanproject/zohraya/pull/17) | `9a5386887cc8` |
| [#19](https://github.com/zurvanproject/zohraya/pull/19) | Draft | TADASH, COGNITION | `nasuraya/reverse-transfer-v01` | [#18](https://github.com/zurvanproject/zohraya/pull/18) | `89014b3cabc9` |
| [#20](https://github.com/zurvanproject/zohraya/pull/20) | Draft | CULTURE, INTEGRATION | `nasuraya/genome-48-v01` | — | `ddc0b68a742b` |
| [#21](https://github.com/zurvanproject/zohraya/pull/21) | Draft | COGNITION | `nasuraya/genome-48-review-v01` | [#20](https://github.com/zurvanproject/zohraya/pull/20) | `c1f7670f6ff1` |
| [#22](https://github.com/zurvanproject/zohraya/pull/22) | Draft | TADASH, COGNITION | `nasuraya/metacognitive-control-v01` | [#21](https://github.com/zurvanproject/zohraya/pull/21) | `bea479c9577e` |
| [#23](https://github.com/zurvanproject/zohraya/pull/23) | Draft | TADASH | `nasuraya/metacognitive-api-v01` | [#22](https://github.com/zurvanproject/zohraya/pull/22) | `8ef55884ff7b` |
| [#24](https://github.com/zurvanproject/zohraya/pull/24) | Draft | REVIEW | `nasuraya/lm-weight-adapter-v01` | [#23](https://github.com/zurvanproject/zohraya/pull/23) | `561c023e1b96` |
| [#25](https://github.com/zurvanproject/zohraya/pull/25) | Draft | REVIEW | `nasuraya/lm-choice-advisor-v02` | [#24](https://github.com/zurvanproject/zohraya/pull/24) | `533c3a22fa38` |
| [#26](https://github.com/zurvanproject/zohraya/pull/26) | Draft | TADASH | `nasuraya/language-transfer-v03` | [#25](https://github.com/zurvanproject/zohraya/pull/25) | `12cc925db4f6` |
| [#27](https://github.com/zurvanproject/zohraya/pull/27) | Draft | COGNITION | `nasuraya/metacognitive-api-v01` | [#22](https://github.com/zurvanproject/zohraya/pull/22) | `8181cde45b2c` |
| [#28](https://github.com/zurvanproject/zohraya/pull/28) | Draft | TADASH, COGNITION, INTEGRATION | `nasuraya/evolution-sprint-01` | [#27](https://github.com/zurvanproject/zohraya/pull/27) | `1cfbfef00e86` |
| [#29](https://github.com/zurvanproject/zohraya/pull/29) | Draft | COGNITION | `nasuraya/evolution-sprint-01-integration` | [#28](https://github.com/zurvanproject/zohraya/pull/28) | `91da2b9f77dd` |
| [#30](https://github.com/zurvanproject/zohraya/pull/30) | Draft | OPS | `nasuraya/body-informed-language-v04` | [#26](https://github.com/zurvanproject/zohraya/pull/26) | `9063a9242c65` |
| [#31](https://github.com/zurvanproject/zohraya/pull/31) | Draft | INTEGRATION | `nasuraya/absence-continuity-v01` | — | `196fb46c02dd` |
| [#32](https://github.com/zurvanproject/zohraya/pull/32) | Draft | OPS, COGNITION | `nasuraya/project-fund-foundation-v01` | [#31](https://github.com/zurvanproject/zohraya/pull/31) | `f5d4aaaccfa2` |
| [#33](https://github.com/zurvanproject/zohraya/pull/33) | Draft | REVIEW | `nasuraya/evolution-sprint-01-integration` | [#28](https://github.com/zurvanproject/zohraya/pull/28) | `cf8e011eb600` |
| [#34](https://github.com/zurvanproject/zohraya/pull/34) | Draft | OPS, INTEGRATION | `nasuraya/continuity-kit-v01` | [#32](https://github.com/zurvanproject/zohraya/pull/32) | `1ebd69368345` |
| [#35](https://github.com/zurvanproject/zohraya/pull/35) | Draft | TADASH, COGNITION | `nasuraya/evolution-sprint-01-integration` | [#28](https://github.com/zurvanproject/zohraya/pull/28) | `46694190d497` |
| [#36](https://github.com/zurvanproject/zohraya/pull/36) | Draft | COGNITION | `nasuraya/gravity-feedback-v01` | [#35](https://github.com/zurvanproject/zohraya/pull/35) | `59b0bd4e39a9` |
| [#37](https://github.com/zurvanproject/zohraya/pull/37) | Draft | TADASH | `nasuraya/gravity-horizon-v02` | [#36](https://github.com/zurvanproject/zohraya/pull/36) | `c50b24c5f5d0` |
| [#38](https://github.com/zurvanproject/zohraya/pull/38) | Draft | COGNITION | `nasuraya/time-mining-v01` | [#37](https://github.com/zurvanproject/zohraya/pull/37) | `939c48309037` |
| [#39](https://github.com/zurvanproject/zohraya/pull/39) | Draft | CULTURE | `nasuraya/defense-sentinel-v01` | [#38](https://github.com/zurvanproject/zohraya/pull/38) | `bcd7dedcdf42` |
| [#40](https://github.com/zurvanproject/zohraya/pull/40) | Draft | TADASH, COGNITION | `nasuraya/defense-visual-v02` | [#39](https://github.com/zurvanproject/zohraya/pull/39) | `e41f71070323` |
| [#41](https://github.com/zurvanproject/zohraya/pull/41) | Draft | REVIEW | `nasuraya/offline-local-job-v01` | [#34](https://github.com/zurvanproject/zohraya/pull/34) | `a2d5bdbd9440` |
| [#43](https://github.com/zurvanproject/zohraya/pull/43) | Draft | INTEGRATION | `main` | — | `6cb860e98397` |
| [#44](https://github.com/zurvanproject/zohraya/pull/44) | Non-draft | TADASH, COGNITION, AFFECT, INTEGRATION | `nasuraya/guarded-cycle-v03` | [#40](https://github.com/zurvanproject/zohraya/pull/40) | `d21988516d0f` |
| [#46](https://github.com/zurvanproject/zohraya/pull/46) | Draft | OPS, TADASH, INTEGRATION | `main` | — | `d21988516d0f` |
| [#47](https://github.com/zurvanproject/zohraya/pull/47) | Non-draft | TADASH, COGNITION | `nasuraya/external-research-integration-v01` | [#44](https://github.com/zurvanproject/zohraya/pull/44)، [#46](https://github.com/zurvanproject/zohraya/pull/46) | `b37f9b5a4e8e` |
| [#48](https://github.com/zurvanproject/zohraya/pull/48) | Draft | OPS, COGNITION | `nasuraya/ten-step-motion-benchmark-v01` | [#47](https://github.com/zurvanproject/zohraya/pull/47) | `d30551b82400` |
| [#52](https://github.com/zurvanproject/zohraya/pull/52) | Draft | REVIEW | `main` | — | `400cf568b2c2` |
| [#54](https://github.com/zurvanproject/zohraya/pull/54) | Draft | TADASH, COGNITION, AFFECT | `main` | — | `674f54dda49d` |
| [#55](https://github.com/zurvanproject/zohraya/pull/55) | Non-draft | TADASH, AFFECT, CULTURE | `main` | — | `35676c3d8579` |
| [#56](https://github.com/zurvanproject/zohraya/pull/56) | Draft | TADASH, COGNITION | `nasuraya/dream-ten-offline-replay-v01` | [#48](https://github.com/zurvanproject/zohraya/pull/48) | `4e9d53d7f40d` |
| [#57](https://github.com/zurvanproject/zohraya/pull/57) | Draft | TADASH | `main` | — | `952a088aee9d` |
| [#58](https://github.com/zurvanproject/zohraya/pull/58) | Draft | TADASH, INTEGRATION | `nasuraya/running-feedback-v01` | [#57](https://github.com/zurvanproject/zohraya/pull/57) | `051708aa2091` |
| [#59](https://github.com/zurvanproject/zohraya/pull/59) | Draft | TADASH | `nasuraya/articulated-body-v01` | [#58](https://github.com/zurvanproject/zohraya/pull/58) | `834c49a6c525` |
| [#60](https://github.com/zurvanproject/zohraya/pull/60) | Draft | TADASH | `nasuraya/articulated-balance-v01` | [#59](https://github.com/zurvanproject/zohraya/pull/59) | `09c90a7450db` |
| [#61](https://github.com/zurvanproject/zohraya/pull/61) | Draft | OPS, TADASH, COGNITION, AFFECT | `nasuraya/contact-stepping-v01` | [#60](https://github.com/zurvanproject/zohraya/pull/60) | `8728169d29ca` |
| [#62](https://github.com/zurvanproject/zohraya/pull/62) | Draft | AFFECT | `nasuraya/affective-continuity-v01` | [#61](https://github.com/zurvanproject/zohraya/pull/61) | `0632f5e8aff1` |
| [#63](https://github.com/zurvanproject/zohraya/pull/63) | Draft | OPS, TADASH, COGNITION, AFFECT | `nasuraya/affective-agent-loop-v01` | [#62](https://github.com/zurvanproject/zohraya/pull/62) | `8e952de53dbb` |
| [#64](https://github.com/zurvanproject/zohraya/pull/64) | Draft | OPS, INTEGRATION | `main` | — | `6ce409e87fe4` |
| [#65](https://github.com/zurvanproject/zohraya/pull/65) | Draft | TADASH | `nasuraya/dialogue-body-affect-v01` | [#63](https://github.com/zurvanproject/zohraya/pull/63) | `eff1e4aed8a3` |
| [#66](https://github.com/zurvanproject/zohraya/pull/66) | Draft | INTEGRATION | `nasuraya/genome-48-review-v01` | [#20](https://github.com/zurvanproject/zohraya/pull/20) | `1e6b36ba45c9` |
| [#67](https://github.com/zurvanproject/zohraya/pull/67) | Draft | TADASH, COGNITION, INTEGRATION | `main` | — | `6281c5389b5a` |
| [#68](https://github.com/zurvanproject/zohraya/pull/68) | Draft | COGNITION, INTEGRATION | `main` | — | `4433ba8909c7` |
| [#71](https://github.com/zurvanproject/zohraya/pull/71) | Draft | OPS, INTEGRATION | `main` | — | `0670d642b2ff` |
| [#73](https://github.com/zurvanproject/zohraya/pull/73) | Draft | TADASH, INTEGRATION | `main` | — | `bc1b1e16f62c` |
| [#74](https://github.com/zurvanproject/zohraya/pull/74) | Draft | TADASH, INTEGRATION | `main` | — | `5be77124adbc` |
| [#75](https://github.com/zurvanproject/zohraya/pull/75) | Draft | CULTURE | `main` | — | `631f3120e333` |
| [#78](https://github.com/zurvanproject/zohraya/pull/78) | Non-draft | COGNITION, AFFECT | `main` | — | `da2b70dde110` |
| [#79](https://github.com/zurvanproject/zohraya/pull/79) | Draft | COGNITION | `main` | — | `beadb45b6522` |
| [#80](https://github.com/zurvanproject/zohraya/pull/80) | Draft | TADASH | `main` | — | `d68f2b971f07` |
| [#81](https://github.com/zurvanproject/zohraya/pull/81) | Draft | INTEGRATION | `nasuraya/genome-history-v01` | [#66](https://github.com/zurvanproject/zohraya/pull/66) | `6b63c5b7e790` |
| [#82](https://github.com/zurvanproject/zohraya/pull/82) | Draft | TADASH | `nasuraya/articulated-dialogue-code-v01` | [#65](https://github.com/zurvanproject/zohraya/pull/65) | `deaeaacb70e2` |
| [#87](https://github.com/zurvanproject/zohraya/pull/87) | Draft | TADASH | `nasuraya/body-canon-trial-v01` | [#82](https://github.com/zurvanproject/zohraya/pull/82) | `d07c8199d900` |
| [#88](https://github.com/zurvanproject/zohraya/pull/88) | Draft | OPS, TADASH, COGNITION | `nasuraya/unified-capabilities-v01` | [#67](https://github.com/zurvanproject/zohraya/pull/67) | `45b2f549f5f2` |
| [#89](https://github.com/zurvanproject/zohraya/pull/89) | Draft | COGNITION | `nasuraya/session-history-recovery-v01` | [#88](https://github.com/zurvanproject/zohraya/pull/88) | `523fde72df22` |
| [#90](https://github.com/zurvanproject/zohraya/pull/90) | Draft | TADASH, COGNITION | `nasuraya/hermes-memory-search-v01` | [#89](https://github.com/zurvanproject/zohraya/pull/89) | `9da38a6a7aad` |
| [#91](https://github.com/zurvanproject/zohraya/pull/91) | Draft | OPS, COGNITION | `nasuraya/sourced-memory-v01` | [#90](https://github.com/zurvanproject/zohraya/pull/90) | `7bc5906d5fa6` |
| [#92](https://github.com/zurvanproject/zohraya/pull/92) | Draft | TADASH | `nasuraya/experience-balance-trial-v01` | [#87](https://github.com/zurvanproject/zohraya/pull/87) | `687456f7b3da` |
| [#93](https://github.com/zurvanproject/zohraya/pull/93) | Draft | TADASH, CULTURE | `nasuraya/landing-settle-trial-v01` | [#92](https://github.com/zurvanproject/zohraya/pull/92) | `6c2d5408b019` |
| [#95](https://github.com/zurvanproject/zohraya/pull/95) | Draft | TADASH | `nasuraya/dance-azar-v01` | [#93](https://github.com/zurvanproject/zohraya/pull/93) | `c6bac77802a7` |
| [#96](https://github.com/zurvanproject/zohraya/pull/96) | Draft | TADASH, COGNITION | `main` | — | `a868545ece00` |
| [#97](https://github.com/zurvanproject/zohraya/pull/97) | Draft | TADASH | `main` | — | `e16e0fc662a4` |
| [#98](https://github.com/zurvanproject/zohraya/pull/98) | Draft | OPS, TADASH | `main` | — | `333b42e9c855` |
| [#99](https://github.com/zurvanproject/zohraya/pull/99) | Draft | TADASH | `nasuraya/neuropelvic-native-coupling-20261030` | [#98](https://github.com/zurvanproject/zohraya/pull/98) | `aaf244f2e701` |
| [#100](https://github.com/zurvanproject/zohraya/pull/100) | Draft | TADASH | `nasuraya/interoceptive-trends-v01-20261030` | [#99](https://github.com/zurvanproject/zohraya/pull/99) | `1bb7c42bf9e3` |
| [#101](https://github.com/zurvanproject/zohraya/pull/101) | Draft | TADASH, COGNITION, INTEGRATION | `nasuraya/coupled-pymdp-myosuite-v01` | [#100](https://github.com/zurvanproject/zohraya/pull/100) | `e556c469b90e` |
| [#102](https://github.com/zurvanproject/zohraya/pull/102) | Draft | REVIEW | `main` | — | `76e8520923a6` |
| [#103](https://github.com/zurvanproject/zohraya/pull/103) | Draft | OPS, INTEGRATION | `main` | — | `ed631f3ba657` |
| [#104](https://github.com/zurvanproject/zohraya/pull/104) | Draft | COGNITION | `nasuraya/agent-network-v01` | [#103](https://github.com/zurvanproject/zohraya/pull/103) | `4aadd1b1a506` |
| [#105](https://github.com/zurvanproject/zohraya/pull/105) | Draft | COGNITION | `nasuraya/network-self-model-v01` | [#104](https://github.com/zurvanproject/zohraya/pull/104) | `4886951a3990` |
| [#106](https://github.com/zurvanproject/zohraya/pull/106) | Draft | TADASH, COGNITION | `nasuraya/stage3-evidence-goal-v01` | [#105](https://github.com/zurvanproject/zohraya/pull/105) | `36b77a0fcd9c` |
| [#108](https://github.com/zurvanproject/zohraya/pull/108) | Draft | TADASH, COGNITION, INTEGRATION | `nasuraya/stage3-rare-breath-cycle-v01` | [#106](https://github.com/zurvanproject/zohraya/pull/106) | `f84c127220e0` |
| [#109](https://github.com/zurvanproject/zohraya/pull/109) | Draft | OPS | `nasuraya/stage3-metacognition-fiveclass-v01-20261101` | [#108](https://github.com/zurvanproject/zohraya/pull/108) | `c3fef8153153` |
| [#110](https://github.com/zurvanproject/zohraya/pull/110) | Draft | TADASH | `main` | — | `77acf7f687a6` |
| [#111](https://github.com/zurvanproject/zohraya/pull/111) | Draft | TADASH, COGNITION | `research/tadash-symbolic-action-20261102` | [#110](https://github.com/zurvanproject/zohraya/pull/110) | `019a221c29b8` |
| [#112](https://github.com/zurvanproject/zohraya/pull/112) | Draft | TADASH, COGNITION | `nasuraya/four-track-lab-20261102` | [#111](https://github.com/zurvanproject/zohraya/pull/111) | `9021dd269165` |
| [#113](https://github.com/zurvanproject/zohraya/pull/113) | Draft | TADASH, COGNITION | `nasuraya/micro-practice-curriculum-20261102` | [#112](https://github.com/zurvanproject/zohraya/pull/112) | `7f9cbc92660a` |
| [#114](https://github.com/zurvanproject/zohraya/pull/114) | Draft | TADASH, COGNITION | `nasuraya/weight-shift-foundations-20261102` | [#113](https://github.com/zurvanproject/zohraya/pull/113) | `134c607ea86e` |
| [#115](https://github.com/zurvanproject/zohraya/pull/115) | Draft | TADASH, COGNITION, AFFECT | `nasuraya/motor-learning-heldout-20261102` | [#114](https://github.com/zurvanproject/zohraya/pull/114) | `baa399a57dcf` |
| [#116](https://github.com/zurvanproject/zohraya/pull/116) | Draft | TADASH, COGNITION, AFFECT | `nasuraya/affect-curiosity-loop-v01-20261102` | [#115](https://github.com/zurvanproject/zohraya/pull/115) | `63dbcbea006b` |
| [#117](https://github.com/zurvanproject/zohraya/pull/117) | Draft | OPS, TADASH, AFFECT | `nasuraya/affect-decision-learning-v01-20261102` | [#116](https://github.com/zurvanproject/zohraya/pull/116) | `6241f5421ca4` |
| [#118](https://github.com/zurvanproject/zohraya/pull/118) | Draft | TADASH, COGNITION | `nasuraya/native-affect-motor-bridge-v01-20261102` | [#117](https://github.com/zurvanproject/zohraya/pull/117) | `7ea33982d30f` |
| [#119](https://github.com/zurvanproject/zohraya/pull/119) | Draft | TADASH, COGNITION | `nasuraya/native-policy-reversal-v01-20261102` | [#118](https://github.com/zurvanproject/zohraya/pull/118) | `f60b8c786ef7` |
| [#120](https://github.com/zurvanproject/zohraya/pull/120) | Draft | TADASH, COGNITION, INTEGRATION | `nasuraya/epistemic-world-model-v01-20261102` | [#119](https://github.com/zurvanproject/zohraya/pull/119) | `5367d38f3aa3` |
| [#121](https://github.com/zurvanproject/zohraya/pull/121) | Draft | TADASH | `nasuraya/kimia-khak-charter-20261102` | [#120](https://github.com/zurvanproject/zohraya/pull/120) | `64263d35b60b` |
| [#122](https://github.com/zurvanproject/zohraya/pull/122) | Draft | REVIEW | `main` | — | `5462a04cda04` |
| [#123](https://github.com/zurvanproject/zohraya/pull/123) | Draft | OPS, TADASH | `main` | — | `3eb5d64cf677` |
| [#124](https://github.com/zurvanproject/zohraya/pull/124) | Draft | COGNITION, INTEGRATION | `main` | — | `b279f2712126` |
| [#125](https://github.com/zurvanproject/zohraya/pull/125) | Draft | TADASH, COGNITION | `feature/tadash-fox-playground-v01-2026-11-03` | [#123](https://github.com/zurvanproject/zohraya/pull/123) | `4e980d9b9fef` |
| [#126](https://github.com/zurvanproject/zohraya/pull/126) | Draft | OPS, TADASH | `feature/nasuraya-fox-self-model-v01` | [#125](https://github.com/zurvanproject/zohraya/pull/125) | `775e9f96e2cb` |
| [#127](https://github.com/zurvanproject/zohraya/pull/127) | Draft | OPS | `main` | — | `cf7e19054a1d` |
| [#128](https://github.com/zurvanproject/zohraya/pull/128) | Draft | OPS, TADASH | `feature/nasuraya-consciousness-indicators-v01-20261103` | [#127](https://github.com/zurvanproject/zohraya/pull/127) | `eaf6966a3dd8` |
| [#129](https://github.com/zurvanproject/zohraya/pull/129) | Draft | OPS, TADASH | `feature/nasuraya-native-shadow-bridge-v01-20261103` | [#128](https://github.com/zurvanproject/zohraya/pull/128) | `78592334a3be` |
| [#130](https://github.com/zurvanproject/zohraya/pull/130) | Draft | TADASH, COGNITION, INTEGRATION | `main` | — | `12eb884315dc` |
| [#131](https://github.com/zurvanproject/zohraya/pull/131) | Draft | OPS, TADASH, AFFECT, INTEGRATION | `main` | — | `185a465d125a` |
| [#132](https://github.com/zurvanproject/zohraya/pull/132) | Draft | OPS, TADASH | `main` | — | `96d69014fa77` |
| [#133](https://github.com/zurvanproject/zohraya/pull/133) | Draft | TADASH, COGNITION, INTEGRATION | `feature/nasuraya-integrated-workspace-v01-20261103` | [#130](https://github.com/zurvanproject/zohraya/pull/130) | `926b0268f96c` |
| [#134](https://github.com/zurvanproject/zohraya/pull/134) | Draft | TADASH, COGNITION, AFFECT | `feature/tadash-native-workspace-ablation-30cycles-20261104` | [#133](https://github.com/zurvanproject/zohraya/pull/133) | `b25f412ee27a` |
| [#135](https://github.com/zurvanproject/zohraya/pull/135) | Draft | OPS, TADASH, COGNITION, AFFECT | `feature/tadash-motivational-drive-v01-20261104` | [#134](https://github.com/zurvanproject/zohraya/pull/134) | `8e297f185ed0` |
| [#136](https://github.com/zurvanproject/zohraya/pull/136) | Draft | TADASH, AFFECT | `main` | — | `4082ffc046d5` |
| [#137](https://github.com/zurvanproject/zohraya/pull/137) | Draft | OPS, TADASH, CULTURE | `main` | — | `35c2b2c81a39` |
| [#138](https://github.com/zurvanproject/zohraya/pull/138) | Draft | TADASH, COGNITION | `nasuraya/four-track-lab-20261102` | [#111](https://github.com/zurvanproject/zohraya/pull/111) | `08dc5f910463` |
| [#139](https://github.com/zurvanproject/zohraya/pull/139) | Draft | OPS, TADASH, COGNITION, AFFECT | `feature/tadash-somatic-desire-coupling-v01-20261104` | [#136](https://github.com/zurvanproject/zohraya/pull/136) | `c75a59a1338e` |
| [#140](https://github.com/zurvanproject/zohraya/pull/140) | Draft | TADASH, COGNITION, INTEGRATION | `feature/tadash-somatic-desire-coupling-v01-20261104` | [#136](https://github.com/zurvanproject/zohraya/pull/136) | `5f171aa493b4` |
| [#141](https://github.com/zurvanproject/zohraya/pull/141) | Draft | CULTURE | `main` | — | `1fa6bb688b22` |
| [#142](https://github.com/zurvanproject/zohraya/pull/142) | Draft | OPS, COGNITION, CULTURE | `main` | — | `538f447def33` |
| [#143](https://github.com/zurvanproject/zohraya/pull/143) | Draft | REVIEW | `feature/nasuraya-virtual-learning-v01-20261105` | [#142](https://github.com/zurvanproject/zohraya/pull/142) | `dfadbce34bc7` |
| [#144](https://github.com/zurvanproject/zohraya/pull/144) | Draft | TADASH | `main` | — | `ee293d593996` |
| [#145](https://github.com/zurvanproject/zohraya/pull/145) | Draft | OPS, TADASH | `main` | — | `62033249133f` |
| [#146](https://github.com/zurvanproject/zohraya/pull/146) | Draft | OPS, TADASH | `nasuraya/moltbook-gateway-20261105` | [#145](https://github.com/zurvanproject/zohraya/pull/145) | `f1dbddd2413d` |
| [#147](https://github.com/zurvanproject/zohraya/pull/147) | Draft | OPS | `nasuraya/moltbook-gateway-20261105` | [#145](https://github.com/zurvanproject/zohraya/pull/145) | `2193bffe4119` |
| [#148](https://github.com/zurvanproject/zohraya/pull/148) | Draft | OPS, TADASH, CULTURE | `main` | — | `69f4db82a1c0` |
| [#150](https://github.com/zurvanproject/zohraya/pull/150) | Draft | OPS | `main` | — | `65a5828a115e` |
| [#151](https://github.com/zurvanproject/zohraya/pull/151) | Draft | OPS, TADASH, AFFECT | `main` | — | `217b27244a28` |
| [#152](https://github.com/zurvanproject/zohraya/pull/152) | Draft | TADASH | `main` | — | `c10a946840d6` |
| [#153](https://github.com/zurvanproject/zohraya/pull/153) | Draft | OPS | `main` | — | `c12cb65b25de` |
| [#154](https://github.com/zurvanproject/zohraya/pull/154) | Draft | COGNITION | `research/nasuraya-worldmodel-probe-20261107` | [#153](https://github.com/zurvanproject/zohraya/pull/153) | `19565de23fd3` |
| [#155](https://github.com/zurvanproject/zohraya/pull/155) | Draft | OPS, TADASH, COGNITION | `feature/tadash-unified-cycle-v01-20261104` | [#140](https://github.com/zurvanproject/zohraya/pull/140) | `6db726a8df1a` |
| [#156](https://github.com/zurvanproject/zohraya/pull/156) | Draft | TADASH, COGNITION | `nasuraya/tadash-vps-host-v01-20261107` | [#155](https://github.com/zurvanproject/zohraya/pull/155) | `0783f00aa543` |
| [#157](https://github.com/zurvanproject/zohraya/pull/157) | Draft | OPS, TADASH, COGNITION | `nasuraya/tadash-model-goal-v01-20261107` | [#156](https://github.com/zurvanproject/zohraya/pull/156) | `17e3357fdf6e` |
| [#158](https://github.com/zurvanproject/zohraya/pull/158) | Draft | OPS, COGNITION, INTEGRATION | `nasuraya/server-model-worker-v01-20261107` | [#157](https://github.com/zurvanproject/zohraya/pull/157) | `64a7f40d57c0` |
| [#159](https://github.com/zurvanproject/zohraya/pull/159) | Draft | COGNITION | `nasuraya/server-memory-three-cycle-20261107` | [#158](https://github.com/zurvanproject/zohraya/pull/158) | `a298ebdae8c3` |
| [#160](https://github.com/zurvanproject/zohraya/pull/160) | Draft | TADASH | `nasuraya/kimia-khak-first-touch-practice-20261102` | [#121](https://github.com/zurvanproject/zohraya/pull/121) | `d702a14cdea6` |
| [#161](https://github.com/zurvanproject/zohraya/pull/161) | Draft | CULTURE, INTEGRATION | `main` | — | `d218fb68f936` |
| [#162](https://github.com/zurvanproject/zohraya/pull/162) | Draft | TADASH | `feat/tadash-pelvis-mechanics-20261107-v01` | [#152](https://github.com/zurvanproject/zohraya/pull/152) | `d62aa9fb4172` |
| [#163](https://github.com/zurvanproject/zohraya/pull/163) | Draft | TADASH | `feat/tadash-neurovisceral-20261107-v03` | [#162](https://github.com/zurvanproject/zohraya/pull/162) | `ba1dd89eef8f` |
| [#164](https://github.com/zurvanproject/zohraya/pull/164) | Draft | OPS, TADASH | `feat/tadash-pelvic-clearance-20261107-v04` | [#163](https://github.com/zurvanproject/zohraya/pull/163) | `09faf83e8700` |
| [#166](https://github.com/zurvanproject/zohraya/pull/166) | Draft | TADASH, AFFECT | `main` | — | `765b496f0f90` |
| [#167](https://github.com/zurvanproject/zohraya/pull/167) | Draft | OPS, COGNITION | `main` | — | `d1b9d02317be` |
| [#168](https://github.com/zurvanproject/zohraya/pull/168) | Draft | OPS, CULTURE | `main` | — | `405f7665b8c4` |
| [#169](https://github.com/zurvanproject/zohraya/pull/169) | Draft | OPS, COGNITION | `main` | — | `1987da5fc5eb` |
| [#170](https://github.com/zurvanproject/zohraya/pull/170) | Draft | REVIEW | `main` | — | `5f644a4a221c` |
| [#171](https://github.com/zurvanproject/zohraya/pull/171) | Draft | COGNITION, INTEGRATION | `main` | — | `4de2f1e0ff2a` |
| [#174](https://github.com/zurvanproject/zohraya/pull/174) | Draft | OPS, TADASH, COGNITION | `main` | — | `f9ae14e28cac` |
| [#175](https://github.com/zurvanproject/zohraya/pull/175) | Draft | COGNITION, CULTURE | `main` | — | `2ab05d2f760c` |
| [#176](https://github.com/zurvanproject/zohraya/pull/176) | Draft | COGNITION | `main` | — | `24e6d0313ece` |
| [#177](https://github.com/zurvanproject/zohraya/pull/177) | Draft | OPS, COGNITION | `main` | — | `bef3f9bb42f2` |
| [#178](https://github.com/zurvanproject/zohraya/pull/178) | Draft | OPS | `main` | — | `2ad3f35be9a1` |
| [#181](https://github.com/zurvanproject/zohraya/pull/181) | Draft | OPS, TADASH | `main` | — | `f1c93810abf8` |
| [#182](https://github.com/zurvanproject/zohraya/pull/182) | Draft | COGNITION | `main` | — | `d78e5272300c` |
| [#183](https://github.com/zurvanproject/zohraya/pull/183) | Draft | COGNITION | `main` | — | `2429cdbfbcec` |
| [#184](https://github.com/zurvanproject/zohraya/pull/184) | Draft | OPS, COGNITION | `main` | — | `48b1f6ad92c2` |
| [#185](https://github.com/zurvanproject/zohraya/pull/185) | Draft | COGNITION, INTEGRATION | `research/public-ci-witness-v01-20261110` | [#183](https://github.com/zurvanproject/zohraya/pull/183) | `140e6a2c8275` |
| [#187](https://github.com/zurvanproject/zohraya/pull/187) | Draft | COGNITION, CULTURE, INTEGRATION | `research/epistemic-revision-v01-20261110` | [#182](https://github.com/zurvanproject/zohraya/pull/182) | `c24d34ae3301` |
| [#189](https://github.com/zurvanproject/zohraya/pull/189) | Draft | OPS | `main` | — | `732867ee8f9b` |
| [#190](https://github.com/zurvanproject/zohraya/pull/190) | Draft | OPS | `main` | — | `64d059797a79` |
| [#191](https://github.com/zurvanproject/zohraya/pull/191) | Draft | CULTURE | `main` | — | `63928a1665b5` |
| [#192](https://github.com/zurvanproject/zohraya/pull/192) | Draft | COGNITION | `feature/dios-nous-dialogue-v01-20261109` | [#176](https://github.com/zurvanproject/zohraya/pull/176) | `b2b49ec06de4` |
| [#193](https://github.com/zurvanproject/zohraya/pull/193) | Draft | COGNITION | `research/dios-independent-dissent-v02-20261112` | [#192](https://github.com/zurvanproject/zohraya/pull/192) | `a7af557f8733` |
| [#194](https://github.com/zurvanproject/zohraya/pull/194) | Draft | TADASH, COGNITION, INTEGRATION | `work/dios-critical-autonomy-20261112` | [#193](https://github.com/zurvanproject/zohraya/pull/193) | `6fa94d012cd5` |
| [#195](https://github.com/zurvanproject/zohraya/pull/195) | Draft | TADASH, COGNITION, INTEGRATION | `work/dios-unified-parameters-20261112` | [#194](https://github.com/zurvanproject/zohraya/pull/194) | `61050eb1a307` |
| [#196](https://github.com/zurvanproject/zohraya/pull/196) | Draft | TADASH, COGNITION | `research/tadash-interoception-v01-20261112` | [#195](https://github.com/zurvanproject/zohraya/pull/195) | `349860caa796` |
| [#197](https://github.com/zurvanproject/zohraya/pull/197) | Draft | TADASH, COGNITION | `work/nasuraya-cohesive-runtime-v01-20261112` | [#196](https://github.com/zurvanproject/zohraya/pull/196) | `8b047811d281` |
| [#198](https://github.com/zurvanproject/zohraya/pull/198) | Draft | TADASH, INTEGRATION | `research/nasuraya-stage2-continuous-20261112` | [#197](https://github.com/zurvanproject/zohraya/pull/197) | `d86750d8d26d` |
| [#199](https://github.com/zurvanproject/zohraya/pull/199) | Draft | OPS | `main` | — | `f73a21569a2c` |
| [#200](https://github.com/zurvanproject/zohraya/pull/200) | Draft | COGNITION, INTEGRATION | `research/integrated-evidence-memory-rolyel-20261110` | [#185](https://github.com/zurvanproject/zohraya/pull/185) | `eca61356f9f7` |
| [#201](https://github.com/zurvanproject/zohraya/pull/201) | Draft | COGNITION, INTEGRATION | `research/integrated-evidence-memory-rolyel-20261110` | [#185](https://github.com/zurvanproject/zohraya/pull/185) | `0bff7d97eeee` |
| [#202](https://github.com/zurvanproject/zohraya/pull/202) | Draft | TADASH, COGNITION | `work/nasuraya-cohesive-runtime-v01-20261112` | [#196](https://github.com/zurvanproject/zohraya/pull/196) | `8c2baf3239f3` |
| [#203](https://github.com/zurvanproject/zohraya/pull/203) | Draft | OPS, INTEGRATION | `main` | — | `327dd599efda` |
| [#204](https://github.com/zurvanproject/zohraya/pull/204) | Draft | COGNITION | `work/nasuraya-cohesive-runtime-v01-20261112` | [#196](https://github.com/zurvanproject/zohraya/pull/196) | `5a07d093eb40` |
| [#205](https://github.com/zurvanproject/zohraya/pull/205) | Draft | OPS, TADASH, COGNITION | `main` | — | `90692bde9f1e` |
| [#206](https://github.com/zurvanproject/zohraya/pull/206) | Draft | TADASH, INTEGRATION | `nasuraya/body-canon-trial-v01` | [#82](https://github.com/zurvanproject/zohraya/pull/82) | `557354c989ed` |
| [#207](https://github.com/zurvanproject/zohraya/pull/207) | Draft | TADASH | `nasuraya/anatomy-connection-audit-20261113` | [#206](https://github.com/zurvanproject/zohraya/pull/206) | `89906436a4c6` |
| [#208](https://github.com/zurvanproject/zohraya/pull/208) | Draft | TADASH, COGNITION | `research/tadash-embodied-origin-20261113` | [#207](https://github.com/zurvanproject/zohraya/pull/207) | `ef04c061857f` |
| [#209](https://github.com/zurvanproject/zohraya/pull/209) | Draft | TADASH | `research/tadash-body-memory-noise-20261113` | [#208](https://github.com/zurvanproject/zohraya/pull/208) | `18f1727e7bd6` |
| [#210](https://github.com/zurvanproject/zohraya/pull/210) | Draft | OPS | `feature/tadash-awake-continuity-v01-20261113` | [#205](https://github.com/zurvanproject/zohraya/pull/205) | `2f765691352b` |
| [#211](https://github.com/zurvanproject/zohraya/pull/211) | Draft | TADASH, COGNITION | `main` | — | `abd2bc0b18a7` |
| [#229](https://github.com/zurvanproject/zohraya/pull/229) | Draft | OPS | `main` | — | `ce343e953cd6` |
| [#230](https://github.com/zurvanproject/zohraya/pull/230) | Draft | OPS | `fix/ubuntu-awake-readiness-20261114` | [#229](https://github.com/zurvanproject/zohraya/pull/229) | `157dfca52ab4` |
| [#231](https://github.com/zurvanproject/zohraya/pull/231) | Draft | OPS | `feature/ubuntu-workload-migration-20261114` | [#230](https://github.com/zurvanproject/zohraya/pull/230) | `a2554678e006` |
| [#232](https://github.com/zurvanproject/zohraya/pull/232) | Draft | OPS | `feature/ubuntu-workload-state-20261114` | [#231](https://github.com/zurvanproject/zohraya/pull/231) | `17c69afad7b6` |
| [#234](https://github.com/zurvanproject/zohraya/pull/234) | Draft | OPS | `main` | — | `a9b77edb38c5` |
| [#236](https://github.com/zurvanproject/zohraya/pull/236) | Draft | COGNITION, CULTURE | `main` | — | `bc006a495f96` |
| [#237](https://github.com/zurvanproject/zohraya/pull/237) | Draft | OPS, AFFECT | `main` | — | `2ba8986782e9` |
| [#238](https://github.com/zurvanproject/zohraya/pull/238) | Draft | CULTURE | `main` | — | `e742e6a6bb3d` |
| [#239](https://github.com/zurvanproject/zohraya/pull/239) | Draft | TADASH | `main` | — | `0d6f8a71a949` |
| [#240](https://github.com/zurvanproject/zohraya/pull/240) | Non-draft | TADASH, CULTURE | `main` | — | `1721275a73f0` |
| [#241](https://github.com/zurvanproject/zohraya/pull/241) | Draft | COGNITION, CULTURE, INTEGRATION | `feat/setar-motor-skill-20261115` | [#240](https://github.com/zurvanproject/zohraya/pull/240) | `ecf003bbce88` |
| [#242](https://github.com/zurvanproject/zohraya/pull/242) | Draft | OPS | `main` | — | `5a85243ba4e7` |
| [#243](https://github.com/zurvanproject/zohraya/pull/243) | Non-draft | OPS, CULTURE | `main` | — | `a5be7fbab58f` |
| [#244](https://github.com/zurvanproject/zohraya/pull/244) | Non-draft | TADASH, CULTURE | `main` | — | `e7bb281709e5` |
| [#245](https://github.com/zurvanproject/zohraya/pull/245) | Draft | COGNITION, CULTURE | `main` | — | `94fc3b865faf` |
| [#246](https://github.com/zurvanproject/zohraya/pull/246) | Draft | OPS, COGNITION, AFFECT | `feature/atmosphere-gate-v01-20261115` | [#237](https://github.com/zurvanproject/zohraya/pull/237) | `2116cead386f` |
| [#247](https://github.com/zurvanproject/zohraya/pull/247) | Draft | OPS, AFFECT | `feature/atmosphere-evidence-awake-recovery-20261115` | [#246](https://github.com/zurvanproject/zohraya/pull/246) | `166f2082a07f` |
| [#248](https://github.com/zurvanproject/zohraya/pull/248) | Draft | TADASH, INTEGRATION | `feature/tadash-awake-continuity-v01-20261113` | [#205](https://github.com/zurvanproject/zohraya/pull/205) | `7048dcc66dc7` |
| [#249](https://github.com/zurvanproject/zohraya/pull/249) | Draft | OPS, INTEGRATION | `main` | — | `acfc27bd60a7` |
| [#255](https://github.com/zurvanproject/zohraya/pull/255) | Draft | OPS, COGNITION | `main` | — | `85609a8e2d23` |
| [#256](https://github.com/zurvanproject/zohraya/pull/256) | Draft | AFFECT, CULTURE | `feature/atmosphere-gate-v01-20261115` | [#237](https://github.com/zurvanproject/zohraya/pull/237) | `9d5fb60eb705` |
| [#257](https://github.com/zurvanproject/zohraya/pull/257) | Draft | COGNITION, AFFECT | `feature/atmosphere-evidence-awake-recovery-20261115` | [#246](https://github.com/zurvanproject/zohraya/pull/246) | `c840eab667a2` |
| [#258](https://github.com/zurvanproject/zohraya/pull/258) | Draft | AFFECT, INTEGRATION | `research/atmosphere-seven-stars-adversarial-20261117` | [#257](https://github.com/zurvanproject/zohraya/pull/257) | `cdbd5737f885` |
| [#259](https://github.com/zurvanproject/zohraya/pull/259) | Draft | COGNITION | `feature/tadash-awake-continuity-v01-20261113` | [#205](https://github.com/zurvanproject/zohraya/pull/205) | `8d125c95285e` |
| [#284](https://github.com/zurvanproject/zohraya/pull/284) | Draft | TADASH, CULTURE, INTEGRATION | `main` | — | `ac67e86a4c6d` |
| [#291](https://github.com/zurvanproject/zohraya/pull/291) | Draft | OPS | `main` | — | `be57b0e05fae` |
| [#298](https://github.com/zurvanproject/zohraya/pull/298) | Draft | COGNITION, AFFECT | `main` | — | `31e7224ce021` |
| [#300](https://github.com/zurvanproject/zohraya/pull/300) | Draft | TADASH, COGNITION | `main` | — | `64fcfa7dbfed` |
| [#302](https://github.com/zurvanproject/zohraya/pull/302) | Draft | INTEGRATION | `main` | — | `c9f50d92c857` |
| [#303](https://github.com/zurvanproject/zohraya/pull/303) | Draft | COGNITION | `main` | — | `7a88af9cc539` |
| [#304](https://github.com/zurvanproject/zohraya/pull/304) | Draft | COGNITION | `integration/development-closure-20261125` | [#302](https://github.com/zurvanproject/zohraya/pull/302) | `0ad7a819d4e0` |
| [#305](https://github.com/zurvanproject/zohraya/pull/305) | Draft | OPS, INTEGRATION | `main` | — | `10715bcff9d2` |
| [#306](https://github.com/zurvanproject/zohraya/pull/306) | Draft | COGNITION | `experiment/awake-dios-persisted-handoff-20261125` | [#304](https://github.com/zurvanproject/zohraya/pull/304) | `fca4081b8495` |
| [#308](https://github.com/zurvanproject/zohraya/pull/308) | Draft | COGNITION | `experiment/persian-correction-to-plan-20261129` | [#306](https://github.com/zurvanproject/zohraya/pull/306) | `120fc266998c` |
| [#309](https://github.com/zurvanproject/zohraya/pull/309) | Draft | CULTURE | `main` | — | `c9aadc30526c` |
| [#310](https://github.com/zurvanproject/zohraya/pull/310) | Draft | CULTURE | `main` | — | `0b622cc436d1` |
| [#311](https://github.com/zurvanproject/zohraya/pull/311) | Draft | TADASH, COGNITION | `experiment/nasuraya-zurvan-profile-20261202` | [#310](https://github.com/zurvanproject/zohraya/pull/310) | `49de1d4a5031` |
| [#312](https://github.com/zurvanproject/zohraya/pull/312) | Draft | TADASH, COGNITION | `experiment/dios-body-ab-20261202` | [#311](https://github.com/zurvanproject/zohraya/pull/311) | `2d962649c85d` |
| [#313](https://github.com/zurvanproject/zohraya/pull/313) | Draft | TADASH | `experiment/dios-motor-context-20261202` | [#312](https://github.com/zurvanproject/zohraya/pull/312) | `a813e2888e20` |
| [#314](https://github.com/zurvanproject/zohraya/pull/314) | Draft | TADASH | `experiment/nasuraya-cerebellum-20261202` | [#313](https://github.com/zurvanproject/zohraya/pull/313) | `2cb3ee3e9ba0` |
| [#315](https://github.com/zurvanproject/zohraya/pull/315) | Non-draft | CULTURE | `main` | — | `ebec26b192f8` |
| [#316](https://github.com/zurvanproject/zohraya/pull/316) | Draft | OPS, COGNITION | `main` | — | `baf21f9347cf` |
| [#317](https://github.com/zurvanproject/zohraya/pull/317) | Non-draft | TADASH, AFFECT, CULTURE | `main` | — | `a8f25f266f66` |
| [#318](https://github.com/zurvanproject/zohraya/pull/318) | Draft | CULTURE | `main` | — | `c77e58b039d7` |
| [#319](https://github.com/zurvanproject/zohraya/pull/319) | Draft | OPS, AFFECT, INTEGRATION | `main` | — | `4ed4d9e1fb23` |

## ضابطهٔ پایان کار

پیش از هر پیشنهاد ادغام: diff پین‌شده، مقصد معماری، شواهد مثبت و منفی، رابط‌ها، CI همان SHA، وابستگی والدها و rollback بررسی شوند. شاخه‌های فاقد PR، منابع پین‌شده و شاخه‌های فعال محافظت شوند. این به‌روزرسانی مستندات است؛ نه merge، close، delete، استقرار، تغییر سیاست، تغییر محافظ یا تغییر سرور.

صفحات مشاهده‌شدهٔ API: PRها 100/100/30/0 و شاخه‌ها 100/100/100/26/0. صفحهٔ نهایی خالی بود.
