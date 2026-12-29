from .languages import source_of

AR = {
    'No readable Arabic found. Try a closer selection.': 'لم يُعثر على نص عربي مقروء. جرّب تحديدًا أقرب.',
    'Screen translation unavailable': 'تعذرت ترجمة الشاشة',
    'The selected window moved or closed. Select the text again.': 'تحركت النافذة المحددة أو أُغلقت. حدّد النص مرة أخرى.',
    'Translate as your screen changes': 'ترجمة مع تغيّر محتوى شاشتك',
    'Choose what gets translated on your screen.': 'اختر ما يُترجم على شاشتك.',
    'Make translations fit your screen.': 'اجعل الترجمة تنسجم مع شاشتك.',
    'Follow text automatically as your screen changes.': 'ترجمة النص تلقائيًا مع تغيّر محتوى الشاشة.',
    'Show Translation boxes': 'إظهار مربعات الترجمة',
    'Boxes show pipeline progress: detected 25%, queued 50%, translating 75%, ready 100%. Percentages are stages, not time remaining.': 'تعرض المربعات مراحل المعالجة: اكتشاف 25%، انتظار 50%، ترجمة 75%، جاهز 100%. النسب تمثل المراحل وليست الوقت المتبقي.',
    'Detected': 'تم الاكتشاف', 'Queued': 'في الانتظار', 'Translating': 'جارٍ الترجمة',
    'Ready': 'جاهز', 'Retrying': 'إعادة المحاولة', 'Unavailable': 'تعذرت الترجمة',
    'Arabic': 'العربية', 'English': 'الإنجليزية',
    'Languages': 'اللغات', 'Translate from': 'الترجمة من', 'Into': 'إلى', 'Built-in translation': 'الترجمة المدمجة',
    'Text in the first language is read from your screen and shown in the second.': 'يُقرأ النص باللغة الأولى من شاشتك ويُعرض باللغة الثانية.',
    'Arabic to English · On-device recognition': 'من العربية إلى الإنجليزية · التعرّف على الجهاز',
    'Choose how your Arabic text becomes English.': 'اختر كيف يتحول النص العربي إلى الإنجليزية.',
    'Arabic on screen. English in the moment.': 'العربية على الشاشة. والإنجليزية في لحظتها.',
    'Select text anywhere. English appears on release.': 'حدّد نصًا في أي مكان. تظهر الإنجليزية عند الإفلات.',
    'Type or paste Arabic text here…': 'اكتب النص العربي أو الصقه هنا…',
    'Your English translation appears here.': 'تظهر الترجمة الإنجليزية هنا.',
    'Enter Arabic text to translate.': 'أدخل نصًا عربيًا لترجمته.',
    'Drag around Arabic text · Esc to cancel': 'اسحب حول النص العربي · اضغط Esc للإلغاء',
    'Your Arabic translation appears here.': 'تظهر الترجمة العربية هنا.',
    "Hold to show close buttons": "اضغط باستمرار لإظهار أزرار الإغلاق",
    "Match source appearance": "مطابقة مظهر المصدر",
    "Uses colors and contrast sampled from the source text area.": "يستخدم الألوان والتباين من منطقة النص الأصلي.",
    "This example uses a dark background. Matching adapts to the region on screen.": "يستخدم المثال خلفية داكنة. تتكيّف المطابقة مع المنطقة الظاهرة على الشاشة.",
    "Replace fits the original text and uses a solid background.": "يُضبط الاستبدال ليناسب النص الأصلي ويستخدم خلفية معتمة.",
    "Appearance updates as you adjust the controls.": "يتغيّر المظهر أثناء ضبط الإعدادات.",
    "Replay fade": "إعادة عرض التلاشي",
    "Return to toolbox": "العودة إلى لوحة الأدوات",
    "Open toolbox": "فتح لوحة الأدوات",
    "Open full settings": "فتح الإعدادات الكاملة",
    "Keep toolbox on top": "إبقاء لوحة الأدوات في المقدمة",
    "Stop": "إيقاف",
    "English to Arabic · On-device recognition": "الإنجليزية إلى العربية · تعرّف على الجهاز",
    "Appearance example · Your apps stay in control": "مثال للمظهر · دون التدخل في تطبيقاتك",
    "Open any app and press Alt+W. Translation works offline.": "افتح أي تطبيق واضغط Alt+W. الترجمة تعمل دون إنترنت.",
    "Open the text you want to translate. Settings can stay closed.": "افتح النص الذي تريد ترجمته. يمكنك إغلاق الإعدادات.",
    "Interface language": "لغة الواجهة", "Your screen, a little easier to understand.": "شاشتك، أوضح وأسهل فهمًا.",
    "Set up the app around your routine.": "اضبط التطبيق ليناسب استخدامك.", "Choose how your English text becomes Arabic.": "اختر كيف تُترجم النصوص الإنجليزية إلى العربية.",
    "Choose what gets translated while you play.": "اختر ما يُترجم أثناء اللعب.", "Make the translation feel at home in your game.": "اجعل الترجمة تنسجم مع لعبتك.",
    "Your favourite actions, within reach.": "الأوامر التي تحتاجها، في متناولك.", "Less clutter. Keep the words that matter.": "ازدحام أقل، وكلمات تستحق الترجمة.", "Find a line you translated earlier.": "اعثر على نص ترجمته سابقًا.",
    "English on screen. Arabic in the moment.": "الإنجليزية على الشاشة، والعربية في اللحظة نفسها.", "A quiet subtitle beside the words you want to understand.": "ترجمة هادئة بجانب الكلمات التي تريد فهمها.",
    "Appearance example · Your game stays in control": "مثال للمظهر · تستمر لعبتك بلا تدخل", "How would you like to translate?": "كيف تريد أن تترجم؟", "Start with Watch Mode, or select just the text you need.": "ابدأ بالمراقبة أو حدّد النص الذي تحتاجه فقط.",
    "Select text": "تحديد النص", "One small setup before you start": "إعداد بسيط قبل البدء", "You are ready to translate": "أنت جاهز للترجمة", "Connect your provider, open a game, then use your shortcut.": "أعِدّ المزوّد، وافتح لعبتك، ثم استخدم الاختصار.",
    "Borderless or windowed games work best. Settings can stay closed.": "وضع النافذة أو بلا حدود هو الأفضل. لا حاجة لإبقاء الإعدادات مفتوحة.", "Translation settings": "إعدادات الترجمة",
    "See your subtitle against a game scene as you adjust it.": "شاهد الترجمة فوق مشهد من لعبة أثناء تعديلها.", "Presets": "الأنماط", "A useful starting point.": "بداية سهلة للتخصيص.", "Balanced": "متوازن", "Cinematic": "سينمائي", "Discreet": "هادئ", "Easy to read": "سهل القراءة",
    "Appearance": "المظهر", "Type, colour and a little breathing room.": "الخط واللون والمسافات المريحة.", "Positioning": "الموضع", "Keep the subtitle close to the original text.": "أبقِ الترجمة قريبة من النص الأصلي.", "Placement adjusts to the screen edges and nearby translations.": "يتكيّف الموضع مع حواف الشاشة والترجمات المجاورة.",
    "Behaviour": "السلوك", "Appear softly. Leave when the words do.": "ظهور لطيف، واختفاء مع النص.", "Visible time (seconds)": "وقت العرض (ثوانٍ)", "Subtitles let clicks pass through, so your mouse stays with the game.": "تمرّ النقرات عبر الترجمة، فتبقى الفأرة داخل اللعبة.",
    "ENGLISH → العربية": "الإنجليزية ← العربية", "Chat compatible": "خدمة محادثة متوافقة", "Azure Translator": "مترجم Azure",
    "Home": "الرئيسية", "General": "عام", "Translation": "الترجمة", "Watch Mode": "وضع المراقبة", "Overlay": "مظهر الترجمة", "Shortcuts": "الاختصارات", "Ignore List": "قائمة التجاهل", "History": "السجل",
    "Arabic Lens": "عدسة عربية", "Understand the story.": "افهم القصة.", "Stay in the game.": "ابقَ داخل اللعبة.",
    "English on your screen. Arabic where you need it.": "الإنجليزية على شاشتك، والعربية حيث تحتاجها.",
    "A little translation. A lot more immersion.": "ترجمة هادئة، وتجربة أكثر اندماجًا.",
    "Watch is off": "المراقبة متوقفة", "Watch is on": "المراقبة مفعّلة", "Enable Watch": "تفعيل المراقبة", "Disable Watch": "إيقاف المراقبة",
    "Quick Translate": "ترجمة سريعة", "Hide Translations": "إخفاء الترجمات",
    "Select text anywhere. Arabic appears on release.": "حدّد النص في أي مكان، فتظهر العربية عند إفلات الفأرة.",
    "Follow dialogue automatically while you play.": "ترجمة الحوار تلقائيًا أثناء اللعب.",
    "Ready when you are": "جاهز عندما تكون جاهزًا", "Getting started": "البدء", "1  Connect a translation provider": "١  إعداد مزوّد الترجمة", "2  Open a game in borderless or windowed mode": "٢  افتح لعبة بوضع النافذة أو بلا حدود", "3  Press Alt + W and enjoy the story": "٣  اضغط Alt + W واستمتع بالقصة",
    "Set up translation": "إعداد الترجمة", "Local recognition · No game injection · Quiet by design": "تعرّف محلي · بلا حقن في الألعاب · تجربة هادئة",
    "Apply changes": "تطبيق التغييرات", "Changes saved": "تم حفظ التغييرات", "Settings": "الإعدادات", "Exit": "خروج", "Pause Translation": "إيقاف الترجمة مؤقتًا", "Resume Translation": "استئناف الترجمة",
    "Application language": "لغة التطبيق", "Start with Windows": "التشغيل مع ويندوز", "Start minimized": "البدء في الخلفية", "Close to tray": "الإغلاق إلى شريط النظام", "Remember Watch Mode": "تذكّر وضع المراقبة", "Make yourself at home.": "اضبط التطبيق كما تحب.",
    "English → Modern Standard Arabic": "الإنجليزية ← العربية الفصحى", "Recognition stays on your PC. Only recognized text is sent to your provider. A provider account or local server is required.": "يبقى التعرّف على جهازك. يُرسل النص المستخرج فقط إلى مزوّدك. يلزم حساب لدى مزوّد أو خادم محلي.",
    "Provider": "المزوّد", "Base URL": "عنوان الخدمة الأساسي", "Model": "النموذج", "API key": "مفتاح الخدمة", "Azure region": "منطقة Azure", "Timeout (seconds)": "مهلة الانتظار (ثوانٍ)", "Use translation cache": "استخدام ذاكرة الترجمة", "Clear cache": "مسح ذاكرة الترجمة", "Test connection": "اختبار الاتصال", "Saved securely — leave blank to keep": "محفوظ بأمان — اتركه فارغًا للاحتفاظ به", "Remove saved key": "حذف المفتاح المحفوظ",
    "Chat: enter a /v1 base URL and model. Azure: use your Translator endpoint and region. HTTP is allowed only for localhost.": "لخدمات المحادثة: أدخل عنوانًا ينتهي بـ /v1 واسم النموذج. لخدمة Azure: أدخل عنوان المترجم والمنطقة. يُسمح بـ HTTP للخادم المحلي فقط.",
    "Useful words. Less noise.": "كلمات مفيدة، بلا ازدحام.", "Scan interval (ms)": "الفاصل بين الفحوص (مللي ثانية)", "Stabilization delay (ms)": "انتظار استقرار النص (مللي ثانية)", "Translation cooldown (ms)": "الفاصل بين المحاولات (مللي ثانية)", "Detection sensitivity": "حساسية الاكتشاف", "Minimum text length": "أقل طول للنص", "Maximum visible regions": "أقصى عدد للمناطق", "Ignore simple UI labels": "تجاهل عناوين الواجهة البسيطة", "Follow focused window only": "مراقبة النافذة النشطة فقط", "Developer diagnostics": "تشخيص المطوّر",
    "Stable regions are checked before recognition. Smaller intervals use more CPU. Exclusive fullscreen may need Borderless Windowed.": "تُفحص المناطق المستقرة قبل التعرّف. الفواصل الأقصر تستهلك المعالج أكثر. قد يتطلب ملء الشاشة الحصري التحويل إلى نافذة بلا حدود.",
    "Feels like it belongs.": "ترجمة تنسجم مع لعبتك.", "Live preview": "معاينة مباشرة", "Preset": "النمط", "Default": "افتراضي", "Subtitle": "ترجمة سينمائية", "Minimal": "بسيط", "High Contrast": "تباين عالٍ", "Font": "الخط", "Font size": "حجم الخط", "Text color": "لون النص", "Background color": "لون الخلفية", "Background opacity (%)": "عتامة الخلفية (%)", "Overlay opacity (%)": "عتامة الترجمة (%)", "Padding": "الهوامش", "Corner radius": "استدارة الزوايا", "Maximum width": "أقصى عرض", "Text outline": "حدود النص", "Text shadow": "ظل النص", "Position": "الموضع", "Below": "أسفل", "Above": "أعلى", "Replace": "مكان النص", "Fade duration (ms)": "مدة التلاشي (مللي ثانية)", "Maximum visible time (seconds)": "أقصى وقت للعرض (ثوانٍ)", "Keep until source changes (up to maximum time)": "الإبقاء حتى تغيّر النص (ضمن أقصى مدة)",
    "One shortcut away.": "اختصار واحد يكفي.", "Click a field, then press your shortcut. Use Ctrl, Alt, Shift or Win with a letter, number or F-key. Conflicts are checked on Apply.": "انقر حقلًا ثم اضغط الاختصار. استخدم Ctrl أو Alt أو Shift أو Win مع حرف أو رقم أو مفتاح F. تُفحص التعارضات عند التطبيق.",
    "Keep the useful text.": "احتفظ بالنصوص المفيدة.", "Only standalone labels are ignored. Sentences containing these words still translate.": "يتم تجاهل العناوين المستقلة فقط. تستمر ترجمة الجمل التي تحتوي على هذه الكلمات.", "Search ignored labels…": "ابحث في قائمة التجاهل…", "Add": "إضافة", "Edit": "تعديل", "Remove": "إزالة", "Restore defaults": "استعادة الافتراضي", "Word or phrase": "كلمة أو عبارة", "Your recent translations.": "ترجماتك الأخيرة.", "Enable history": "تفعيل السجل", "Maximum entries": "أقصى عدد للسجلات", "Search English, Arabic or app…": "ابحث بالإنجليزية أو العربية أو التطبيق…", "Clear history": "مسح السجل", "No translations yet.": "لا توجد ترجمات بعد.", "Pin last region": "حفظ المنطقة الأخيرة", "Saved regions": "المناطق المحفوظة", "Region name": "اسم المنطقة", "Translate": "ترجمة", "Remove region": "حذف المنطقة", "Cancel": "إلغاء", "Save": "حفظ", "Done": "تم",
    "Drag around English text · Esc to cancel": "اسحب حول النص الإنجليزي · Esc للإلغاء", "Settings saved. Start translating from any app.": "حُفظت الإعدادات. ابدأ الترجمة من أي تطبيق.", "Shortcut unavailable. Choose another combination.": "الاختصار غير متاح. اختر تركيبة أخرى.",
    "Ready": "جاهز", "Reading text…": "جارٍ قراءة النص…", "Translating…": "جارٍ الترجمة…", "No readable English found. Try a closer selection.": "لم يُعثر على إنجليزية واضحة. حاول تحديد النص بدقة أكبر.", "Connect a translation provider in Settings.": "أعِدّ مزوّد الترجمة في الإعدادات.", "Translation timed out. Try again.": "انتهت مهلة الترجمة. حاول مجددًا.", "Provider is busy. Translation will retry shortly.": "المزوّد مشغول. ستُعاد المحاولة قريبًا.", "Cannot reach your provider. Check your connection.": "تعذّر الوصول إلى المزوّد. تحقق من الاتصال.", "Translation unavailable. Check provider settings.": "الترجمة غير متاحة. تحقق من إعدادات المزوّد.", "Capture unavailable. Try Borderless Windowed.": "الالتقاط غير متاح. جرّب نافذة بلا حدود.", "Install English OCR in Windows language settings.": "ثبّت التعرّف الإنجليزي في إعدادات اللغة بويندوز.", "Select a region with Quick Translate first.": "حدّد منطقة بالترجمة السريعة أولًا.", "Connection successful": "نجح الاتصال", "This selection is outside the connected displays.": "هذا التحديد خارج الشاشات المتصلة.", "Capture exclusion is unavailable on this Windows version.": "استثناء الترجمة من الالتقاط غير متاح في إصدار ويندوز هذا.", "Clear stored data?": "مسح البيانات المحفوظة؟", "This will permanently remove the selected stored data.": "سيؤدي هذا إلى حذف البيانات المحددة نهائيًا.", "Another Arabic Lens instance is already running.": "توجد نسخة أخرى من عدسة عربية قيد التشغيل.",
}
STATUS = {"ready": "Ready", "reading": "Reading text…", "translating": "Translating…", "no_text": "No readable English found. Try a closer selection.", "provider_setup": "Connect a translation provider in Settings.", "timeout": "Translation timed out. Try again.", "rate_limit": "Provider is busy. Translation will retry shortly.", "offline": "Cannot reach your provider. Check your connection.", "translation_failed": "Translation unavailable. Check provider settings.", "capture_failed": "Capture unavailable. Try Borderless Windowed.", "ocr_language": "Install English OCR in Windows language settings."}


STATUS['selection_changed'] = 'The selected window moved or closed. Select the text again.'

AR.update({
    'Built-in Arabic translation': 'ترجمة عربية مدمجة',
    'Ready to use. No account, internet connection or setup needed.': 'جاهزة للاستخدام، دون حساب أو إنترنت أو إعدادات.',
    'Your text stays on your PC when using built-in translation.': 'يبقى النص على جهازك عند استخدام الترجمة المدمجة.',
    'Try a translation': 'جرّب الترجمة', 'Use built-in translation': 'استخدم الترجمة المدمجة',
    'Remember translations for faster results': 'احفظ الترجمات للحصول على نتائج أسرع',
    'Advanced: use your own translation service': 'متقدم: استخدام خدمة ترجمة خاصة',
    'Only recognized text is sent when you choose an external service.': 'يُرسل النص المُتعرّف عليه فقط عند اختيار خدمة خارجية.',
    'Translation is ready': 'الترجمة جاهزة',
    'Open your game and press Alt+W. Translation works offline.': 'افتح لعبتك واضغط Alt+W. الترجمة تعمل دون إنترنت.',
    'Minimize': 'تصغير', 'Maximize or restore': 'تكبير أو استعادة',
    'Built-in translation is unavailable. Reinstall Arabic Lens.': 'الترجمة المدمجة غير متاحة. أعد تثبيت عدسة عربية.',
})
STATUS['local_unavailable'] = 'Built-in translation is unavailable. Reinstall Arabic Lens.'
AR.update({
    'Translation setup': 'إعداد الترجمة',
    'Translator': 'المترجم',
    'Uses the translation setup above.': 'يستخدم إعدادات الترجمة أعلاه.',
    'Watch area': 'منطقة المراقبة',
    'Watch the focused window, or choose one part of the screen for quicker updates.': 'راقب النافذة النشطة، أو اختر جزءًا من الشاشة لتحديثات أسرع.',
    'Selected area': 'المنطقة المحددة',
    'Entire focused window': 'النافذة النشطة كاملة',
    'Select an area and start watching': 'حدّد منطقة وابدأ المراقبة',
    'Use entire window': 'استخدم النافذة كاملة',
    'On': 'مفعّل', 'Off': 'متوقف',
    'Type or paste English text here…': 'اكتب أو الصق النص الإنجليزي هنا…',
    'Enter English text to translate.': 'أدخل نصًا إنجليزيًا لترجمته.',
    'Please translate up to 6000 characters at a time.': 'يرجى ترجمة ما يصل إلى 6000 حرف في المرة الواحدة.',
    'Use an external translation service': 'استخدام خدمة ترجمة خارجية',
    'Translate while you play': 'ترجم أثناء اللعب',
    'Press Alt+W. Useful words, sentences and lists translate automatically. Repeated text is remembered.': 'اضغط Alt+W. تُترجم الكلمات والجمل والقوائم المفيدة تلقائيًا، وتُحفظ النصوص المتكررة.',
    'Only translate the app I am using': 'ترجمة التطبيق الذي أستخدمه فقط',
    'Skip common menu labels': 'تجاوز كلمات القوائم الشائعة',
    'Choose ignored words and blocked apps in Ignore List.': 'اختر الكلمات المتجاهلة والتطبيقات المحظورة في قائمة التجاهل.',
    'Advanced tuning': 'ضبط متقدم',
    'Restore recommended settings': 'استعادة الإعدادات الموصى بها',
    'Follow text when scrolling': 'تتبع النص عند التمرير',
})
AR.update({
    'Block apps': 'حظر التطبيقات', 'Add app': 'إضافة تطبيق',
    'Open apps': 'التطبيقات المفتوحة', 'Installed apps': 'التطبيقات المثبتة',
    'Watch Mode skips these apps. Quick Translate still works manually.': 'يتجاوز وضع المراقبة هذه التطبيقات. تبقى الترجمة السريعة متاحة يدويًا.',
    'Choose an app to skip in Watch Mode. Quick Translate still works.': 'اختر تطبيقًا لتجاوزه في وضع المراقبة. تبقى الترجمة السريعة متاحة.',
    'Search apps…': 'البحث عن تطبيق…', 'Refresh': 'تحديث', 'Finding apps…': 'جارٍ البحث عن التطبيقات…',
    'Browse…': 'استعراض…', 'Choose an app': 'اختر تطبيقًا',
    'Applications (*.exe)': 'التطبيقات (*.exe)',
    'Choose an app, or browse to its application file.': 'اختر تطبيقًا، أو استعرض ملف تشغيله.',
    'Could not list apps. You can browse to an application instead.': 'تعذّر عرض التطبيقات. يمكنك استعراض ملف التطبيق بدلًا من ذلك.',
    'Restore overlay defaults': 'استعادة إعدادات الترجمة الافتراضية',
})

AR.update({
    'Watch fullscreen': 'مراقبة الشاشة كاملة', 'Create New': 'إنشاء جديد', 'Use Previous': 'استخدام السابق', 'Show Presets': 'عرض المحفوظات',
    'No presets saved': 'لا توجد إعدادات محفوظة', 'Start with Preset': 'البدء بالمحفوظ',
    'Start New': 'بدء جديد', 'Close': 'إغلاق', 'Choose a game or app': 'اختر لعبة أو تطبيقًا',
    'Choose the open window you want to watch.': 'اختر النافذة المفتوحة التي تريد مراقبتها.',
    'All apps': 'كل التطبيقات', 'Only while this app is showing:': 'فقط أثناء ظهور هذا التطبيق:',
    'Translate these areas only while the chosen app is showing in them.': 'تُترجم هذه المناطق فقط أثناء ظهور التطبيق المختار فيها.',
    'Choose': 'اختيار', 'areas': 'مناطق', 'Preset setup': 'إعداد منطقة محفوظة',
    'Watch area setup': 'إعداد مناطق المراقبة', 'Drag to add another area': 'اسحب لإضافة منطقة أخرى',
    'Select one or more areas. Watch follows the focused app and remembers your latest setup.':
        'حدّد منطقة أو أكثر. تتبع المراقبة التطبيق النشط وتتذكر آخر إعداد.',
    'Select watch areas': 'تحديد مناطق المراقبة', 'Add watch area · Alt+R': 'إضافة منطقة · Alt+R',
    'Add Watch Area': 'إضافة منطقة مراقبة', 'Open a game or app first.': 'افتح لعبة أو تطبيقًا أولًا.',
    'Name your preset': 'سمِّ إعدادك المحفوظ', 'Preset name': 'اسم الإعداد',
    'Continue': 'متابعة', 'Use current screen': 'استخدم الشاشة الحالية',
    'Bring an open window forward to draw watch areas.': 'أظهر نافذة مفتوحة لتحديد مناطق المراقبة.',
    'Manual translation time (seconds)': 'مدة عرض الترجمة اليدوية (ثوانٍ)',
    'Keep Watch translations while text remains visible': 'إبقاء ترجمة المراقبة ما دام النص ظاهرًا',
    'Translations stay visible until their English text changes or leaves the screen.': 'تبقى الترجمة ظاهرة حتى يتغير النص الإنجليزي أو يختفي من الشاشة.',
    'Quick Translate overlay': 'ترجمة سريعة: مدة الظهور',
    'Until the text changes': 'حتى يتغير النص',
    'For a set time': 'لمدة محددة',
    'Seconds (0 = automatic)': 'الثواني (0 = تلقائي)',
    'Automatic time allows a comfortable reading pace for the length of the translation.': 'المدة التلقائية تمنح وقتًا مريحًا لقراءة الترجمة حسب طولها.',
    'Capture exclusion is unavailable; overlays are placed beside text.': 'استبعاد الالتقاط غير متاح؛ توضع الترجمات بجانب النص.',
})

AR.update({
    'Updates': 'التحديثات',
    'Check for updates automatically': 'التحقق من التحديثات تلقائيًا',
    'Installed version': 'الإصدار المثبّت',
    'Arabic Lens checks for new releases. You choose whether to download and install them.':
        'تتحقق عدسة عربية من الإصدارات الجديدة. أنت من يقرر تنزيلها وتثبيتها.',
    'No update check yet.': 'لم يُتحقق من التحديثات بعد.',
    'Check for updates': 'التحقق من التحديثات',
    'Checking for updates…': 'جارٍ التحقق من التحديثات…',
    'You have the latest version.': 'لديك أحدث إصدار.',
    'No new update is available.': 'لا يوجد تحديث جديد الآن.',
    'Could not check for updates. Try again later.': 'تعذّر التحقق من التحديثات. حاول لاحقًا.',
    'Update available': 'يتوفر تحديث',
    'A new Arabic Lens version is available. Download and install it now?':
        'يتوفر إصدار جديد من عدسة عربية. هل تريد تنزيله وتثبيته الآن؟',
    'Download update': 'تنزيل التحديث',
    'Not now': 'ليس الآن',
    'Downloading update…': 'جارٍ تنزيل التحديث…',
    'Cancel download': 'إلغاء التنزيل',
    'Update download canceled.': 'أُلغي تنزيل التحديث.',
    'Update download failed. Try again later.': 'فشل تنزيل التحديث. حاول لاحقًا.',
    'Update verification failed. The current app is unchanged.':
        'فشل التحقق من التحديث. لم يتغير التطبيق الحالي.',
    'Installing update…': 'جارٍ تثبيت التحديث…',
    'Update installation could not start. The current app is unchanged.':
        'تعذّر بدء تثبيت التحديث. لم يتغير التطبيق الحالي.',
    'Update ready. Open Arabic Lens to install it.': 'التحديث جاهز. افتح عدسة عربية لتثبيته.',
})


AR.update({
    'Overlay settings': 'إعدادات مظهر الترجمة',
    'Reset settings': 'إعادة ضبط الإعدادات',
    'Restore every overlay setting to its default.': 'استعادة القيم الافتراضية لجميع إعدادات مظهر الترجمة.',
    'Reset overlay settings?': 'هل تريد إعادة ضبط مظهر الترجمة؟',
    'Restore the default overlay appearance, position, and behavior?': 'هل تريد استعادة المظهر والموضع والسلوك الافتراضي للترجمة؟',
    'Setting could not be saved.': 'تعذّر حفظ الإعداد.',
    'Uses colors and contrast sampled from the source text area. Editing a style manually switches matching off.':
        'يستخدم الألوان والتباين من منطقة النص الأصلي. تعديل المظهر يدويًا يوقف المطابقة.',
    'Click a field, then press your shortcut. Use Ctrl, Alt, Shift or Win with a letter, number or F-key. Changes save automatically.':
        'انقر على حقل ثم اضغط الاختصار. استخدم Ctrl أو Alt أو Shift أو Win مع حرف أو رقم أو مفتاح وظائف. تُحفظ التغييرات تلقائيًا.',
})


class LocalizationService:
    def __init__(self, settings):
        self.settings = settings

    def t(self, text):
        return AR.get(text, text) if self.settings.language == "ar" else text

    def status(self, code):
        if code == 'no_text' and source_of(self.settings) == 'ar':
            return self.t('No readable Arabic found. Try a closer selection.')
        return self.t(STATUS.get(code, code))
