<h1 align="center"><img src="../../docs/media/header.svg" width="100%" alt="Kiku Waifu"></h1>

<p align="center" dir="ltr">
  <a href="../../README.md">English</a> ·
  <a href="README.de.md">Deutsch</a> ·
  <a href="README.es.md">Español</a> ·
  <a href="README.fr.md">Français</a> ·
  <a href="README.pt-BR.md">Português (BR)</a> ·
  <a href="README.ru.md">Русский</a> ·
  <strong>العربية</strong> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a>
</p>

<div dir="rtl">

**خطّط لحركات شخصية VTuber ثنائية الأبعاد قبل إعداد مفاصلها.** جرّب سبع حركات بشخصية تجريبية في المتصفح دون تثبيت Kiku Waifu أو رفع صور أو تنزيل نموذج.

**[جرّب العرض المباشر](https://levox00.github.io/Kiku-Waifu/)** · [تشغيل تطبيقات سطح المكتب](#تشغيل-تطبيقات-سطح-المكتب) · [دليل البناء](../../docs/setup.md) · [أسئلة](https://github.com/levox00/Kiku/discussions/categories/q-a)

> **قارن بين إعدادين**
>
> في [العرض التجريبي](https://levox00.github.io/Kiku-Waifu/) اختر **Halstuch nachschwingen** (تأرجح الوشاح). غيّر **Dämpfung** (التخميد) من **Niedrig** (منخفض) إلى **Hoch** (مرتفع).
>
> إذا كان العرض متوقفًا فاضغط **Abspielen** (تشغيل). تتوقّف الشخصية بعد 0.8 ثانية. بعد مرور ثانيتين يظلّ الوشاح يتأرجح مع التخميد المنخفض، بينما يكون قد استقرّ مع التخميد المرتفع.

</div>

<div dir="ltr">

[![افتح تجربة الوشاح. تعرض الصورة التخميد المنخفض.](../../docs/media/scarf.png)](https://levox00.github.io/Kiku-Waifu/)

</div>

<div dir="rtl">

<details>
<summary>تشغيل العرض دون اتصال</summary>

افتح [apex/preview/index.html](../../apex/preview/index.html) في نسخة كاملة من المستودع. إذا لم تظهر الشخصية، فتأكّد من وجود ملفات WebP بجوار ملف HTML.

</details>

## تشغيل تطبيقات سطح المكتب

تحتاج إلى Windows x64 وإصدار مستقر من Rust وأدوات بناء C++ من MSVC وحزمة Windows SDK وبطاقة رسوميات تدعم Vulkan أو DirectX. عند البناء الأول يجلب Cargo الاعتماديات، ومنها نسخة محددة من Rune على GitHub.

</div>

<div dir="ltr">

~~~powershell
git clone https://github.com/levox00/Kiku-Waifu.git
cd Kiku-Waifu
cargo run --locked --manifest-path apps/feature-studio/Cargo.toml
~~~

</div>

<div dir="rtl">

اختر منطقة الجسم واضبط الحركة في [Feature Studio](../../apps/feature-studio). تبقى الإعدادات في الذاكرة حتى تنتهي الجلسة. لتشغيل [Creator](../../apps/desktop) نفّذ الأمر التالي من المجلد نفسه.

</div>

<div dir="ltr">

~~~powershell
cargo run --locked --manifest-path apps/desktop/Cargo.toml
~~~

</div>

<div dir="rtl">

<details>
<summary>عرض واجهة Feature Studio على Windows</summary>

<div dir="ltr">

[![معاينة للشخصية في Feature Studio إلى جانب أدوات التحكم بالحركة واختيار منطقة الجسم.](../../docs/media/feature-studio.png)](../../docs/media/feature-studio.png)

</div>

</details>

## من الرسم إلى شخصية متحركة

1. استخدم رسومات يحق لك تعديلها. راجع الوضعيات وجهّز طبقات الرسم في Creator. احتفظ بملف `avatar.apex` مع مجلد المشروع.
2. أكمل تجهيز مفاصل الشخصية في Cubism Editor وصدّر حزمة التشغيل. لا يكفي ملف PSD أو المعاينة وحدهما لضمان قابلية تعديل المفاصل أو التوافق مع VTube Studio.
3. افتح ملف `.model3.json` المصدّر مع ملف `.moc3` وملفات الخامات في [Kiku Model Viewer](https://github.com/levox00/Kiku-Model-Viewer/blob/main/docs/i18n/README.ar.md). لإضافة الصوت اربطه بتطبيق [Kiku Discord Studio](https://github.com/levox00/Kiku/blob/main/docs/i18n/README.ar.md). أنت من يقرر تشغيل الكاميرا الافتراضية.

## التطوير

اسم Kiku Waifu مؤقت. تعمل واجهات Rust دون أوزان النماذج. ما زال التصيير والتوليد قيد التطوير وقد يتطلبان [أدوات Python محلية ومكونات خارجية](../../docs/setup.md). لا يشمل المستودع بيانات تدريب أو أوزانًا أو رسومات المستخدمين أو برامج التحرير أو حزم التشغيل المصدّرة أو بيانات الدخول.

[دليل البناء](../../docs/setup.md) · [عرض بلا اتصال](../../apex/preview/index.html) · [نطاق المشاريع](../../docs/projects.md) · [مخطط البيانات](../../packages/schemas/contracts.v1.json)

## المجتمع

[أسئلة](https://github.com/levox00/Kiku/discussions/categories/q-a) · [شارك مثالًا](https://github.com/levox00/Kiku/discussions/categories/show-and-tell) · [أفكار](https://github.com/levox00/Kiku/discussions/categories/ideas) · [الإبلاغ عن خلل أو طلب ميزة](https://github.com/levox00/Kiku-Waifu/issues/new/choose)

عند مشاركة تجربتك، حدّد الحركة والإعدادات حتى يتمكن الآخرون من تكرارها. احذف بيانات الدخول والملفات الخاصة والمعلومات الشخصية قبل النشر.

[الدعم](../../SUPPORT.md) · [المساهمة](../../CONTRIBUTING.md) · [قواعد السلوك](../../CODE_OF_CONDUCT.md) · [إبلاغ أمني خاص](../../SECURITY.md)

*الأدلة التفصيلية باللغة الإنجليزية. أبقينا أسماء الأزرار كما تظهر في التطبيقات.*

</div>
