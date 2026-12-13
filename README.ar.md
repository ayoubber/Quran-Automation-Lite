<div dir="rtl">

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.svg">
    <img src="docs/assets/banner-light.svg" alt="Quran Automation Lite" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/ayoubber/Quran-Automation-Lite/actions/workflows/ci.yml">
    <img src="https://github.com/ayoubber/Quran-Automation-Lite/actions/workflows/ci.yml/badge.svg" alt="CI — Tests & Security">
  </a>
  <a href="https://github.com/ayoubber/Quran-Automation-Lite/releases">
    <img src="https://img.shields.io/github/v/release/ayoubber/Quran-Automation-Lite?include_prereleases&style=flat&color=0F5132" alt="Latest Release">
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/license-MIT-475569.svg" alt="MIT License">
  </a>
</p>

<p align="center">
  <a href="https://github.com/ayoubber/Quran-Automation-Lite/generate"><strong>استخدم هذا القالب (Use this template)</strong></a> ·
  <a href="docs/GUIDE_AR.md"><strong>الدليل العربي خطوة بخطوة للمبتدئين</strong></a> ·
  <a href="README.md">English</a>
</p>

---

**Quran Automation Lite** نظام مفتوح المصدر ومجاني لإنشاء مقاطع تلاوة للقرآن الكريم وجدولتها ونشرها تلقائياً على **Facebook Reels** و**Instagram Reels** و**TikTok**، باستخدام **GitHub Actions** وحساب **Buffer مجاني** فقط.

- بدون برمجة وبدون تعديل أي ملف كود.
- بدون تثبيت Python أو FFmpeg أو ترك الحاسوب يعمل.
- بدون Meta Developers App أو Google Cloud أو Google Drive أو Google Sheets.
- **سرّ واحد فقط على GitHub: `BUFFER_API_KEY`.**

> **حالة الإصدار التجريبي (`v1.0.0-beta.1`):** اجتازت جميع الاختبارات الآلية (29 اختباراً) وتوليد مقاطع MP4 الحقيقية الفحص بنجاح، بينما لا يزال التحقق الحي الكامل من النشر عبر Buffer قيد التجربة المجتمعية.

---

## نماذج حقيقية من المقاطع المُولّدة

تم توليد الإطارات التالية مباشرة بمحرك المشروع (`1080×1920` عمودي، `30fps`، تعتيم `64%`، خط **Amiri Quran**، نص **تنزيل العثماني 1.1**، خلفيات طبيعة **CC0**، وتلاوة **الشيخ محمد اللحيدان**):

<table>
  <tr>
    <td align="center" width="33%">
      <img src="docs/assets/preview-01.jpg" alt="سورة الرحمن 69-71" width="260"><br>
      <sub><b>سورة الرحمن · ٦٩–٧١</b><br>16.8 ثانية · 220pt · تباين 6.79:1 · تطابق صوتي 0.9999</sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/assets/preview-02.jpg" alt="سورة الملك 10-11" width="260"><br>
      <sub><b>سورة الملك · ١٠–١١</b><br>17.0 ثانية · 220pt · تباين 6.79:1 · تطابق صوتي 0.9999</sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/assets/preview-03.jpg" alt="سورة يس 37-38" width="260"><br>
      <sub><b>سورة يس · ٣٧–٣٨</b><br>17.3 ثانية · 200pt · تباين 11.63:1 · تطابق صوتي 0.9999</sub>
    </td>
  </tr>
</table>

---

## معمارية النظام

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/architecture-light.svg">
    <img src="docs/assets/architecture-light.svg" alt="معمارية Quran Automation Lite" width="100%">
  </picture>
</p>

1. **التوليد مرة واحدة:** يُنشئ GitHub Actions مقطع فيديو عمودي (`15–20` ثانية افتراضياً أو `10–15` ثانية اختيارياً) بآيات كاملة متتالية دون اقتطاع أي كلمة قرآنية.
2. **بوابة جودة صارمة:** تحقق SHA-256 للنص والصوت، تطابق النص العثماني حرفياً، تباين `≥ 4.5:1`، فحص FFprobe الكامل، وتطابق موجة الصوت `≥ 0.97`.
3. **الرفع المباشر مرة واحدة إلى Buffer:** رفع مباشر لملف MP4 إلى `uploads.buffer.com` ثم إعادة استخدام نفس المعرّف على المنصات الثلاث.
4. **جدولة تلقائية على المنصات الثلاث:** **Facebook Reels** و**Instagram Reels** و**TikTok** مع التحقق الصارم من دعم النشر التلقائي (بدون تحويل صامت لإشعارات الهاتف).

---

## ابدأ الآن (بدون برمجة)

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/setup-flow-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/setup-flow-light.svg">
    <img src="docs/assets/setup-flow-light.svg" alt="خطوات التثبيت الست" width="100%">
  </picture>
</p>

> للشرح التفصيلي لكل نقرة للمبتدئين: افتح **[الدليل العربي الشامل للمبتدئين (docs/GUIDE_AR.md)](docs/GUIDE_AR.md)**.

### ملخص الخطوات
1. اربط صفحة فيسبوك (**Facebook Page**) وحساب إنستغرام احترافي (**Business / Creator**) وحساب **TikTok** بحسابك المجاني في [Buffer](https://publish.buffer.com/).
2. أنشئ مفتاح API من [publish.buffer.com/settings/api](https://publish.buffer.com/settings/api) بالصلاحيات الخمس:
   `account:read`، `posts:read`، `posts:write`، `assets:read`، `assets:write`.
3. اضغط **[Use this template](https://github.com/ayoubber/Quran-Automation-Lite/generate)** لإنشاء مستودعك الشخصي (يُنصح باختيار **Private**).
4. أضف سراً واحداً باسم **`BUFFER_API_KEY`** داخل **Settings → Secrets and variables → Actions**.
5. من تبويب **Actions** شغّل **`01 — Setup & Health Check`** (يبقى النشر معطّلاً افتراضياً).
6. شغّل **`02 — Generate Preview Video`** وحمّل فيديو المعاينة من **`Artifacts`**.
7. شغّل **`03 — Activate Automation`** واكتب **`ACTIVATE`** لتفعيل الجدولة التلقائية اليومية.

---

## حدود الخطط المجانية والشفافية

> الخدمات الخارجية (GitHub وBuffer) ليست مضمونة للبقاء مجانية إلى الأبد، ويحترم النظام حدودها الحالية تلقائياً:

- **Buffer Free:** حتى **3 قنوات**، وحد أقصى **10 منشورات مجدولة لكل قناة** (بما يشمل منشوراتك اليدوية)، ومفتاح API واحد، وحد طلبات `150` / 15 دقيقة، `600` / 24 ساعة، `1,000` لكل قناة / 30 يوماً.
- **GitHub Actions Free:** `2,000` دقيقة شهرياً للمستودعات الخاصة (يستهلك النظام ~60–150 دقيقة شهرياً). كما يوقف GitHub المهام المجدولة تلقائياً بعد 60 يوماً من عدم النشاط ويمكن إعادة تفعيلها بنقرة واحدة.

---

## الأمان والترخيص

- لا يتم حفظ أي مفاتيح سرية أو بريد إلكتروني أو معرّفات حسابات Buffer الخام في المستودع أو فرع الحالة (`qvideo-state`). راجع [SECURITY.md](SECURITY.md).
- الكود الأصلي مرخص بموجب **[رخصة MIT](LICENSE)**، بينما تخضع نصوص القرآن (`Tanzil Project` — CC BY 3.0) وخطوط `Amiri` (`SIL OFL 1.1`) وخلفيات الطبيعة (`CC0 1.0`) وتسجيلات `MP3Quran` لتراخيصها الأصلية الموضحة في **[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)**.

</div>
