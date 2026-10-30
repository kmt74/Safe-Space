from pathlib import Path
import zipfile

root=Path(__file__).resolve().parents[1]
target=root.parent/'outputs'/'SafeSpace_Source.zip'
excluded={'.venv','node_modules','dist','data','artifacts','logs','.git','.pytest_cache','__pycache__','test-results','playwright-report'}
with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as archive:
    for file in root.rglob('*'):
        relative=file.relative_to(root)
        if not file.is_file() or any(p in excluded for p in relative.parts):continue
        if file.name in {'.env','.local-pids.json'} or file.suffix in {'.pyc','.tsbuildinfo'}:continue
        archive.write(file,'safespace/'+relative.as_posix())
print(target)
