import re
import html
import unicodedata
from pathlib import Path
from functools import lru_cache
from .languages import ARABIC, is_arabic, plain_arabic, source_of
from .models import TextBlock, Rect


def normalize(text):
    text = clean_source_text(text)
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"}))
    text = re.sub(r"\s+", " ", text).strip().casefold()
    if ARABIC.search(text):
        text = plain_arabic(text)
    # Periods at the end are equivalent, but retain questions/exclamations and internal punctuation.
    return text.rstrip(".").strip()


def western_digits(text):
    return text.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')).replace('٫', '.').replace('٬', ',')


def clean_translation(text):
    # Translation corpora/services sometimes return HTML-encoded punctuation.
    # Decode as plain text; never interpret markup or remove literal < > signs.
    for _ in range(2):
        decoded = html.unescape(text)
        if decoded == text:
            break
        text = decoded
    text = re.sub(r'(?<=\S) +(?=[،؛؟])', '', text)  # The models put a space before an Arabic comma.
    return western_digits(text).strip()


def clean_source_text(text):
    # Windows OCR can merge the last two dots of a small ellipsis into „.
    # Correct only this invalid English punctuation pair, not actual quotes.
    text = text.replace('.„', '...')
    text = re.sub(r'^\s*\ufffd\s*', '• ', text)
    # Only numeric multiplier contexts: never rewrite letters in names/prose.
    text = re.sub(r'\(([\dOolI|,]+)[xX]\)', lambda m: '(' + m[1].translate(str.maketrans('OoIl|', '00111')) + 'x)', text)
    # Emotes, emoji and inline icons are pictures, not words. OCR turns them
    # into stray glyphs ("CRASH •", "™", "❤"); drop those (and real emoji)
    # anywhere except a leading list bullet, so they never reach translation.
    def clean_line(line):
        head = re.match(r'^\s*[•●▪·*\-–]\s+(?=\S)', line)
        start = head.end() if head else 0
        body = re.sub(r'(?:(?<=\s)|^)[•●▪■□▣◆◇★☆♦♥❤✓✔✗✘™®©°¤§¶†‡※◎○◉⬤�]+(?=\s|$)', ' ', line[start:])
        body = re.sub('[\U0001F000-\U0001FAFF☀-➿①-⓿️‍]+', ' ', body)
        return line[:start] + re.sub(r'[ \t]{2,}', ' ', body).strip(' \t')
    return '\n'.join(clean_line(line) for line in text.split('\n'))


# Small words whose space the recogniser sometimes loses ("ifwe", "ona second").
BEFORE_A = 'on in is has for of to with at as by was had from like such'.split()
SMALL = frozenset('the if we you your will and that this with are was can to of in on for my his her our they he she it'.split())


@lru_cache(maxsize=4096)
def _separate(word):
    if word.endswith('a') and word[:-1] in BEFORE_A:
        return word[:-1] + ' a'  # Never ordinary English words by themselves.
    if len(word) < 4 or plausible_word(word):
        return word
    # Both halves must be words, one of them a small one: "thevan", "ifwe".
    # Compounds without a small word ("cooldown", "hitbox") stay whole.
    splits = [(word[:cut], word[cut:]) for cut in range(2, len(word) - 1)]
    found = [(a, b) for a, b in splits if (a in SMALL and a not in ('in', 'on', 'for', 'it', 'he') or b in SMALL)
             and (a in SMALL or len(a) >= 3 and plausible_word(a)) and (b in SMALL or len(b) >= 3 and plausible_word(b))]
    return ' '.join(found[0]) if len(found) == 1 else word


def _capital_i(match):
    """"Iast" is "last"; "lasked" at the start of a sentence is "I asked"."""
    word = match.group()
    if plausible_word(word):
        return word
    if word[0] == 'I' and len(word) > 2 and plausible_word('l' + word[1:]):
        return 'l' + word[1:]
    before = match.string[:match.start()].rstrip('"“‘\'( ')
    if word[0] == 'l' and len(word) > 3 and plausible_word(word[1:]) and (not before or before[-1] in '.!?:…'):
        return 'I ' + word[1:]
    return word


def repair_reading(text):
    """Undo certain recognition slips in an English sentence."""
    text = re.sub(r"(?<=[A-Za-z])(['’])(?:II|Il|lI|I1|1I|1l|l1|11)(?![A-Za-z0-9])", r'\1ll', text)  # "I'II wait"
    # A key and the "to" after it: "Press Fto open the door".
    text = re.sub(r'\b(Press|Hold|Tap|Hit|PRESS|HOLD|TAP|HIT) ([A-Z0-9])([Tt][Oo])\b', r'\1 \2 \3', text)
    text = re.sub(r"(?<![\w'’])l(?= [a-z]{2})", 'I', text)
    text = re.sub(r'(?<![\w.:,/-])(\d{1,3})O(?![\w-])', r'\g<1>0', text)  # "4O YEARS LATER"
    # "Why donftyou", "I dont know": the sign in the middle is easily lost.
    text = re.sub(r"\b((?:[Dd]o|[Dd]id|[Dd]oes|[Ii]s|[Aa]re|[Ww]as|[Ww]ere|[Hh]as|[Hh]ave|[Hh]ad|[Ww]ould|[Cc]ould|[Ss]hould)n)f?t(?=(?:you|he|she|it|we|they|i|be|know)?\b)",
                  r"\1't", text)
    text = re.sub(r"\b([Cc]an|[Ww]on)ft(?=(?:you|he|she|it|we|they|i|be)?\b)", r"\1't", text)
    # "Why don'tyou", "I'mfine": nothing follows the end of a contraction.
    text = re.sub(r"(?<=[A-Za-z])((?:n['’]t|['’](?:re|ll|ve|m|s)))([a-z]{2,16})\b",
                  lambda m: f'{m[1]} {m[2]}' if plausible_word(m[2]) else m[0], text)
    # The dots of "...you have" run together in a heavy outline.
    text = re.sub(r'^m(?=(?:you|your|and|but|the|that|this|then|with|just|not|for|we|they|she|his|her|because|or)\b)', '...', text)
    text = re.sub(r'(?<=\b[Tt]o )1[0o]{2}k(?= (?:at|around|for|inside|behind)\b)', 'look', text)  # "to look at"
    if len(text.split()) < 3:
        return text
    text = re.sub(r"\b[Il][a-z]{2,15}\b", _capital_i, text)
    return re.sub(r"(?<![\S])[a-z]{3,16}(?=[\s.,!?;:]|$)", lambda m: _separate(m.group()), text)


def protected_acronyms(text):
    if not re.search('[a-z]', text):
        return []  # All-caps headings still need normal Arabic translation.
    common = {'NFL', 'CPU', 'GPU', 'UI', 'API', 'RPG', 'MMO', 'XP', 'HP', 'DPS',
        'FPS', 'SDK', 'BIOS', 'HTML', 'HTTP', 'USB', 'VR', 'PC', 'FAQ', 'ID'}
    return list(dict.fromkeys(token for token in re.findall(r'\b[A-Z]{2,6}(?:\d{1,3})?\b', text)
        if token in common or not plausible_word(token)))


def preserves_acronyms(source, translated):
    return all(token in translated for token in protected_acronyms(source))


def label_key(text):
    text = normalize(text)
    return re.sub('[^0-9 \u0621-\u064a]' if is_arabic(text) else r"[^a-z0-9 ]", "", text).strip()


# A gauge or timer ("9 m/s", "x4.0", "117 m"): it changes constantly and is
# read at a glance, so it stays in the game like any other value.
READOUT = re.compile(r'\W*x?\d[\d.,:/]*\s*(?:m|km|cm|mm|m/s|km/h|mph|kph|kmh|kg|g|lbs?|ft|yd|s|ms|hp|xp|mp|fps|ping|°[cf]?|x)?\W*', re.IGNORECASE)


# The lettering of a key drawn beside a label ("Rhett [CTRL]") is no word.
KEY_NAME = re.compile(r'\W*(?:CTRL|CTR|SHIFT|ALT|TAB|ESC|Esc|LMB|RMB|MMB|F1[0-2]|F\d|[LR][123BT])\W*')


class TextFilterService:
    def __init__(self, settings):
        self.settings = settings

    def reason(self, block: TextBlock, manual=False):
        if source_of(self.settings) == 'ar':
            return self._arabic_reason(block, manual)
        text = block.text.strip()
        letters = re.findall(r"[A-Za-z]", text)
        if block.confidence is not None and block.confidence < 0.5:
            return "low confidence"
        lexical = re.sub(r'[$£€]?\d+(?:[.,]\d+)*(?:%|x)?', '', text)
        if not letters or len(letters) / max(1, len(re.sub(r"\s", "", lexical))) < 0.5:
            return "not English / noisy text"
        words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", text)
        if KEY_NAME.fullmatch(text):
            return 'key name'
        if re.fullmatch(r'\s*\d[\d.,]*\s*[kmb]\s*',text,re.IGNORECASE) or READOUT.fullmatch(text):
            return 'numeric value'
        if re.fullmatch(r'(?:[lLIi1zg68sS]|LO)[oO0]{1,2}|[oO]{2,4}', re.sub(r'[\s.,\-–|]', '', text)) and not re.fullmatch(r'\W*Zoo\W*|\W*[Ss]o\W*|\W*[Ll]o\W*', text):
            return 'numeric value'  # "600", "200" on a scale or gauge read as "goo", "zoo".
        if len(words) == 1 and len(words[0]) == 1 and words[0].casefold() not in ('a','i'):
            return 'single glyph / icon'
        if any(len(w) > 32 for w in words):
            return "noisy text"
        if not manual:
            # A game or social post can contain several invented names, item
            # names, and acronyms. Dictionary coverage is not an OCR confidence
            # score; rejecting such a sentence drops legitimate English text.
            # Combine it only with an OCR-specific corruption clue such as a
            # stray two-letter fragment or a midword capital in a long token.
            if len(words) >= 5:
                unknown = [word for word in words if not plausible_word(word)]
                fragments = any(len(word) <= 2 for word in unknown)
                damaged_case = any(re.search(r'[a-z][A-Z]', word) for word in unknown)
                if len(unknown) >= 3 and len(unknown) / len(words) > .4 and (fragments or damaged_case):
                    return 'low English plausibility'
            if self.settings.filter_ui:
                if self.is_ui_label(text):
                    return "simple UI label"
            if len(words) == 1 and len(words[0]) <= 2 and not plausible_word(words[0]):
                return "noisy text"
        return ""

    def _arabic_reason(self, block, manual):
        text = block.text.strip()
        letters = ARABIC.findall(text)
        if block.confidence is not None and block.confidence < .5:
            return 'low confidence'
        lexical = re.sub(r'[$£€]?\d+(?:[.,:/]\d+)*%?', '', text)
        if not letters or len(letters) / max(1, len(re.sub(r'\s', '', lexical))) < .5:
            return 'not Arabic / noisy text'
        if len(letters) == 1:
            return 'single glyph / icon'
        if max(map(len, text.split())) > 28:
            return 'noisy text'
        if not manual:
            if self.settings.filter_ui and self.is_ui_label(text):
                return 'simple UI label'
            # Scenery read as text comes out as one short, uncertain "word".
            if len(letters) <= 3 and block.confidence is not None and block.confidence < .85:
                return 'noisy text'
        return ''

    def is_ui_label(self, text):
        key = label_key(text)
        if source_of(self.settings) == 'ar':
            # The same list, matched by its Arabic column.
            from .ignore_labels import arabic_labels
            ignored = {label_key(t) for t in arabic_labels(self.settings)}
        else:
            ignored = {label_key(t) for t in self.settings.ignored}
        return bool(key) and key in ignored


@lru_cache(maxsize=1)
def english_vocabulary():
    return frozenset((Path(__file__).parent / 'data/english_words.txt').read_text(encoding='utf-8').splitlines())


def plausible_word(word):
    word = word.casefold()
    vocabulary = english_vocabulary()
    compounds = {'daywear', 'workwear', 'fae'}
    return word in compounds or word in vocabulary or word.rstrip("s") in vocabulary or (word.endswith("'s") and word[:-2] in vocabulary)


def watch_context(blocks):
    """Prefer dialogue/instructions over neighbouring labels in a large crop."""
    connectors = {'the', 'you', 'your', 'i', 'my', 'can', 'may', 'when', 'is', 'are', 'to', 'of', 'with', 'but', 'and', 'for', 'a', 'an'}
    sentences = []
    for block in blocks:
        words = re.findall(r"[a-z]+", block.text.casefold())
        if len(words) >= 8 and sum(w in connectors for w in words) >= 3:
            sentences.append((len(words), block))
    if sentences:
        return [max(sentences, key=lambda pair: pair[0])[1]]
    unique = {}
    for block in blocks:
        unique.setdefault(normalize(block.text), block)
    return list(unique.values())


TERMINATED = re.compile(r'[.!?…؟]["”’\')\]]*$')


# "Name:" or "Goal:" before the words; the reader sometimes sees ؛ for the colon.
ARABIC_SPEAKER = re.compile('^\\s*[\u0621-\u064a]{2,15}(?: [\u0621-\u064a]{2,15})?\\s?[:؛]')


def _char_width(line):
    return line.rect.w / max(1, len(line.text.strip()))


def column_widths(lines):
    """Widest neighbouring line in each line's column.

    A soft-wrapped line ends because its next word did not fit in this width.
    Neighbouring lines (above and below, overlapping horizontally) reveal that
    width even when the paragraph itself has only two short lines.
    """
    widths = {}
    for line in lines:
        width = line.rect.w
        reach = max(12, line.rect.h) * 4
        for other in lines:
            if other is line:
                continue
            horizontal = max(0, min(line.rect.right, other.rect.right) - max(line.rect.x, other.rect.x))
            if (horizontal > min(line.rect.w, other.rect.w) * .3
                    and abs(other.rect.y - line.rect.y) <= reach
                    and max(other.rect.h, line.rect.h) < min(other.rect.h, line.rect.h) * 1.6):
                width = max(width, other.rect.w)
        widths[id(line)] = width
    return widths


def hard_line_break(previous, line, column_width, area_width=None):
    """True when the writer (not wrapping) ended `previous` before `line`.

    Two independent signals: the previous line ends a sentence, or the next
    line starts a new capitalised phrase whose first word would have fitted at
    the end of the previous line, so a word-wrapping layout would never have
    broken there.
    """
    if TERMINATED.search(previous.text.rstrip()):
        return True
    words = line.text.split()
    if is_arabic(line.text) and len(words) >= 3 and len(previous.text.split()) >= 3:
        # Arabic has no capitals to tell a new line from a wrapped one.
        # Centred subtitles are one sentence, whichever line is longer.
        a, b = previous.rect, line.rect
        if abs(a.x + a.right - b.x - b.right) < 2 * b.h and abs(a.right - b.right) > b.h * .5:
            return False
    if not words or re.match(r'[a-z]', words[0]):
        # A lowercase start is the strongest continuation signal ("Continue /
        # through the tunnel"), even when the first line is unusually short.
        return False
    char = (_char_width(previous) + _char_width(line)) / 2
    first_word = len(words[0]) * char
    if column_width - previous.rect.w > first_word + char * 1.5:
        return True
    if area_width and re.match(r'[A-Z0-9"“]', words[0]) and line.rect.w < column_width * .85:
        # (A wrapped paragraph's middle lines run nearly full width; only a
        # short following line can be a separate line typed by the writer.)
        # The longest line of a paragraph shows no wrap width of its own. When
        # a capitalised line follows it and the read area (an editor, a chat
        # pane, a selection around a text box) had plenty of room left for its
        # first word, the writer started a new line rather than wrapping.
        room = area_width - previous.rect.right
        return room > first_word + char * 2 and room > area_width * .25
    return False


def _same_arabic_column(block, line):
    """An Arabic paragraph shares its right edge; subtitles share their centre."""
    last = getattr(block, '_last_line', block).rect
    return (abs(last.right - line.rect.right) < line.rect.h
            or abs(last.x + last.right - line.rect.x - line.rect.right) < 2 * line.rect.h)


def goes_on(left_text, left, right_text, right):
    """Two pieces found on one row are one sentence: "center of the screen to
    Tag" and "him". A small first letter close behind the other piece says so."""
    low, high = sorted((left.h, right.h))
    return bool(re.match('[a-z]', right_text) and re.search('[A-Za-z,]$', left_text) and high < 1.6 * low
                and min(left.bottom, right.bottom) - max(left.y, right.y) > .6 * low
                and -.2 * low < right.x - left.right < 1.1 * high)


def continued_rows(lines):
    from .icons import joined
    for right in sorted(lines, key=lambda line: line.rect.x):
        left = next((line for line in lines if line is not right and line.container == right.container
                     and goes_on(line.text, line.rect, right.text, right.rect)), None)
        if left is not None:
            text, icons = joined(left, right)
            whole = TextBlock(text, left.rect.union(right.rect), left.confidence, False, left.container, icons=icons)
            lines = [whole if line is left else line for line in lines if line is not right]
    return lines


def group_lines(lines, area_width=None):
    """Join vertically adjacent lines in the same column, never individual words."""
    from .icons import joined
    blocks = []
    widths = column_widths(lines)
    for line in sorted(lines, key=lambda b: (b.rect.y, b.rect.x)):
        best = None
        for block in reversed(blocks):
            last = getattr(block, '_last_line', None)
            if last is not None and hard_line_break(last, line,
                    max(widths.get(id(last), last.rect.w), widths.get(id(line), line.rect.w)), area_width):
                continue
            from .chat import is_speaker_line
            if is_speaker_line(line.text) or ARABIC_SPEAKER.match(line.text):
                break  # Every chat/dialogue speaker line starts its own block.
            if is_list_item(line.text) or is_list_item(block.text):
                # Each bullet/numbered item is a separate translation anchor.
                # An indented continuation can still belong to that item.
                indented = (line.rect.right < block.rect.right - 5 if is_arabic(block.text)
                            else line.rect.x > block.rect.x + 5)
                if is_list_item(line.text) or not indented:
                    continue
            if block.text.rstrip().endswith(':'):
                continue
            continuation = (not line.container and not block.container
                and not re.search(r'[.!?:]$', block.text.rstrip())
                and (bool(re.match(r'[a-z]',line.text)) or is_arabic(line.text) and _same_arabic_column(block, line))
                and (len(block.text.split()) >= 4 or len(line.text.split()) >= 3))
            if (line.standalone or block.standalone) and not continuation:
                continue
            if line.container != block.container:
                continue
            if block.text.isupper() and len(block.text.split()) <= 6 and not line.text.isupper():
                continue  # Separate compact headings/nameplates from dialogue.
            a, b = block.rect, line.rect
            previous_height = getattr(block, '_line_height', a.h)
            # Windows OCR reports a short height for words without ascenders
            # or descenders ("arrive"); a lowercase continuation may differ more.
            sentence = continuation or (line.container and re.search('[A-Za-z,]$', block.text) and re.match('[a-z]', line.text)
                                        and min(len(block.text.split()), len(line.text.split())) >= 4)
            if max(previous_height, b.h) > min(previous_height, b.h) * (2.2 if sentence else 1.4):
                continue
            horizontal = max(0, min(a.right, b.right) - max(a.x, b.x)) / max(1, min(a.w, b.w))
            gap = b.y - a.bottom
            # Boxes of outlined subtitles are tall: those of two rows overlap.
            if -max(4, min(previous_height, b.h) * .25) <= gap <= max(6, max(previous_height,b.h) * .7) and horizontal > .3:
                best = block
                break
        if best:
            best.standalone = False
            best.text, best.icons = joined(best, line)
            best.rect = best.rect.union(line.rect)
            best._line_height = line.rect.h
            best._last_line = line
            best._lines = getattr(best, '_lines', []) + [line]
            if best.confidence is not None and line.confidence is not None:
                best.confidence = min(best.confidence, line.confidence)
        else:
            block = TextBlock(line.text, line.rect, line.confidence, line.standalone, line.container, icons=line.icons)
            block._last_line = line
            block._lines = [line]
            blocks.append(block)
    return blocks


def is_list_item(text):
    # "Label: 12" rows are list items; a clock time ("23:33 Name: hi",
    # "The ferry leaves at 18:45") is not.
    if re.match(r'^\s*\[?\d{1,2}:\d{2}', text):
        return False
    return bool(re.match(r'^\s*(?:[•●▪·*\-–\ufffd]\s*|\d+[.)]\s+|[^.!?]{1,45}(?:(?<!\d):\s*|:\s+)[$£€]?\d)', text))


def align_list_columns(blocks):
    """RTL bullets share one right edge while retaining separate row anchors."""
    runs, run = [], []
    for block in blocks:
        if is_list_item(block.text) and (not run or (block.container == run[-1].container and abs((block.rect.right - run[-1].rect.right) if is_arabic(block.text) else (block.rect.x - run[-1].rect.x)) < 12 and 0 <= block.rect.y - run[-1].rect.bottom <= max(12, block.rect.h))):
            run.append(block)
        else:
            if run: runs.append(run)
            run = [block] if is_list_item(block.text) else []
    if run: runs.append(run)
    for run in runs:
        if len(run) < 2:
            continue
        if is_arabic(run[0].text):
            # English rows line up at the left of the Arabic list.
            left = min(block.rect.x for block in run)
            for block in run:
                widened = Rect(left, block.rect.y, block.rect.right - left, block.rect.h)
                if not any(other not in run and other.rect.overlap(widened) > .1 for other in blocks):
                    block.rect = widened
            continue
        right = max(block.rect.right for block in run)
        for block in run:
            widened = Rect(block.rect.x, block.rect.y, right - block.rect.x, block.rect.h)
            if not any(other not in run and other.rect.overlap(widened) > .1 for other in blocks):
                block.rect = widened
    return blocks


def belongs_to_region(block, region):
    if block.rect.overlap(region) > .6:
        return True
    horizontal = max(0, min(block.rect.right, region.right) - max(block.rect.x, region.x))
    if block.standalone and len(block.text.split()) <= 3 and horizontal > block.rect.w * .6:
        # A text grid's final row can lie just beyond the morphology candidate.
        # Keep independent labels from the bounded context crop, not a union.
        if -32 <= block.rect.y - region.bottom <= 48 or 0 <= region.y - block.rect.bottom <= 48:
            return True
    # Nearby headings are useful even when the detector finds only their body.
    return len(block.text.split()) <= 3 and 0 <= region.y - block.rect.bottom < 64 and horizontal > min(block.rect.w, region.w) * .5
