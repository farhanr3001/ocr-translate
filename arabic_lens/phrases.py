"""Fixed Arabic for button prompts and stock phrases of games and apps.

The sentence model learned from prose. It reads "Hold to go prone" as being
liable to something and "Quit to desktop" as giving up a habit. These lines
have one settled meaning on a screen, so they need no model at all. Leave out
anything whose meaning depends on the program.
"""
import re

# What a button does, as it follows "press ...": لـ + verbal noun.
ACTIONS = {
    'open': 'للفتح', 'close': 'للإغلاق', 'interact': 'للتفاعل', 'use': 'للاستخدام', 'continue': 'للمتابعة',
    'start': 'للبدء', 'begin': 'للبدء', 'play': 'للعب', 'skip': 'للتخطي', 'cancel': 'للإلغاء', 'confirm': 'للتأكيد',
    'select': 'للاختيار', 'go back': 'للرجوع', 'return': 'للعودة', 'exit': 'للخروج', 'quit': 'للخروج', 'leave': 'للمغادرة',
    'enter': 'للدخول', 'join': 'للانضمام', 'ready up': 'للاستعداد', 'retry': 'لإعادة المحاولة', 'try again': 'لإعادة المحاولة',
    'restart': 'لإعادة التشغيل', 'respawn': 'للعودة إلى اللعب', 'pause': 'للإيقاف المؤقت', 'resume': 'للاستئناف',
    'jump': 'للقفز', 'double jump': 'للقفز المزدوج', 'crouch': 'للانحناء', 'go prone': 'للانبطاح', 'prone': 'للانبطاح',
    'lie down': 'للاستلقاء', 'stand up': 'للوقوف', 'stand': 'للوقوف', 'sit': 'للجلوس', 'sit down': 'للجلوس', 'slide': 'للانزلاق',
    'sprint': 'للركض السريع', 'run': 'للركض', 'walk': 'للمشي', 'move': 'للتحرك', 'dash': 'للاندفاع', 'dodge': 'للمراوغة',
    'roll': 'للتدحرج', 'climb': 'للتسلق', 'climb up': 'للتسلق', 'vault': 'للقفز فوق الحاجز', 'swim': 'للسباحة',
    'dive': 'للغوص', 'fly': 'للطيران', 'glide': 'للتحليق', 'look around': 'للنظر حولك', 'lean': 'للميل',
    'take cover': 'للاحتماء', 'hide': 'للاختباء', 'sneak': 'للتسلل', 'aim': 'للتصويب', 'aim down sights': 'للتصويب عبر المنظار',
    'shoot': 'لإطلاق النار', 'fire': 'لإطلاق النار', 'reload': 'لإعادة التلقيم', 'attack': 'للهجوم', 'block': 'للصد',
    'light attack': 'للهجوم الخفيف', 'heavy attack': 'للهجوم القوي', 'kick': 'للركل', 'punch': 'للكم',
    'parry': 'لصد الهجوم', 'counter': 'للهجوم المضاد', 'throw': 'للرمي', 'throw grenade': 'لرمي قنبلة يدوية',
    'throw a grenade': 'لرمي قنبلة يدوية', 'switch weapon': 'لتبديل السلاح', 'switch weapons': 'لتبديل السلاح',
    'change weapon': 'لتبديل السلاح', 'stabilize weapon': 'لتثبيت السلاح', 'steady aim': 'لتثبيت التصويب',
    'hold breath': 'لحبس الأنفاس', 'hold your breath': 'لحبس أنفاسك', 'zoom': 'للتكبير', 'zoom in': 'للتكبير',
    'zoom out': 'للتصغير', 'tag': 'لوضع علامة', 'tag enemy': 'لوضع علامة على العدو', 'mark': 'لوضع علامة',
    'heal': 'للعلاج', 'revive': 'للإنعاش', 'revive teammate': 'لإنعاش زميلك', 'pick up': 'للالتقاط', 'pickup': 'للالتقاط',
    'take': 'للأخذ', 'collect': 'للجمع', 'loot': 'لجمع الغنائم', 'search': 'للتفتيش', 'drop': 'للإسقاط', 'equip': 'للتجهيز',
    'craft': 'للتصنيع', 'build': 'للبناء', 'repair': 'للإصلاح', 'upgrade': 'للترقية', 'buy': 'للشراء', 'sell': 'للبيع',
    'talk': 'للتحدث', 'speak': 'للتحدث', 'read': 'للقراءة', 'listen': 'للاستماع', 'inspect': 'للفحص', 'examine': 'للفحص',
    'knock': 'لطرق الباب', 'unlock': 'لفتح القفل', 'pick the lock': 'لفتح القفل', 'open door': 'لفتح الباب',
    'open the door': 'لفتح الباب', 'close door': 'لإغلاق الباب', 'close the door': 'لإغلاق الباب', 'open map': 'لفتح الخريطة',
    'open the map': 'لفتح الخريطة', 'open inventory': 'لفتح المخزون', 'open the inventory': 'لفتح المخزون',
    'open the tutorial': 'لفتح الشرح التعليمي', 'open tutorial': 'لفتح الشرح التعليمي', 'open the menu': 'لفتح القائمة',
    'open menu': 'لفتح القائمة', 'open chest': 'لفتح الصندوق', 'open the chest': 'لفتح الصندوق',
    'drive': 'للقيادة', 'enter vehicle': 'لركوب المركبة', 'exit vehicle': 'للنزول من المركبة', 'accelerate': 'للتسارع',
    'brake': 'للفرملة', 'honk': 'لإطلاق البوق', 'mount': 'للركوب', 'dismount': 'للترجل', 'rotate': 'للتدوير',
    'place': 'للوضع', 'push': 'للدفع', 'pull': 'للسحب', 'grab': 'للإمساك', 'release': 'للإفلات', 'activate': 'للتفعيل',
    'toggle flashlight': 'لتشغيل المصباح أو إطفائه', 'use binocular mode': 'لاستخدام وضع المنظار',
    'quit binocular mode': 'للخروج من وضع المنظار', 'exit binocular mode': 'للخروج من وضع المنظار',
    'use binoculars': 'لاستخدام المنظار', 'save': 'للحفظ', 'load': 'للتحميل', 'fast travel': 'للانتقال السريع',
    'pay respects': 'لتقديم التعازي', 'view': 'للعرض', 'show scoreboard': 'لعرض لوحة النتائج', 'chat': 'للدردشة',
    'mute': 'لكتم الصوت', 'unmute': 'لإلغاء كتم الصوت', 'wake up': 'للاستيقاظ', 'sleep': 'للنوم', 'rest': 'للاستراحة',
}

PHRASES = {
    'quit to desktop': 'الخروج إلى سطح المكتب', 'exit to desktop': 'الخروج إلى سطح المكتب',
    'quit to main menu': 'الخروج إلى القائمة الرئيسية', 'exit to main menu': 'الخروج إلى القائمة الرئيسية',
    'return to main menu': 'العودة إلى القائمة الرئيسية', 'back to main menu': 'العودة إلى القائمة الرئيسية',
    'back to menu': 'العودة إلى القائمة', 'return to game': 'العودة إلى اللعبة', 'back to game': 'العودة إلى اللعبة',
    'are you sure': 'هل أنت متأكد', 'are you sure you want to quit': 'هل أنت متأكد من أنك تريد الخروج',
    'are you sure you want to exit': 'هل أنت متأكد من أنك تريد الخروج',
    'unsaved progress will be lost': 'سيُفقد التقدم غير المحفوظ',
    'any unsaved progress will be lost': 'سيُفقد أي تقدم غير محفوظ',
    'all unsaved progress will be lost': 'سيُفقد كل التقدم غير المحفوظ',
    'do not turn off your console': 'لا تُطفئ جهاز اللعب', 'do not turn off the power': 'لا تفصل الطاقة',
    'loading complete': 'اكتمل التحميل', 'download complete': 'اكتمل التنزيل', 'installation complete': 'اكتمل التثبيت',
    'everything is ready to go': 'كل شيء جاهز للانطلاق', 'ready to go': 'جاهز للانطلاق', 'are you ready': 'هل أنت مستعد',
    'saving game': 'جارٍ حفظ اللعبة', 'game saved': 'تم حفظ اللعبة', 'saving progress': 'جارٍ حفظ التقدم',
    'checkpoint reached': 'تم الوصول إلى نقطة الحفظ', 'loading game': 'جارٍ تحميل اللعبة',
    'please wait': 'يُرجى الانتظار', 'connection lost': 'انقطع الاتصال', 'reconnecting': 'جارٍ إعادة الاتصال',
    'waiting for players': 'في انتظار اللاعبين', 'searching for players': 'جارٍ البحث عن لاعبين',
    'looking for group': 'البحث عن مجموعة', 'match found': 'تم العثور على مباراة', 'your turn': 'دورك',
    'hold': 'اضغط مطولاً', 'press start': 'اضغط زر البدء', 'press start to begin': 'اضغط زر البدء للمتابعة',
    'objective complete': 'اكتمل الهدف', 'objective completed': 'اكتمل الهدف', 'objective failed': 'فشل الهدف',
    'mission complete': 'اكتملت المهمة', 'mission completed': 'اكتملت المهمة', 'mission accomplished': 'أُنجزت المهمة',
    'mission failed': 'فشلت المهمة', 'quest complete': 'اكتملت المهمة', 'quest completed': 'اكتملت المهمة',
    'quest updated': 'تم تحديث المهمة', 'quest accepted': 'تم قبول المهمة', 'objective updated': 'تم تحديث الهدف',
    'level up': 'ارتفع مستواك', 'level complete': 'اكتمل المستوى', 'achievement unlocked': 'تم فتح إنجاز',
    'trophy earned': 'حصلت على كأس', 'new item': 'عنصر جديد', 'inventory full': 'المخزون ممتلئ',
    'not enough gold': 'الذهب غير كافٍ', 'not enough money': 'المال غير كافٍ', 'not enough ammo': 'الذخيرة غير كافية',
    'out of ammo': 'نفدت الذخيرة', 'no ammo': 'لا توجد ذخيرة', 'low ammo': 'الذخيرة منخفضة', 'low health': 'الصحة منخفضة',
    'low battery': 'البطارية منخفضة', 'you are dead': 'لقد متّ', 'you have died': 'لقد متّ', 'you were killed': 'لقد قُتلت',
    'you win': 'لقد فزت', 'you lose': 'لقد خسرت', 'you lost': 'لقد خسرت', 'you won': 'لقد فزت', 'time is up': 'انتهى الوقت',
    'round over': 'انتهت الجولة', 'final round': 'الجولة الأخيرة', 'enemy spotted': 'تم رصد عدو',
    'enemies nearby': 'أعداء بالقرب منك', 'you have been spotted': 'لقد كُشف أمرك', 'you have been detected': 'لقد كُشف أمرك',
    'aim for the head': 'صوّب نحو الرأس', 'aim for the heart': 'صوّب نحو القلب', 'shoot the target': 'أطلق النار على الهدف',
    'shoot this target': 'أطلق النار على هذا الهدف', 'proceed to second target': 'انتقل إلى الهدف الثاني',
    'proceed to the next target': 'انتقل إلى الهدف التالي', 'tagging practice': 'تدريب على وضع العلامات',
    'target practice': 'تدريب على الرماية', 'shooting range': 'ميدان الرماية', 'hold your fire': 'أوقفوا إطلاق النار',
    'hold fire': 'أوقفوا إطلاق النار', 'cease fire': 'أوقفوا إطلاق النار', 'open fire': 'أطلقوا النار',
    'take cover': 'احتموا', 'get down': 'انبطحوا', 'fall back': 'تراجعوا', 'move out': 'انطلقوا', 'cover me': 'غطِّني',
    'watch out': 'انتبه', 'look out': 'انتبه', 'watch your back': 'احترس', 'behind you': 'خلفك', 'follow me': 'اتبعني',
    'hi there': 'مرحبًا', 'hey there': 'مرحبًا', 'hello there': 'مرحبًا', 'journal updated': 'تم تحديث السجل',
    'come on': 'هيا', "let's go": 'هيا بنا', 'hurry up': 'أسرع', 'stay down': 'ابقَ منخفضًا', 'stay back': 'ابتعد',
    'stay here': 'ابقَ هنا', 'wait here': 'انتظر هنا', 'well done': 'أحسنت', 'good job': 'أحسنت', 'nice shot': 'تصويبة رائعة',
    'good luck': 'حظًا موفقًا', 'never mind': 'لا عليك', 'no way': 'مستحيل', 'of course': 'بالطبع', 'you have my word': 'أعدك بذلك',
    'the deal is off': 'أُلغي الاتفاق', 'get out': 'اخرج', 'shut up': 'اصمت', 'leave me alone': 'دعني وشأني',
    "i'm down": 'لقد سقطت', 'revive me': 'أنعشني', 'heal me': 'عالجني', 'i need healing': 'أحتاج إلى علاج',
    'be right back': 'سأعود حالًا', 'good game': 'لعبة جيدة', 'well played': 'أحسنت اللعب', 'one more game': 'لعبة أخرى',
    'to be continued': 'يتبع', 'the end': 'النهاية', 'previously on': 'في الحلقات السابقة',
    'privacy policy': 'سياسة الخصوصية', 'terms of service': 'شروط الخدمة', 'forgot password': 'هل نسيت كلمة المرور',
    'create account': 'إنشاء حساب', 'add to cart': 'أضف إلى السلة', 'free shipping': 'شحن مجاني',
    'out of stock': 'نفد من المخزون', 'in stock': 'متوفر', 'learn more': 'اعرف المزيد', 'show more': 'عرض المزيد',
    'show less': 'عرض أقل', 'see all': 'عرض الكل', 'read more': 'اقرأ المزيد', 'watch later': 'المشاهدة لاحقًا',
    'up next': 'التالي', 'skip ad': 'تخطي الإعلان', 'skip ads': 'تخطي الإعلانات', 'skip intro': 'تخطي المقدمة',
    'skip recap': 'تخطي الملخص', 'next episode': 'الحلقة التالية', 'full screen': 'ملء الشاشة',
    'restart required': 'يلزم إعادة التشغيل', 'update available': 'يتوفر تحديث', 'update now': 'التحديث الآن',
    'remind me later': 'ذكّرني لاحقًا', 'not now': 'ليس الآن', "don't show again": 'عدم الإظهار مرة أخرى',
    "don't ask again": 'عدم السؤال مرة أخرى', 'no internet connection': 'لا يوجد اتصال بالإنترنت',
    'something went wrong': 'حدث خطأ ما', 'an error occurred': 'حدث خطأ', 'access denied': 'تم رفض الوصول',
    'file not found': 'الملف غير موجود', 'no results found': 'لم يتم العثور على نتائج',
}

KEY = (r"\[[^\]]{1,12}\]|[A-Z0-9@©®○◯△□×+]{1,2}|[LR][123BT]|[LRM]MB|F1[0-2]"
       r"|(?i:(?:left|right)\s+(?:shi?f?t|ctrl|control|alt)|space(?:\s?bar)?|shift|ctrl|alt|tab|enter|esc(?:ape)?|start)")
KEYS = '(?:' + KEY + r')(?:\s*(?:/|\+|(?i:or|and))\s*(?:' + KEY + '))*'
PROMPT = re.compile(r"\s*((?i:press and hold|hold down|hold|press|tap))\s+(?:(" + KEYS + r")\s+)?(?i:to)\s+([A-Za-z][A-Za-z' ]*?)\s*([.!]?)\s*")
VERBS = {'press': 'اضغط', 'tap': 'انقر', 'hold': 'اضغط مطولاً', 'hold down': 'اضغط مطولاً', 'press and hold': 'اضغط مطولاً'}
STOP = re.compile(r'\s*(.+?)\s*(\.{2,}|[.!?…:]|)\s*', re.S)


# A line of a game's list of controls: "Sprint Left Shift", "Jump Space".
# Keys keep the name printed on them. ("Shit": the reader's slip for "Shift".)
SIDE_KEY = r"(?i:left|right)\s+(?i:shi?f?t|ctrl|control|alt)"
WORD_KEY = r"(?i:space(?:\s?bar)?|shift|ctrl|alt|tab|enter|esc(?:ape)?)"  # Also everyday words.
SURE_KEY = SIDE_KEY + r"|[LRM]MB|F1[0-2]|F[1-9]"
IN_BRACKETS = r"\[\s*(?:" + SURE_KEY + '|' + WORD_KEY + r"|[A-Z0-9])\s*\]"
HINT = re.compile(r"\s*([A-Za-z][A-Za-z' ]*?)\s*[:–-]?\s*(?:\s((?i:hold|press|tap))\s+)?"
                  r"(" + IN_BRACKETS + r"|\b(?:" + SURE_KEY + '|' + WORD_KEY + r"|[B-HJ-Z]))\s*")
HOLD_KEY = re.compile(r"\s*(?i:press and hold|hold)\s+(" + IN_BRACKETS + '|' + SURE_KEY + '|' + WORD_KEY + r"|[LR][123BT]|[B-HJ-Z])\s*")
KEY_FIRST = re.compile(r"\s*(" + IN_BRACKETS + r")\s*[:–-]?\s*([A-Za-z][A-Za-z' ]*?)\s*")
PRESSED = re.compile(r"\s*([^\[\]()]*[A-Za-z][^\[\]()]*?)\s*(?:[\[(]\s*((?i:hold|press|tap))\s*[\])]?|\b((?i:hold|press|tap))\s*[\])])\s*")
PRESSED_FIRST = re.compile(r"\s*[\[(]\s*((?i:hold|press|tap))\s*[\])]\s*([^\[\]()]*[A-Za-z][^\[\]()]*?)\s*")
# Actions no one says before "tab", "space" or "enter" in any other sense.
MOVES = set("""jump, double jump, crouch, go prone, prone, sprint, run, walk, dash, dodge, roll, climb, climb up, vault, swim,
    dive, glide, sneak, aim, shoot, reload, attack, block, parry, light attack, heavy attack, kick, punch, interact, continue, skip, confirm, respawn, ready up,
    pause, resume, brake, accelerate, dismount, heal, revive, equip, slide""".replace('\n', ' ').split(','))
MOVES = {' '.join(move.split()) for move in MOVES}
MEASURE = re.compile(r'\s*(\d+(?:[.,]\d+)?)\s?((?i:in|ft|lbs?|oz))\.?\s*')
UNITS = {'in': 'بوصة', 'ft': 'قدم', 'lb': 'رطل', 'lbs': 'رطل', 'oz': 'أونصة'}


def _named(action):
    """What a control does as a label: "للقفز" (to jump) as "القفز"."""
    arabic = ACTIONS.get(_plain(action))
    if arabic is None or arabic == ACTIONS['play']:
        return arabic and 'اللعب'
    return 'ال' + arabic[2:] if arabic.startswith('لل') else arabic[1:]


def _key_name(key):
    key = re.sub(r'(?i)\b(left|right)\s+shi?f?t\b', lambda m: m.group(1) + (' SHIFT' if m.group(1).isupper() else ' Shift'), key)
    return re.sub(r'\s+', ' ', key).strip()


def control_hint(text):
    """(words to translate, their settled Arabic or None, what to add before
    and behind them) for a line that names a key or how to press it."""
    if found := PRESSED.fullmatch(text) or PRESSED_FIRST.fullmatch(text):
        first = found.re is PRESSED_FIRST
        action = found.group(2 if first else 1)
        way = f'({VERBS[_plain(found.group(1) if first else found.group(2) or found.group(3))]})'
        words, settled, before, behind = control_hint(action) or (action, _named(action), '', '')
        return (words, settled, f'{way} {before}', behind) if first else (words, settled, before, f'{behind} {way}')
    text = re.sub(r'(?<=[a-z]{3})(?=[B-HJ-Z]\s*$)', ' ', text)  # "KickF"
    if found := HINT.fullmatch(text):
        action, way, key = found.groups()
        settled, sure = _named(action), re.fullmatch(IN_BRACKETS + '|' + SURE_KEY, key)
        if way and settled and not re.search(r'\b(?i:to|and|or)$', action):
            return action, settled, '', f': {VERBS[_plain(way)]} على {_key_name(key)}'
        if not way and (sure or settled and (len(key) == 1 or _plain(action) in MOVES)):
            return action, settled, '', ' ' + _key_name(key)
    if found := KEY_FIRST.fullmatch(text):
        return found.group(2), _named(found.group(2)), _key_name(found.group(1)) + ' ', ''
    return None


def _plain(text):
    return re.sub(r'\s+', ' ', text).replace('’', "'").strip().lower()


def known_phrase(text):
    """The settled Arabic of a whole prompt or stock phrase, or None."""
    if calendar := clock(text):
        return calendar
    if measure := MEASURE.fullmatch(text):
        return f'{measure.group(1)} {UNITS[measure.group(2).lower()]}'
    prompt = PROMPT.fullmatch(text)
    if prompt and (action := ACTIONS.get(_plain(prompt.group(3)))):
        key = f' على {_key_name(prompt.group(2))}' if prompt.group(2) else ''
        key = re.sub(r'\s+and\s+', ' و', re.sub(r'\s+or\s+', ' أو ', key, flags=re.I), flags=re.I)
        return VERBS[_plain(prompt.group(1))] + key + ' ' + action + prompt.group(4)
    if found := HOLD_KEY.fullmatch(text):
        return f'{VERBS["hold"]} على {_key_name(found.group(1))}'
    phrase = STOP.fullmatch(text)
    arabic = phrase and PHRASES.get(_plain(phrase.group(1)))
    return arabic + phrase.group(2).replace('?', '؟') if arabic else None


DAYS = {'mon': 'الاثنين', 'tue': 'الثلاثاء', 'wed': 'الأربعاء', 'thu': 'الخميس', 'fri': 'الجمعة', 'sat': 'السبت', 'sun': 'الأحد'}
CLOCK = re.compile(r"\s*(?:(?i:day)\s+(\d{1,4})\b[\s,.:|-]*)?"
                   r"(?:((?i:mon|tue|wed|thu|fri|sat|sun))(?i:s?day|nesday|rsday|urday)?\b[\s,.]*(\d{1,2}\b(?!:))?[\s,.|-]*)?"
                   r"(?:(\d{1,2}:\d{2}|\d{3,4}(?=\s*[AaPp][Mm]\b))(?:\s*([AaPp])\.?[Mm]\b\.?)?)?\s*")
WEEKDAY = re.compile(r'\s*(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\.\s*')  # "Sun." is no star.


def clock(text):
    """A game's or desktop's calendar line ("Day 4 Thu 11:51 AM"), or None."""
    if found := WEEKDAY.fullmatch(text):
        return DAYS[found.group(1).lower()]
    found = CLOCK.fullmatch(text)
    if not found or sum(part is not None for part in found.groups()) < 2:
        return None  # "Sun" may be the sun, and a bare number needs no words.
    day, week, date, time, half = found.groups()
    if time and ':' not in time:  # The reader missed the two small dots.
        if not (1 <= int(time[:-2]) <= 12 and int(time[-2:]) < 60):
            return None
        time = f'{time[:-2]}:{time[-2:]}'
    parts = [day and f'اليوم {day}', week and DAYS[week.lower()] + (f' {date}' if date else ''),
             time and time + ({'a': ' صباحًا', 'p': ' مساءً'}[half.lower()] if half else '')]
    return '، '.join(part for part in parts if part)


# Words of games that the sentence model knows only in their everyday meaning,
# said in a way it understands.
PLAINER = [
    (re.compile(r'\b(?i:supply|supplies) chest(s?)\b'), r'supplies crate\1'),
    (re.compile(r'\b((?i:open|unlock|loot|search|find|locked|wooden|hidden|storage|loot))((?: (?:the|a|an|this|that|your|every|each))?) chest(s?)\b'), r'\1\2 crate\3'),
    (re.compile(r'\b((?i:the|your|any|some|more|all|their|our|this|that|of|for|new|rare|epic)) loot\b(?! (?:the|a|box))'), r'\1 spoils'),
    (re.compile(r'\b[Ww]ith ((?:your|the|a|an) [a-z]+(?: [a-z]+)?) equipped\b'), r'After equipping \1'),
    (re.compile(r'(?<!and )\b[Hh]old(?= (?:F1?\d|[A-Z0-9\ue000-\ue007]{1,2}|SHIFT|CTRL|ALT|TAB|SPACE|ESC|LMB|RMB|[LR][123BT]) and [a-z])'), 'Press and hold'),
    (re.compile(r'\bby holding(?= (?:F1?\d|[A-Z0-9\ue000-\ue007]{1,2}|SHIFT|CTRL|ALT|TAB|SPACE|ESC|LMB|RMB|[LR][123BT])(?!\w))'), 'by pressing and holding'),
    (re.compile(r'(?<=[A-Z0-9\ue000-\ue007\]] to aim)(?= (?:while|when|at|before|and)\b|[.!]?$)'), ' the weapon'),
]


def plainer(text):
    for pattern, words in PLAINER:
        text = pattern.sub(words, text)
    return text


def settled_words(arabic):
    """Names of things that the model only spells out."""
    arabic = re.sub('(?:ال)?بيكاكس الخاص بك', 'معولك', arabic)
    return re.sub(r'(ال)?بيكاكس\b', r'\1معول', arabic)
