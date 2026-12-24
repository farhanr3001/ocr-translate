"""The hidden helper that puts updated files in place once the app has closed."""
import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from arabic_lens.file_update import HELPER


def test_waits_for_a_file_that_is_still_held_after_the_app_closed(tmp_path):
    install, stage = tmp_path / 'app', tmp_path / 'prepared'
    install.mkdir(), stage.mkdir()
    # Stands in for the application: it starts without a window and stays open.
    shutil.copy(Path(os.environ['SystemRoot']) / 'System32' / 'cmd.exe', install / 'ArabicLens.exe')
    (install / 'words.txt').write_text('old')
    (install / 'retired.txt').write_text('old')
    (stage / 'words.txt').write_text('new')
    digest = hashlib.sha256((stage / 'words.txt').read_bytes()).hexdigest()
    ended = subprocess.Popen(['cmd', '/c', 'exit'])
    ended.wait()
    package = tmp_path / 'update.zip'
    package.write_bytes(b'')
    (tmp_path / 'job.json').write_text(json.dumps(dict(install=str(install), stage=str(stage), data=str(tmp_path), pid=ended.pid, package=str(package),
        manifest=dict(version='9.9.9', files={'words.txt': {'sha256': digest}}, removed={'retired.txt': {}}))))
    (tmp_path / 'apply.ps1').write_text(HELPER, encoding='utf-8-sig')
    # Readable, as while a virus scanner looks at it, but not to be written.
    kernel = ctypes.WinDLL('kernel32')
    kernel.CreateFileW.restype = ctypes.c_void_p
    held = ctypes.c_void_p(kernel.CreateFileW(str(install / 'words.txt'), 0x80000000, 1, None, 3, 0, None))
    assert held.value not in (None, ctypes.c_void_p(-1).value)
    threading.Timer(4, kernel.CloseHandle, (held,)).start()
    began = time.monotonic()
    subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(tmp_path / 'apply.ps1')],
                   timeout=40, creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL)
    result = json.loads((tmp_path / 'result.json').read_text(encoding='utf-8-sig'))
    if result.get('pid'):
        subprocess.run(['taskkill', '/PID', str(result['pid']), '/F'], capture_output=True)
    assert result['success'], result
    assert (install / 'words.txt').read_text() == 'new' and not (install / 'retired.txt').exists()
    assert time.monotonic() - began < 30
