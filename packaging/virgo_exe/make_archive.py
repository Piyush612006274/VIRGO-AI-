from pathlib import Path
import zipfile
root = Path('_test_tmp/exe_dist_20261203')
source = root / 'Virgo'
archive = Path('outputs/Virgo-experimental-windows-x64.zip')
archive.parent.mkdir(exist_ok=True)
files = list(source.rglob('*'))
for path in files:
    if path.is_file() and (path.name.lower() in {'.env', 'config.env'} or path.suffix.lower() in {'.sqlite', '.sqlite3', '.db'}):
        raise SystemExit('Unexpected credential or database filename: ' + str(path))
with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=3, allowZip64=True) as z:
    for path in files:
        if path.is_file():
            z.write(path, path.relative_to(root))
with zipfile.ZipFile(archive) as z:
    print('files:', len(z.infolist()), 'integrity:', z.testzip() or 'OK')
print('archive:', archive.resolve(), 'bytes:', archive.stat().st_size)
