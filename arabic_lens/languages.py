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


def label(text):
    """The usual English for a bare Arabic interface word, or None."""
    bare = re.sub(r'\s+', ' ', re.sub(r'[.…:!]+$', '', plain_arabic(text).strip())).strip()
    english = LABELS.get(bare)
    if english is None:
        return None
    ending = re.search(r'\s*([.…:!]+)$', text.strip())
    return english + (ending.group(1) if ending else '')
