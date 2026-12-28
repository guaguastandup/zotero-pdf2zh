"""Install a verified Fandol fixture into a disposable TinyTeX CI tree."""
import hashlib
import io
from pathlib import Path
import sys
import tarfile
import urllib.request

URL = "https://ftp.math.utah.edu/pub/tex/historic/systems/texlive/2025/tlnet-final/archive/fandol.tar.xz"
DIGEST = "0b71eebb1c9b9fbd1eb4281f8af3f6c1a556a394ba2b6eae69ed9bb76c5fa56a"


def install(root, data):
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Unexpected Fandol archive checksum")
    folder = root / "texmf-dist/fonts/opentype/public/fandol"
    folder.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as archive:
        for name in ("FandolSong-Regular.otf", "FandolSong-Bold.otf"):
            font = archive.extractfile("fonts/opentype/public/fandol/" + name).read()
            (folder / name).write_bytes(font)


if __name__ == "__main__":
    with urllib.request.urlopen(URL, timeout=90) as response:
        install(Path(sys.argv[1]), response.read(32 * 1024**2))
