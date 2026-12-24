"""Fetch the bundled text reader (line detector, Arabic and Latin/number recognizers) from PaddlePaddle.

The assets are small ONNX files under Apache-2.0. Character lists are taken
from the published configuration so the application needs no YAML parser.
"""
import hashlib
import json
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'arabic_lens/data/reader'
MODELS = {
    'detector': ('PaddlePaddle/PP-OCRv6_tiny_det_onnx', '2ba1506c0380b8f0b03dd142459aac66d4421f6c'),
    'arabic': ('PaddlePaddle/arabic_PP-OCRv5_mobile_rec_onnx', '14aaedcd75825982689ecf5cd64ab33ee083215a'),
    'latin': ('PaddlePaddle/PP-OCRv6_tiny_rec_onnx', '2612ab37152ae0a677521bae4e1e3d4fb4cf7c30'),
}


def characters(configuration):
    listed, inside = [], False
    for line in configuration.splitlines():
        if line.strip() == 'character_dict:':
            inside = True
        elif inside:
            entry = re.match(r'  - (.*)$', line)
            if not entry:
                break
            value = entry[1]
            if value[:1] == "'" and value[-1:] == "'":
                value = value[1:-1].replace("''", "'")
            elif value[:1] == '"' and value[-1:] == '"':
                value = json.loads(value)
            listed.append(value)
    return listed


if __name__ == '__main__':
    TARGET.mkdir(parents=True, exist_ok=True)
    sources = []
    for name, (repository, revision) in MODELS.items():
        for file in ('inference.onnx', 'inference.yml'):
            url = f'https://huggingface.co/{repository}/resolve/{revision}/{file}'
            data = urllib.request.urlopen(url, timeout=90).read()
            sources.append(dict(file=file, url=url, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data)))
            if file.endswith('.onnx'):
                (TARGET / f'{name}.onnx').write_bytes(data)
            elif listed := characters(data.decode('utf-8')):
                (TARGET / f'{name}.txt').write_text('\n'.join(listed), encoding='utf-8')
                print(name, len(listed), 'characters')
    (TARGET / 'sources.json').write_text(json.dumps(dict(license='Apache-2.0', models=MODELS, files=sources), indent=2), encoding='utf-8')
    print('bytes:', sum(p.stat().st_size for p in TARGET.iterdir()))
