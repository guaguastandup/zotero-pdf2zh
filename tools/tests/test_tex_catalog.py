"""Catalog generation must not guess ambiguous ownership or trust one mirror."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("catalog", Path(__file__).resolve().parents[1] / "build_tex_catalog.py")
catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog)


def record(name, checksum="a" * 128, size=2048):
    return f"""name {name}
category Package
containersize {size}
containerchecksum {checksum}
docfiles size=3
 RELOC/doc/latex/demo/example.sty
runfiles size=3
 RELOC/tex/latex/demo/test.sty
 texmf-dist/tex/latex/demo/source.tex
 RELOC/tex/latex/demo/shell.exe
 RELOC/tex/latex/demo/format.cfg
"""


class CatalogTests(unittest.TestCase):
    def test_only_runtime_packages_with_matching_digest(self):
        db = catalog.owners(record("demo"))
        self.assertEqual(db, {"test.sty": ("demo", "a" * 128)})
        self.assertEqual(catalog.generate(db, db)[1], 1)
        for other in (record("demo", "b" * 128), record("second"), ""):
            self.assertEqual(catalog.generate(db, catalog.owners(other)), ("", 0))

    def test_reject_ambiguous_files_core_and_unusable_archives(self):
        for source in (
            record("demo") + "\n" + record("other"),
            record("latex"), record("demo-dev"), record("../demo"),
            record("demo", "bad"), record("demo", size=9 * 1024**2),
        ):
            self.assertEqual(catalog.owners(source), {})

    def test_metrics_fonts_maps_and_package_edges(self):
        metadata = {}
        data = record("demo").replace("runfiles size=3", "depend rsfs\ndepend bad/path\nrunfiles size=3")
        names = ["demo." + ext for ext in ("tfm", "vf", "pfb", "map", "enc", "otf", "ttf")]
        data += "".join(" RELOC/fonts/public/demo/" + name + "\n" for name in names)
        entries = catalog.owners(data, metadata)
        self.assertEqual(set(entries), {"test.sty", *names})
        self.assertEqual(metadata, {"demo": (2048, ["rsfs"])})
