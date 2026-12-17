# Run from repository root using python -m PyInstaller packaging/virgo_exe/Virgo.spec
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, collect_all

root = Path(SPECPATH).resolve().parents[1]
frontend = root / 'VIRGO AI1' / 'Frontend'
backend = root / 'VIRGO AI1' / 'Backend'
assets = frontend / 'apps' / 'desktop' / 'assets'
hidden = collect_submodules('apps') + collect_submodules('virgo')
speaker_data, speaker_bins, speaker_hidden = collect_all('sherpa_onnx')
hidden += speaker_hidden
hidden += ['sounddevice', 'numpy', 'av', 'playwright.sync_api', 'google.genai', 'pywinauto', 'win32crypt', 'virgo._rust_core', 'sherpa_onnx']
a = Analysis([str(root / 'packaging' / 'virgo_exe' / 'entry.py')],
    pathex=[str(frontend), str(backend)],
    datas=[(str(assets), 'apps/desktop/assets'), *[(str(root / 'VIRGO AI1' / 'Database' / 'models' / 'faster-whisper-base' / n), 'runtime_models/speech') for n in ('model.bin','config.json','tokenizer.json','vocabulary.txt')], (str(root / 'VIRGO AI1' / 'Database' / 'models' / 'speaker' / 'campplus.onnx'), 'runtime_models/speaker'), *speaker_data], binaries=speaker_bins,
    hiddenimports=hidden, hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=['pytest', 'IPython', 'jupyter', 'notebook', 'matplotlib', 'tensorflow'],
    noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Virgo', debug=False,
          bootloader_ignore_signals=False, strip=False, upx=False, console=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='Virgo')
