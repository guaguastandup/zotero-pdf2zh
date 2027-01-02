import hashlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from omni_paper import tex_setup as tex


class Download(io.BytesIO):
    headers = {}
    status = 200

    def geturl(self):
        return "https://example.invalid/fixture"


class TeXSetup(unittest.TestCase):
    def test_verified_atomic_install_retry_and_reuse(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name in ("xelatex", "xdvipdfmx"):
                z.writestr("TinyTeX/bin/windows/" + name + ".exe", b"test")
        data = buf.getvalue()
        asset = ("tiny.zip", len(data), hashlib.sha256(data).hexdigest())
        with (
            TemporaryDirectory() as tmp,
            patch.object(tex, "_root", return_value=Path(tmp) / "tex"),
            patch.object(tex, "_status", dict(stage="idle")),
            patch.object(tex.sys, "platform", "win32"),
            patch.object(tex.platform, "machine", return_value="AMD64"),
            patch.dict(tex.os.environ, {"OMNI_TEX_AUTO": "1"}),
            patch.object(
                tex.urllib.request,
                "urlopen",
                side_effect=[
                    Download(b"!" * len(data)),
                    Download(b"!" * len(data)),
                    Download(data),
                ],
            ) as fetch,
        ):
            tex._worker(asset)
            self.assertEqual(tex.setup()["stage"], "failed")
            self.assertFalse(tex._root().exists())
            tex._worker(asset)
            self.assertEqual(tex.setup(True)["stage"], "ready")
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(tex.managed_bin().name, "windows")

    def test_single_download_and_explicit_disable(self):
        with (
            patch.object(tex, "_status", dict(stage="idle")),
            patch.object(tex, "managed_bin", return_value=None),
            patch.object(tex, "_asset", return_value=("test.zip", 1, "fake")),
            patch.object(tex.shutil, "which", return_value="bwrap"),
            patch.object(tex.threading, "Thread") as worker,
            patch.dict(tex.os.environ, {"OMNI_TEX_AUTO": "0"}),
        ):
            self.assertEqual(tex.setup(True)["stage"], "disabled")
            tex.os.environ["OMNI_TEX_AUTO"] = "1"
            self.assertEqual(tex.setup()["stage"], "idle")
            worker.assert_not_called()
            tex.setup(True)
            tex.setup(True)
            worker.return_value.start.assert_called_once()

    def test_mlsys_missing_packages_have_verified_sources(self):
        from omni_paper.paper_native import prepare_missing

        with TemporaryDirectory() as folder, patch.dict(
            "os.environ", OMNI_TEXMF=folder, OMNI_TEX_AUTO="1"
        ), patch.object(tex, "fetch_verified", side_effect=ValueError("checksum")) as fetch:
            for name in ("outlines", "paralist", "fnpct", "translations"):
                with self.subTest(package=name):
                    fetch.reset_mock()
                    self.assertFalse(prepare_missing(name + ".sty", lambda: None))
                    fetch.assert_called_once()
                    _, urls, digest = fetch.call_args.args
                    self.assertTrue(all(u.endswith("/" + name + ".tar.xz") for u in urls))
                    self.assertRegex(digest, r"^[a-f0-9]{128}$")
                    self.assertFalse(list(Path(folder).rglob("*.sty")))

    def test_lookup_is_local_exact_and_does_not_request_private_files(self):
        from omni_paper.paper_native import package_for, prepare_missing

        with patch.object(tex, "fetch_verified") as fetch:
            for name in ("section.tex", "my-private-style-56789.sty", "../outlines.sty",
                         "figure.pdf", "/tmp/course.cls", "python.exe", ""):
                self.assertIsNone(package_for(name))
                self.assertFalse(prepare_missing(name, lambda: None))
            with patch.dict("os.environ", OMNI_TEX_AUTO="0"):
                self.assertFalse(prepare_missing("outlines.sty", lambda: None))
            fetch.assert_not_called()
        self.assertEqual(package_for("tikzfill.image.sty")[0], "tikzfill")
        self.assertEqual(package_for("helvet.sty")[0], "psnfss")

    def test_indirect_packages_and_cache_reuse(self):
        import lzma
        import tarfile
        from omni_paper import paper_native
        from omni_paper.pipeline import _compile_with_packages

        archives = {}
        catalog = {}
        for pkg in ("outer", "inner"):
            source = io.BytesIO()
            with tarfile.open(fileobj=source, mode="w") as tar:
                item = tarfile.TarInfo(f"tex/latex/{pkg}/{pkg}.sty")
                item.size = 3
                tar.addfile(item, io.BytesIO(b"tex"))
            payload = lzma.compress(source.getvalue())
            digest = hashlib.sha512(payload).hexdigest()
            archives[digest] = payload
            catalog[pkg + ".sty"] = (pkg, digest)

        def fetch(folder, urls, digest, **kwargs):
            folder.mkdir(exist_ok=True)
            path = folder / "archive"
            path.write_bytes(archives[digest])
            return path

        def compile_paper(*args, **kwargs):
            for filename in catalog:
                if not list(root.rglob(filename)):
                    exc = RuntimeError("native_compile_failed")
                    exc.detail = "reason=missing " + filename
                    raise exc
            return b"pdf"

        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", OMNI_TEXMF=str(Path(tmp) / "local"), OMNI_TEX_AUTO="1"),
            patch.object(paper_native, "_catalog", return_value=catalog),
            patch.object(tex, "fetch_verified", side_effect=fetch) as download,
            patch("omni_paper.pipeline.compile_project", side_effect=compile_paper),
        ):
            root = Path(tmp) / "local"
            self.assertEqual(_compile_with_packages("p.tex", {}, lambda: None, "test"), b"pdf")
            self.assertTrue(paper_native.prepare_missing("inner.sty", lambda: None))
            self.assertEqual(download.call_count, 2)

    def test_missing_source_has_no_network_request(self):
        from omni_paper.pipeline import _compile_with_packages
        exc = RuntimeError("native_compile_failed")
        exc.detail = "reason=missing privatechapter.tex"
        with (
            patch.dict("os.environ", OMNI_TEX_AUTO="1"),
            patch("omni_paper.pipeline.compile_project", side_effect=exc),
            patch.object(tex, "fetch_verified") as fetch,
            self.assertRaises(RuntimeError) as caught,
        ):
            _compile_with_packages("main.tex", {}, lambda: None, "test")
        self.assertEqual(caught.exception.package_issue, "unknown")
        fetch.assert_not_called()

    def test_project_dependencies_respect_local_files_and_comments(self):
        from omni_paper.paper_native import _declared_packages
        files = {
            "main.tex": br"""\documentclass{custom}
                % \usepackage{outlines}
                \usepackage[sort]{paralist, local, ../../hidden}
                \begin{document}\usepackage{fnpct}""",
            "custom.cls": br"\RequirePackage{mathrsfs,local}",
            "local.sty": br"\RequirePackage{customloop}",
            "customloop.sty": br"\RequirePackage{local}",
            "unused.sty": br"\RequirePackage{outlines}",
        }
        self.assertEqual(set(_declared_packages("main.tex", files)), {"paralist.sty", "mathrsfs.sty"})

    def test_preflight_repairs_metric_even_if_style_already_present(self):
        from omni_paper import paper_native as pn
        files = {"main.tex": br"\usepackage{mathrsfs}"}
        with (
            patch.dict("os.environ", OMNI_TEX_AUTO="1"),
            patch.object(pn, "_tex_probe", return_value=Path(__file__).resolve()),
            patch.object(pn.subprocess, "run") as probe,
            patch.object(pn, "prepare_missing", return_value=True) as install,
        ):
            probe.return_value.stdout = b"article.cls\nmathrsfs.sty\n"
            pn.prepare_declared("main.tex", files, lambda: None)
            self.assertEqual(install.call_count, 1)
            metric = install.call_args.args[0]
            self.assertEqual(pn.package_for(metric)[0], "rsfs")
            self.assertIn(metric, probe.call_args.args[0])
            install.reset_mock()
            probe.return_value.stdout += metric.encode() + b"\n"
            pn.prepare_declared("main.tex", files, lambda: None)
            probe.side_effect = OSError
            pn.prepare_declared("main.tex", files, lambda: None)
            install.assert_not_called()
            probe.reset_mock()
            with patch.dict("os.environ", OMNI_TEX_AUTO="0"):
                pn.prepare_declared("main.tex", files, lambda: None)
            probe.assert_not_called()

    def test_probe_does_not_expand_optional_dependencies_recursively(self):
        from omni_paper import paper_native as pn
        with (
            patch.dict("os.environ", OMNI_TEX_AUTO="1"),
            patch.object(pn, "_tex_probe", return_value=Path(__file__).resolve()),
            patch.object(pn.subprocess, "run") as probe,
            patch.object(pn, "prepare_missing", return_value=True) as install,
        ):
            probe.return_value.stdout = b"article.cls\n"
            pn.prepare_declared("main.tex", {"main.tex": br"\usepackage{xeCJK}"}, lambda: None)
            names = [c.args[0] for c in install.call_args_list]
            self.assertIn("xeCJK.sty", names)
            self.assertNotIn("luatexja.sty", names)
            self.assertLessEqual(len(names), 12)

    def test_tex_metric_recovery_only_for_pinned_fonts(self):
        from omni_paper.pipeline import missing_file
        from omni_paper.paper_native import package_for
        from omni_paper.runtime import parse_compile_failure

        line = b"! Font U/rsfs/m/n/12=%s at 12.0pt not loadable: Metric (TFM) file or instal\nled font not found."
        for name in ("rsfs5", "rsfs7", "rsfs10"):
            error = parse_compile_failure(line % name.encode(), "xelatex", 1)
            self.assertEqual(missing_file(error), name + ".tfm")
            self.assertEqual(package_for(missing_file(error))[0], "rsfs")
        for name in (b"unknown", b"../rsfs10"):
            self.assertEqual(str(parse_compile_failure(line % name, "xelatex", 1)), "native_font_missing")
        self.assertIsNone(missing_file(parse_compile_failure(line % b"rsfs10", "bibtex", 1, bibliography=True)))

    def test_natbib_retries_only_explicit_incompatibility_once(self):
        from omni_paper.pipeline import _compile_with_packages
        from omni_paper.runtime import parse_compile_failure
        failure = parse_compile_failure(
            b"! Package natbib Error: Bibliography not compatible with author-year citations.",
            "xelatex", 1,
        )
        files = {"main.tex": b"original"}
        with patch("omni_paper.pipeline.compile_project", side_effect=failure) as build:
            with self.assertRaises(RuntimeError):
                _compile_with_packages("main.tex", files, lambda: None, "test")
            self.assertEqual(build.call_count, 2)
            self.assertEqual(files["main.tex"], b"\\PassOptionsToPackage{numbers}{natbib}\noriginal")
        files = {"main.tex": b"original"}
        with patch("omni_paper.pipeline.compile_project", return_value=b"pdf"):
            _compile_with_packages("main.tex", files, lambda: None, "test")
        self.assertEqual(files["main.tex"], b"original")

    def test_local_package_repair_precedes_docker(self):
        from omni_paper.pipeline import _compile_with_packages

        failure = RuntimeError("native_compile_failed")
        failure.detail = "reason=missing hypcap.sty"
        with (
            patch("sys.platform", "darwin"),
            patch(
                "omni_paper.paper_native._compile_macos", side_effect=[failure, b"pdf"]
            ),
            patch("omni_paper.pipeline.prepare_missing", return_value=True) as prepare,
            patch("omni_paper.runtime.compile_container") as container,
        ):
            check = lambda: None
            self.assertEqual(
                _compile_with_packages("main.tex", {}, check, "test"), b"pdf"
            )
            prepare.assert_called_once_with("hypcap.sty", check)
            container.assert_not_called()

    def test_resume_after_restart_and_switch_mirror(self):
        data = b"abcdef"
        digest = hashlib.sha256(data).hexdigest()
        urls = ["https://first.test/archive", "https://second.test/archive"]
        with TemporaryDirectory() as tmp:
            cache = Path(tmp)
            partial = cache / (digest + ".part")
            first = Download(data[:3])
            first.headers = {"Content-Length": "6"}
            with patch.object(
                tex.urllib.request,
                "urlopen",
                side_effect=[first, TimeoutError(), TimeoutError()],
            ):
                with self.assertRaises(TimeoutError):
                    tex.fetch_verified(cache, urls, digest, limit=6, expected=6)
            self.assertEqual(partial.read_bytes(), b"abc")
            wrong = Download(b"cdef")
            wrong.status = 206
            wrong.headers = {"Content-Range": "bytes 2-5/6"}
            final = Download(b"def")
            final.status = 206
            final.headers = {"Content-Range": "bytes 3-5/6"}
            with patch.object(
                tex.urllib.request, "urlopen", side_effect=[wrong, final]
            ) as get:
                path = tex.fetch_verified(cache, urls, digest, limit=6, expected=6)
                self.assertEqual(path.read_bytes(), data)
                self.assertEqual(
                    [c.args[0].get_header("Range") for c in get.call_args_list],
                    ["bytes=3-"] * 2,
                )
                self.assertEqual(get.call_args.args[0].full_url, urls[1])
                self.assertEqual(tex.fetch_verified(cache, urls, digest, limit=6), path)
                self.assertEqual(get.call_count, 2)

    def test_range_ignored_and_prefix_preserved(self):
        data = b"abcdefgh"
        digest = hashlib.sha512(data).hexdigest()
        with TemporaryDirectory() as tmp:
            part = Path(tmp) / (digest + ".part")
            part.write_bytes(data[:6])
            with patch.object(
                tex.urllib.request,
                "urlopen",
                side_effect=[Download(b"ab"), Download(data)],
            ) as get:
                self.assertEqual(
                    tex.fetch_verified(
                        Path(tmp), ["https://mirror.test/a"], digest, limit=8
                    ).read_bytes(),
                    data,
                )
                self.assertEqual(get.call_args.args[0].get_header("Range"), "bytes=6-")

    def test_mirror_policy_and_cancellation(self):
        name = tex.ASSETS["darwin"][0]
        with patch.dict(tex.os.environ, {"OMNI_TEX_OFFICIAL_ONLY": "1"}):
            self.assertTrue(
                all(
                    u.startswith(("https://github.com/", "https://api.github.com/"))
                    for u in tex._sources(name)
                )
            )
        with (
            TemporaryDirectory() as tmp,
            patch.object(tex.urllib.request, "urlopen") as get,
        ):

            def cancel():
                raise RuntimeError("cancel")

            with self.assertRaisesRegex(RuntimeError, "cancel"):
                tex.fetch_verified(
                    Path(tmp),
                    ["https://example.invalid/"],
                    "0" * 64,
                    limit=42,
                    check=cancel,
                )
            get.assert_not_called()


class BaselineTests(unittest.TestCase):
    def test_optional_packages_cannot_break_a_working_install(self):
        with (
            patch.object(tex, "_status", {"stage": "extract"}),
            patch.object(tex, "_install", return_value="ready"),
            patch.object(tex, "managed_bin", return_value=Path("fake")),
            patch("omni_paper.paper_native.prepare_declared", side_effect=OSError) as prepare,
        ):
            tex._worker(None)
            self.assertEqual(tex._status, {"stage": "ready"})
            self.assertIn(b"mathrsfs", prepare.call_args.args[1]["base.tex"])
            self.assertEqual(prepare.call_args.kwargs["texbin"], Path("fake"))

    def test_legacy_archive_fallback_still_checks_pinned_digest(self):
        from omni_paper import paper_native as pn
        with (
            TemporaryDirectory() as folder,
            patch.dict("os.environ", OMNI_TEXMF=folder, OMNI_TEX_AUTO="1"),
            patch.object(pn, "_catalog", return_value={}),
            patch.object(tex, "fetch_verified", side_effect=ValueError("checksum")) as fetch,
        ):
            self.assertFalse(pn.prepare_missing("hypernat.sty", lambda: None))
            _, urls, digest = fetch.call_args.args
            self.assertIn("/historic/", urls[0])
            self.assertEqual(digest, pn._CTAN_ARCHIVES["hypernat"])
            self.assertFalse(list(Path(folder).rglob("*.sty")))

    def test_windows_arm64_asset_and_stale_root_directory_replacement(self):
        with (
            patch.object(tex.sys, "platform", "win32"),
            patch.object(tex.platform, "machine", return_value="ARM64"),
        ):
            self.assertEqual(tex._asset(), tex.ASSETS["win32"])

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name in ("xelatex", "xdvipdfmx"):
                z.writestr("TinyTeX/bin/windows/" + name + ".exe", b"test")
        data = buf.getvalue()
        asset = ("tiny.zip", len(data), hashlib.sha256(data).hexdigest())
        with (
            TemporaryDirectory() as tmp,
            patch.object(tex, "_root", return_value=Path(tmp) / "tex"),
            patch.object(tex, "_status", dict(stage="idle")),
            patch.object(tex.sys, "platform", "win32"),
            patch.object(tex.platform, "machine", return_value="ARM64"),
            patch.dict(tex.os.environ, {"OMNI_TEX_AUTO": "1"}),
            patch.object(
                tex.urllib.request, "urlopen", return_value=Download(data)
            ),
        ):
            stale_root = tex._root()
            stale_root.mkdir(parents=True, exist_ok=True)
            (stale_root / "stale.tmp").write_bytes(b"leftover")
            tex._worker(asset)
            self.assertEqual(tex.setup()["stage"], "ready")
            self.assertFalse((stale_root / "stale.tmp").exists())
            self.assertEqual(tex.managed_bin().name, "windows")

    def test_macos_prepare_script_hashes_match_ctan_archives(self):
        import re
        from omni_paper.paper_native import _CTAN_ARCHIVES, package_for

        script = (
            Path(__file__).resolve().parents[1] / "Prepare-Omni-Paper-macOS.command"
        ).read_text(encoding="utf-8")
        entries = re.findall(
            r"^prepare_package\s+([A-Za-z0-9_-]+)\s+([A-Za-z0-9_.-]+)\s+([0-9a-f]{64,128})$",
            script,
            flags=re.M,
        )
        self.assertGreater(len(entries), 30)
        for pkg, target_file, digest in entries:
            catalog_entry = package_for(target_file)
            valid = {
                d
                for d in (
                    _CTAN_ARCHIVES.get(pkg),
                    catalog_entry[1] if catalog_entry else None,
                )
                if d
            }
            self.assertIn(
                digest,
                valid,
                f"Stale CTAN checksum in Prepare-Omni-Paper-macOS.command for {pkg} ({target_file})",
            )
