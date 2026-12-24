"""Bundled CPU translation: no account, network or local server required."""
import asyncio
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .languages import letters_of, other, sentences, source_of
from .phrases import control_hint, known_phrase
from .translation import TranslationError
from .text import clean_translation, protected_acronyms, clean_source_text

MODEL_ID = 'hplt-en-ar-int8-v1'
MODEL_IDS = {'en': MODEL_ID, 'ar': 'hplt-ar-en-int8-v1'}


class OfflineTranslationProvider:
    def __init__(self, source='en'):
        self.source = source
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='Local Arabic')
        self.model = self.tokenizer = None
        self.pending = []
        self.dispatcher = None

    def _initialize(self):
        import ctypes
        kernel = ctypes.WinDLL('kernel32')
        kernel.GetCurrentThread.restype = ctypes.c_void_p
        kernel.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
        kernel.SetThreadPriority(kernel.GetCurrentThread(), -1)
        if self.model is None:
            # Keep model weights ready between captures without MKL's much
            # larger packed matrix allocation. The model and beam are unchanged.
            os.environ.setdefault('CT2_PACKED_GEMM', '0')
            # Its helper thread would spin for 200 ms after every sentence,
            # waiting for more work. A millisecond gives the same speed.
            os.environ.setdefault('KMP_BLOCKTIME', '1')
            import ctranslate2
            import sentencepiece
            root = Path(__file__).parent / f'data/cpu-{self.source}-{other(self.source)}'
            self.tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(root / 'sentencepiece.model'))
            self.model = ctranslate2.Translator(str(root / 'model'), device='cpu',
                compute_type='int8', inter_threads=1, intra_threads=2)

    def _translate(self, text, cancelled=None, keep=()):
        try:
            if cancelled and cancelled.is_set():
                raise asyncio.CancelledError()
            # Give gameplay priority over this one CPU worker. Never change a
            # game's process, priority or graphics device.
            self._initialize()
            text = clean_source_text(text)
            original_text = text
            replacements = {}
            for token in list(dict.fromkeys(protected_acronyms(text) + list(keep))):
                index = len(replacements)
                marker = f'ZXQ{index}ZX'
                while marker in text:
                    index += 1
                    marker = f'ZXQ{index}ZX'
                replacements[marker] = token
                text = re.sub(r'\b' + re.escape(token) + r'\b', marker, text)
            # Bound each input without truncating long dialogue or descriptions.
            chunks, current = [], ''
            for word in text[:6000].split():
                if len(current) + len(word) > 450:
                    chunks.append(current)
                    current = ''
                current += (' ' if current else '') + word
            if current:
                chunks.append(current)
            translated = []
            for chunk in chunks:
                if cancelled and cancelled.is_set():
                    raise asyncio.CancelledError()
                result = self.model.translate_batch([self.tokenizer.encode(chunk, out_type=str)],
                    beam_size=2, max_decoding_length=512)[0]
                translated.append(self.tokenizer.decode(result.hypotheses[0]))
            if cancelled and cancelled.is_set():
                raise asyncio.CancelledError()
            arabic = clean_translation(' '.join(translated))
            for marker, token in replacements.items():
                pattern = r'\b' + r'\s*'.join(re.escape(c) for c in marker) + r'\b'
                arabic, restored = re.subn(pattern, token, arabic, flags=re.IGNORECASE)
                if not restored:
                    # Some fonts/context make the model transliterate markers.
                    # Fall back to translating the surrounding clauses, keeping
                    # the protected letters verbatim rather than guessing them.
                    tokens = list(replacements.values())
                    parts = re.split(r'\b(' + '|'.join(re.escape(t) for t in tokens) + r')\b', original_text)
                    return ' '.join(part if part in tokens or not re.search('[A-Za-z]{2}', part)
                        else self._translate(part.strip(), cancelled) for part in parts if part.strip())
            if not letters_of(other(self.source)).search(arabic):
                raise TranslationError('translation_failed')
            return arabic
        except TranslationError:
            raise
        except Exception:
            raise TranslationError('local_unavailable') from None

    def _batch(self, entries):
        """One CPU worker, same beam quality, several independent inputs."""
        self._initialize()
        answers = [None] * len(entries)
        plain = [(i,text) for i,(text,_,cancelled,keep) in enumerate(entries)
                 if not cancelled.is_set() and len(text) <= 450 and not protected_acronyms(text) and not keep]
        if plain:
            try:
                results = self.model.translate_batch([self.tokenizer.encode(clean_source_text(text), out_type=str)
                    for _,text in plain], beam_size=2, max_decoding_length=512)
                for (i,_),result in zip(plain,results):
                    arabic = clean_translation(self.tokenizer.decode(result.hypotheses[0]))
                    answers[i] = arabic if letters_of(other(self.source)).search(arabic) else TranslationError('translation_failed')
            except Exception:
                # One malformed batch must not discard all the independent texts.
                pass
        for i,(text,_,cancelled,keep) in enumerate(entries):
            if cancelled.is_set():
                continue
            if answers[i] is None:
                try:
                    answers[i] = self._translate(text,cancelled,keep)
                except asyncio.CancelledError:
                    pass
                except Exception as exc:
                    answers[i] = exc
        return answers

    async def _dispatch(self):
        while self.pending:
            # Coalesce concurrent regions without waiting for an entire screen.
            await asyncio.sleep(.008)
            batch, self.pending = self.pending[:8], self.pending[8:]
            batch = [entry for entry in batch if not entry[1].cancelled()]
            if not batch:
                continue
            try:
                answers = await asyncio.get_running_loop().run_in_executor(self.executor,self._batch,batch)
            except Exception:
                answers = [TranslationError('local_unavailable')] * len(batch)
            for (_,future,_,_), answer in zip(batch,answers):
                if not future.done():
                    if isinstance(answer,Exception): future.set_exception(answer)
                    elif answer is None: future.cancel()
                    else: future.set_result(answer)

    async def translate(self, text, keep=()):
        parts = sentences(text)
        if len(parts) > 1:
            try:
                return ' '.join(await asyncio.gather(*(self._one(part,
                    [token for token in keep if re.search(r'\b' + re.escape(token) + r'\b', part)]) for part in parts)))
            except TranslationError as exc:
                if exc.code != 'translation_failed':
                    raise  # Otherwise one part had nothing to translate ("OK. Bye.").
        return await self._one(text, keep)

    async def _one(self, text, keep=()):
        if self.source == 'en':
            if settled := known_phrase(text):
                return settled
            if hint := control_hint(text):
                words, settled, before, behind = hint
                return before + (settled or await self._one(words, [token for token in keep if token in words.split()])) + behind
        cancelled = threading.Event()
        future = asyncio.get_running_loop().create_future()
        self.pending.append((text,future,cancelled,tuple(keep)))
        if self.dispatcher is None or self.dispatcher.done():
            self.dispatcher = asyncio.create_task(self._dispatch())
        try:
            return await future
        except asyncio.CancelledError:
            cancelled.set()
            raise

    async def close(self):
        if self.dispatcher:
            self.dispatcher.cancel()
            await asyncio.gather(self.dispatcher,return_exceptions=True)
        for _,future,cancelled,_ in self.pending:
            cancelled.set(); future.cancel()
        self.pending.clear()
        self.executor.shutdown(wait=False, cancel_futures=True)


class TranslationProvider:
    """Settings can change without rebuilding the processing pipeline."""
    def __init__(self, settings):
        from .translation import HttpTranslationProvider
        self.settings = settings
        self.locals = {}
        self.remote = HttpTranslationProvider(settings)

    @property
    def local(self):
        """The bundled model for the chosen direction; loaded on first use."""
        source = source_of(self.settings)
        if source not in self.locals:
            self.locals[source] = OfflineTranslationProvider(source)
        return self.locals[source]

    async def prepare(self):
        # Use the existing batch worker so a real request arriving during startup
        # shares the same model load. This bypasses the cache and history.
        if self.settings.provider == 'Built-in offline' and self.local.dispatcher is None:
            await self.local.translate('النافذة مفتوحة.' if source_of(self.settings) == 'ar' else 'The window is open.')

    async def translate(self, text, keep=()):
        if self.settings.provider == 'Built-in offline':
            return await self.local.translate(text, keep=keep)
        return await self.remote.translate(text)

    async def release_unused(self):
        """Free the other direction's model after the languages were swapped."""
        for source in [s for s in self.locals if s != source_of(self.settings)]:
            await self.locals.pop(source).close()

    async def close(self):
        for local in self.locals.values():
            await local.close()
        await self.remote.close()
