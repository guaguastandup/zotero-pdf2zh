"""Verify the actual plugin and Server shipped together, including the two font licenses."""

import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile


def verify(build, archive):
    xpi, = Path(build).glob("*.xpi")
    with ZipFile(xpi) as plugin, ZipFile(archive) as server:
        version = json.loads(plugin.read("manifest.json"))["version"]
        if not re.search(rb'^__version__ = "' + re.escape(version.encode()) + rb'"\r?$',
                         server.read("server/server.py"), re.M):
            raise ValueError("Plugin and Server versions differ")
        js = b"\n".join(plugin.read(n) for n in plugin.namelist() if n.endswith(".js"))
        for token in (b"omniBilingual", b"omniFont", b".bilingual.pdf", b"omniPaperStatus"):
            if token not in js:
                raise ValueError(f"Plugin missing {token!r}")
        for family in ("Sans", "Serif"):
            for suffix in (".ttf.xz", "-OFL.txt"):
                if not server.read("server/omni_paper/" + family + suffix):
                    raise ValueError(f"Empty {family}{suffix}")
        print(f"OmniPaper {version}: matched {xpi.name} and {archive}")


if __name__ == "__main__":
    verify(*sys.argv[1:])
