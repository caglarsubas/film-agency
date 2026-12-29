"""Extract only the seven UI assets from the supplied Pictal kit. Never execute kit code."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

SRC = Path(__file__).resolve().parents[1] / "frontend/src"
TARGET = SRC / "brand-local/brand"
FILES = json.loads((SRC / "brand-manifest.json").read_text(encoding="utf-8"))


def extract(archive, target=TARGET):
    if target.resolve() != target.absolute():
        raise ValueError("Bağlantılı hedef kabul edilmiyor.")
    selection = {}
    with ZipFile(archive) as package:
        for name, digest in FILES.items():
            info = package.getinfo("Pictal Brand Kit/" + name)
            if info.file_size > 1_000_000:
                raise ValueError("Beklenmeyen dosya boyutu.")
            raw = package.read(info)
            if sha256(raw).hexdigest() != digest:
                raise ValueError("Marka dosyasının sürümü farklı.")
            path = target / Path(name).name
            if path.is_symlink() or (path.exists() and path.read_bytes() != raw):
                raise ValueError("Mevcut dosya korunuyor.")
            selection[path] = raw
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    for path, raw in selection.items():
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(raw)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("python3 -B araclar/marka.py KIT.zip")
    extract(sys.argv[1])
    print("Pictal • 2 SVG, 3 yazı tipi ve 2 lisans doğrulandı.")
