"""Build the small, licensed CPU-only translation models from official assets.

Usage: fetch_cpu_model.py [en-ar|ar-en ...]   (default: both directions)
"""
import hashlib
import json
import sys
from pathlib import Path
import requests
import sentencepiece as spm
from ctranslate2.converters import MarianConverter

ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    'en-ar': ('66fc22dc4ee77aeb1cfd186cfdb6bd658bba36bd', 'hplt-en-ar-int8-v1'),
    'ar-en': ('e96010bb0e443dd96d7c5fce62411db3f3910669', 'hplt-ar-en-int8-v1'),
}


def build(direction):
    revision, identity = MODELS[direction]
    repository = f'HPLT/translate-{direction}-v1.0-hplt_opus'
    download = ROOT / f'artifacts/models/hplt-{direction}'
    target = ROOT / f'arabic_lens/data/cpu-{direction}'
    download.mkdir(parents=True, exist_ok=True)
    target.mkdir(parents=True, exist_ok=True)
    pieces = f'model.{direction}.spm'
    sources = []
    for name in ['model.npz.best-chrf.npz', pieces, 'README.md']:
        path = download / name
        url = f'https://huggingface.co/{repository}/resolve/{revision}/{name}'
        if not path.exists():
            with requests.get(url, stream=True, timeout=90) as response:
                response.raise_for_status()
                with path.with_suffix(path.suffix + '.part').open('wb') as output:
                    for block in response.iter_content(1024 * 1024):
                        output.write(block)
            path.with_suffix(path.suffix + '.part').replace(path)
        sources.append(dict(file=name, url=url, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), bytes=path.stat().st_size))
        print(name, path.stat().st_size, flush=True)
    tokenizer = spm.SentencePieceProcessor(model_file=str(download / pieces))
    vocab = download / 'vocab.yml'
    vocab.write_text('\n'.join("'" + tokenizer.id_to_piece(i).replace("'", "''") + "': " + str(i)
        for i in range(tokenizer.get_piece_size())), encoding='utf-8')
    MarianConverter(str(download / 'model.npz.best-chrf.npz'), [str(vocab)]).convert(
        str(target / 'model'), quantization='int8', force=True)
    (target / 'sentencepiece.model').write_bytes((download / pieces).read_bytes())
    (target / 'MODEL_CARD.md').write_bytes((download / 'README.md').read_bytes())
    (target / 'sources.json').write_text(json.dumps(dict(id=identity, repository=repository,
        revision=revision, license='CC-BY-4.0', conversion='CTranslate2 int8, CPU', files=sources), indent=2), encoding='utf-8')
    print(direction, 'converted bytes:', sum(p.stat().st_size for p in target.rglob('*') if p.is_file()))


if __name__ == '__main__':
    for direction in sys.argv[1:] or MODELS:
        build(direction)
