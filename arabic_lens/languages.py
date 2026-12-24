"""The two languages: which one is read from the screen, which one is shown."""
import re

ARABIC = re.compile('[\u0621-\u064a\u066e-\u06d3\u06fa-\u06ff]')
LATIN = re.compile('[A-Za-z]')
MARKS = re.compile('[\u0610-\u061a\u0640\u064b-\u065f\u0670\u200b-\u200f\u202a-\u202e\u2066-\u2069]')
CODES = ('en', 'ar')


def other(language):
    return 'en' if language == 'ar' else 'ar'


def source_of(settings):
    return 'ar' if getattr(settings, 'source_language', 'en') == 'ar' else 'en'


def is_arabic(text):
    """Arabic text, possibly with some Latin names or numbers inside."""
    arabic = len(ARABIC.findall(text or ''))
    return arabic > 0 and arabic * 2 >= len(LATIN.findall(text))


def letters_of(language):
    return ARABIC if language == 'ar' else LATIN


def plain_arabic(text):
    """Without vowel marks, stretching and hamza variants, for comparing only."""
    return MARKS.sub('', text).translate(str.maketrans('أإآٱ', 'اااا'))


# Bare interface words. A sentence model guesses at these ("Settings" became
# "Preparations"); the words themselves have one ordinary meaning on a screen.
LABELS = {plain_arabic(arabic): english for arabic, english in {
    'الإعدادات': 'Settings', 'إعدادات': 'Settings', 'الخيارات': 'Options', 'خيارات': 'Options', 'إلغاء': 'Cancel',
    'موافق': 'OK', 'نعم': 'Yes', 'لا': 'No', 'حفظ': 'Save', 'تحميل': 'Load', 'تنزيل': 'Download', 'رفع': 'Upload',
    'خروج': 'Exit', 'الخروج': 'Exit', 'إغلاق': 'Close', 'رجوع': 'Back', 'عودة': 'Back', 'العودة': 'Back',
    'متابعة': 'Continue', 'استمرار': 'Continue', 'استئناف': 'Resume', 'إيقاف مؤقت': 'Pause', 'إيقاف': 'Stop',
    'بدء': 'Start', 'ابدأ': 'Start', 'لعب': 'Play', 'تشغيل': 'Play', 'لعبة جديدة': 'New Game', 'تحميل اللعبة': 'Load Game',
    'حفظ اللعبة': 'Save Game', 'الخروج من اللعبة': 'Exit Game', 'إعادة المحاولة': 'Retry', 'إعادة التشغيل': 'Restart',
    'القائمة': 'Menu', 'القائمة الرئيسية': 'Main Menu', 'الرئيسية': 'Home', 'الصفحة الرئيسية': 'Home Page',
    'التالي': 'Next', 'السابق': 'Previous', 'تخطي': 'Skip', 'تطبيق': 'Apply', 'تأكيد': 'Confirm', 'حذف': 'Delete',
    'تعديل': 'Edit', 'تحرير': 'Edit', 'نسخ': 'Copy', 'لصق': 'Paste', 'قص': 'Cut', 'بحث': 'Search', 'ملف': 'File',
    'عرض': 'View', 'أدوات': 'Tools', 'مساعدة': 'Help', 'حول': 'About', 'إضافة': 'Add', 'إزالة': 'Remove',
    'إرسال': 'Send', 'مشاركة': 'Share', 'فتح': 'Open', 'طباعة': 'Print', 'تحديث': 'Update', 'تسجيل الدخول': 'Sign in',
    'تسجيل الخروج': 'Sign out', 'إنشاء حساب': 'Create account', 'اسم المستخدم': 'Username', 'كلمة المرور': 'Password',
    'البريد الإلكتروني': 'Email', 'اللغة': 'Language', 'الصوت': 'Sound', 'الموسيقى': 'Music', 'الشاشة': 'Display',
    'الرسومات': 'Graphics', 'التحكم': 'Controls', 'عناصر التحكم': 'Controls', 'الصعوبة': 'Difficulty', 'سهل': 'Easy',
    'متوسط': 'Medium', 'صعب': 'Hard', 'المستوى': 'Level', 'النقاط': 'Score', 'الصحة': 'Health', 'الذخيرة': 'Ammo',
    'الخريطة': 'Map', 'المخزون': 'Inventory', 'المهمة': 'Mission', 'المهام': 'Missions', 'الهدف': 'Objective',
    'الأهداف': 'Objectives', 'المتجر': 'Store', 'الأصدقاء': 'Friends', 'الرسائل': 'Messages', 'الإشعارات': 'Notifications',
    'الملف الشخصي': 'Profile', 'الحساب': 'Account', 'المزيد': 'More', 'الكل': 'All', 'جديد': 'New', 'انتهت اللعبة': 'Game Over',
    'جار التحميل': 'Loading', 'جاري التحميل': 'Loading', 'تم': 'Done', 'مغادرة': 'Leave', 'الترجمة': 'Subtitles',
}.items()}


# The same for English: "Save" had become "rescue", "Volume" a size and
# "Game over" its opposite. Words that depend on the app ("Run", "Reload",
# "Credits") are left to the sentence model.
ARABIC_LABELS = {
    'press': 'اضغط', 'hold': 'اضغط مطولاً', 'press and hold': 'اضغط مطولاً', 'press any key': 'اضغط أي مفتاح',
    'press any button': 'اضغط أي زر', 'back': 'رجوع', 'go back': 'رجوع', 'save': 'حفظ', 'save game': 'حفظ اللعبة',
    'load': 'تحميل', 'load game': 'تحميل اللعبة', 'new game': 'لعبة جديدة', 'continue': 'متابعة',
    'resume': 'استئناف', 'restart': 'إعادة التشغيل', 'retry': 'إعادة المحاولة', 'try again': 'حاول مرة أخرى',
    'quit': 'خروج', 'quit game': 'الخروج من اللعبة', 'exit': 'خروج', 'exit game': 'الخروج من اللعبة',
    'main menu': 'القائمة الرئيسية', 'menu': 'القائمة', 'settings': 'الإعدادات', 'options': 'الخيارات',
    'preferences': 'التفضيلات', 'controls': 'عناصر التحكم', 'controller': 'وحدة التحكم', 'keyboard': 'لوحة المفاتيح',
    'mouse': 'الفأرة', 'key bindings': 'تعيين المفاتيح', 'crouch': 'انحناء', 'prone': 'انبطاح', 'go prone': 'انبطح',
    'jump': 'قفز', 'sprint': 'ركض سريع', 'stance': 'الوضعية', 'stances': 'الوضعيات', 'inventory': 'المخزون',
    'backpack': 'حقيبة الظهر', 'map': 'الخريطة', 'objective': 'الهدف', 'objectives': 'الأهداف',
    'new objective': 'هدف جديد', 'current objective': 'الهدف الحالي', 'mission': 'المهمة', 'missions': 'المهام',
    'quest': 'المهمة', 'quests': 'المهام', 'side quest': 'مهمة جانبية', 'side quests': 'مهام جانبية',
    'mission failed': 'فشلت المهمة', 'mission complete': 'اكتملت المهمة', 'mission completed': 'اكتملت المهمة',
    'mission accomplished': 'أُنجزت المهمة', 'loading': 'جارٍ التحميل', 'saving': 'جارٍ الحفظ',
    'connecting': 'جارٍ الاتصال', 'searching': 'جارٍ البحث', 'updating': 'جارٍ التحديث',
    'installing': 'جارٍ التثبيت', 'downloading': 'جارٍ التنزيل', 'please wait': 'يرجى الانتظار',
    'paused': 'متوقف مؤقتًا', 'pause': 'إيقاف مؤقت', 'stop': 'إيقاف', 'start': 'بدء', 'health': 'الصحة',
    'ammo': 'الذخيرة', 'shield': 'الدرع', 'level': 'المستوى', 'score': 'النقاط', 'high score': 'أعلى نتيجة',
    'skip': 'تخطي', 'close': 'إغلاق', 'cancel': 'إلغاء', 'ok': 'موافق', 'yes': 'نعم', 'no': 'لا', 'accept': 'قبول',
    'decline': 'رفض', 'reject': 'رفض', 'apply': 'تطبيق', 'confirm': 'تأكيد', 'next': 'التالي', 'previous': 'السابق',
    'search': 'بحث', 'submit': 'إرسال', 'send': 'إرسال', 'home': 'الرئيسية', 'file': 'ملف', 'edit': 'تحرير',
    'view': 'عرض', 'help': 'مساعدة', 'tools': 'أدوات', 'insert': 'إدراج', 'format': 'تنسيق', 'share': 'مشاركة',
    'like': 'إعجاب', 'likes': 'الإعجابات', 'reply': 'رد', 'replies': 'الردود', 'subscribe': 'اشتراك',
    'subscribed': 'مشترك', 'subscribers': 'المشتركون', 'follow': 'متابعة', 'followers': 'المتابعون', 'post': 'منشور',
    'posts': 'المنشورات', 'comment': 'تعليق', 'comments': 'التعليقات', 'download': 'تنزيل', 'downloads': 'التنزيلات',
    'upload': 'رفع', 'update': 'تحديث', 'delete': 'حذف', 'remove': 'إزالة', 'add': 'إضافة', 'copy': 'نسخ',
    'paste': 'لصق', 'cut': 'قص', 'undo': 'تراجع', 'print': 'طباعة', 'sign in': 'تسجيل الدخول',
    'log in': 'تسجيل الدخول', 'login': 'تسجيل الدخول', 'sign out': 'تسجيل الخروج', 'log out': 'تسجيل الخروج',
    'logout': 'تسجيل الخروج', 'sign up': 'إنشاء حساب', 'create account': 'إنشاء حساب', 'password': 'كلمة المرور',
    'username': 'اسم المستخدم', 'email': 'البريد الإلكتروني', 'account': 'الحساب', 'profile': 'الملف الشخصي',
    'friends': 'الأصدقاء', 'messages': 'الرسائل', 'notifications': 'الإشعارات', 'checkout': 'إتمام الشراء',
    'add to cart': 'أضف إلى السلة', 'cart': 'سلة التسوق', 'buy now': 'اشترِ الآن', 'easy': 'سهل', 'normal': 'عادي',
    'medium': 'متوسط', 'hard': 'صعب', 'very hard': 'صعب جدًا', 'difficulty': 'الصعوبة', 'sound': 'الصوت',
    'audio': 'الصوت', 'music': 'الموسيقى', 'volume': 'مستوى الصوت', 'master volume': 'مستوى الصوت العام',
    'graphics': 'الرسومات', 'display': 'الشاشة', 'video': 'الفيديو', 'brightness': 'السطوع', 'resolution': 'الدقة',
    'fullscreen': 'ملء الشاشة', 'full screen': 'ملء الشاشة', 'language': 'اللغة', 'subtitles': 'الترجمة',
    'on': 'تشغيل', 'off': 'إيقاف', 'enabled': 'مفعّل', 'disabled': 'معطّل', 'enable': 'تفعيل', 'disable': 'تعطيل',
    'default': 'افتراضي', 'reset': 'إعادة تعيين', 'craft': 'تصنيع', 'crafting': 'التصنيع', 'equip': 'تجهيز',
    'use': 'استخدام', 'open': 'فتح', 'interact': 'تفاعل', 'pick up': 'التقاط', 'aim': 'تصويب',
    'shoot': 'إطلاق النار', 'attack': 'هجوم', 'dodge': 'مراوغة', 'heal': 'علاج', 'respawn': 'إعادة الظهور',
    'checkpoint': 'نقطة حفظ', 'autosave': 'حفظ تلقائي', 'game over': 'انتهت اللعبة', 'you died': 'لقد متّ',
    'you win': 'لقد فزت', 'you lose': 'لقد خسرت', 'victory': 'النصر', 'defeat': 'الهزيمة',
    'multiplayer': 'لعب جماعي', 'single player': 'لعب فردي', 'singleplayer': 'لعب فردي', 'online': 'متصل',
    'offline': 'غير متصل', 'store': 'المتجر', 'shop': 'المتجر', 'achievements': 'الإنجازات', 'weapon': 'السلاح',
    'weapons': 'الأسلحة', 'skills': 'المهارات', 'character': 'الشخصية', 'characters': 'الشخصيات',
    'vehicle': 'المركبة', 'enemy': 'عدو', 'enemies': 'الأعداء', 'distance': 'المسافة', 'time': 'الوقت',
    'speed': 'السرعة', 'warning': 'تحذير', 'error': 'خطأ', 'details': 'التفاصيل', 'learn more': 'معرفة المزيد',
    'show more': 'عرض المزيد', 'show less': 'عرض أقل', 'read more': 'قراءة المزيد', 'see more': 'عرض المزيد',
    'see all': 'عرض الكل', 'more': 'المزيد', 'all': 'الكل', 'new': 'جديد', 'done': 'تم', 'finish': 'إنهاء',
    'leave': 'مغادرة', 'join': 'انضمام', 'today': 'اليوم', 'yesterday': 'أمس', 'tomorrow': 'غدًا',
}


def label(text):
    """The usual English for a bare Arabic interface word, or None."""
    bare = re.sub(r'\s+', ' ', re.sub(r'[.…:!]+$', '', plain_arabic(text).strip())).strip()
    english = LABELS.get(bare)
    if english is None:
        return None
    ending = re.search(r'\s*([.…:!]+)$', text.strip())
    return english + (ending.group(1) if ending else '')


def arabic_label(text):
    """The usual Arabic for a bare English interface word, or None.

    "Stop!" and "No." are speech and stay with the sentence model.
    """
    found = re.fullmatch(r'\s*([A-Za-z][A-Za-z ]*?)\s*(\.{2,}|…|:)?\s*', text)
    arabic = found and ARABIC_LABELS.get(re.sub(r'\s+', ' ', found.group(1)).lower())
    return arabic + (found.group(2) or '') if arabic else None


SHORT_FORMS = {'mr', 'mrs', 'ms', 'dr', 'st', 'sgt', 'lt', 'col', 'gen', 'capt', 'cpt', 'cpl', 'pvt', 'prof', 'jr', 'sr',
               'vs', 'no', 'etc', 'inc', 'ltd', 'co', 'approx', 'dept', 'est', 'fig', 'vol', 'ft', 'mt', 'ave', 'a.m', 'p.m'}


def sentences(text):
    """The sentences of a line. The models learned from single sentences and
    sometimes leave out the second of two."""
    parts, start = [], 0
    for end in re.finditer(r'[.!?؟…]["\'”’)\]]*\s+(?=["\'“‘(\[]?[A-Z\u0621-\u064a])', text):
        word = text[start:end.start()].split()[-1:] or ['']
        bare = word[0].strip('"\'“‘([').rstrip('.').lower()
        if text[end.start()] == '.' and (len(bare) <= 1 and bare != 'i' or bare in SHORT_FORMS):
            continue  # "Dr. Smith", "J. Smith"
        parts.append(text[start:end.end()].strip())
        start = end.end()
    parts.append(text[start:].strip())
    return [part for part in parts if part]


HOLD_KEY = re.compile(r'^(\W*)Hold(\s+(?:down\s+)?(?:(?:[A-Z0-9@©®○◯△□×+\ue000-\ue007]{1,2}|[LR][123BT]|[LRM]MB|(?i:space|spacebar|shift|ctrl|alt|tab|enter)'
                      r'|\[[^\]]{1,12}\]|(?i:(?:left|right|middle)\s+(?:mouse(?:\s+button)?|click|stick|trigger|bumper)))\s+)?to\s+[A-Za-z])')


def plain_instruction(text):
    """"Hold E to open" reads to a sentence model like a contract to be held."""
    from .phrases import plainer
    return plainer(HOLD_KEY.sub(r'\1Press and hold\2', text))
