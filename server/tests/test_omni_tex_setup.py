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
