from pathlib import Path
import zipfile
root = Path('_test_tmp/exe_dist_20261204')
source = root / 'Virgo'
archive = Path('outputs/Virgo-Windows-login-test-20261204.zip')
archive.parent.mkdir(exist_ok=True)
files = [p for p in source.rglob('*') if p.is_file()]
for path in files:
    if path.name.lower() in {'.env', 'config.env'} or path.suffix.lower() in {'.sqlite', '.sqlite3', '.db'}:
        raise SystemExit('Unexpected credential or database file')
with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=3, allowZip64=True) as z:
    for path in files:
        z.write(path, path.relative_to(root))
with zipfile.ZipFile(archive) as z:
    error = z.testzip()
    print('ZIP entries:', len(z.infolist()), 'integrity:', error or 'OK')
    if error: raise SystemExit(1)
print('ZIP bytes:', archive.stat().st_size)
