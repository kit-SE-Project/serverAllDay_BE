"""Build a source-only ZIP without local state, real secrets, or downloaded tools."""
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT.parent / "artifacts" / "Server_Allday_Node_Helper_v0.2.0.zip"
OUTPUT.parent.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as archive:
    for file in sorted(ROOT.rglob("*")):
        relative = file.relative_to(ROOT)
        if not file.is_file() or any(part in {".runtime", "__pycache__", ".venv"} for part in relative.parts):
            continue
        if file.suffix in {".pyc", ".pyo"}:
            continue
        archive.write(file, Path("node-helper") / relative)
print(OUTPUT)
