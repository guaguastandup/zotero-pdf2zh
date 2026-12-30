import io
import os
import subprocess
import tarfile
import unittest
from unittest.mock import patch, Mock

from omni_paper import runtime
from omni_paper.paper_native import compile_project


class RuntimeTests(unittest.TestCase):
    @patch("sys.platform", "darwin")
    @patch("omni_paper.paper_native._compile_macos")
    @patch("omni_paper.runtime.compile_container")
    def test_missing_cjk_fallback(self, docker, native):
        error = RuntimeError("native_compile_failed")
        error.detail = "reason=missing xeCJK.sty"
        native.side_effect = error
        docker.side_effect = RuntimeError("native_runtime_unavailable")
        with self.assertRaisesRegex(RuntimeError, "native_cjk_missing"):
            compile_project("main.tex", {}, lambda:None)
        docker.side_effect = None
        docker.return_value = b"%PDF"
        self.assertEqual(compile_project("main.tex", {}, lambda:None), b"%PDF")
        native.side_effect = RuntimeError("native_timeout")
        with self.assertRaisesRegex(RuntimeError, "native_timeout"):
            compile_project("main.tex", {}, lambda:None)
        self.assertEqual(docker.call_count, 2)

    def test_unsafe_paths(self):
        for name in ["../x.tex", "/x.tex", "C:/x.tex", "z\\file.tex", "a/../x.tex"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                runtime.archive(io.BytesIO(), name, {name: b""})

    @patch("shutil.which", return_value="docker")
    @patch("subprocess.run")
    def test_local_only(self, run, which):
        with patch.dict(os.environ, {"DOCKER_HOST": "ssh://remote", "DOCKER_CONTEXT": ""}):
            with self.assertRaisesRegex(RuntimeError, "runtime_remote"):
                runtime.local_docker()
            run.assert_not_called()
        for host in ("unix:///run/docker.sock", "npipe:////./pipe/docker_engine"):
            with patch.dict(os.environ, {"DOCKER_HOST": host, "DOCKER_CONTEXT": ""}):
                run.side_effect = [Mock(stdout=b"linux\r\n"), Mock(returncode=1)]
                with self.assertRaisesRegex(RuntimeError, "runtime_missing"):
                    runtime.local_docker()

    @patch("omni_paper.runtime.local_docker", return_value=["docker"])
    def test_isolation(self, _):
        main = "子 目录/sub file.tex"
        files = {main: b"tex", "sub.bib": b"refs"}

        def spawn(args, stdin, stdout, **kw):
            self.assertEqual(args[-2:], [main, "yes"])
            for flag in ("--network=none", "--pull=never", "--read-only", "--cap-drop=ALL"):
                self.assertIn(flag, args)
            with tarfile.open(fileobj=stdin) as source:
                self.assertEqual(source.extractfile(main).read(), b"tex")
                self.assertTrue(all(item.isfile() for item in source))
            stdout.write(b"%PDF-1.5\n%%EOF\n")
            return subprocess_mock

        with patch("subprocess.Popen") as subprocess_mock:
            child = subprocess_mock.__enter__.return_value
            child.poll.return_value = child.returncode = 0
            subprocess_mock.side_effect = spawn
            for system in ("win32", "linux"):
                with patch("sys.platform", system), patch("shutil.which", return_value=None):
                    self.assertTrue(compile_project(main, files, lambda:None).startswith(b"%PDF"))
            child.returncode = 22
            with self.assertRaisesRegex(RuntimeError, "bibliography"):
                runtime.compile_container(main, files, lambda:None)

    @patch("omni_paper.runtime.local_docker", return_value=["docker"])
    @patch("subprocess.run")
    @patch("subprocess.Popen")
    def test_cancel(self, popen, run, _):
        child = popen.return_value.__enter__.return_value
        child.poll.return_value = None
        with self.assertRaises(InterruptedError):
            runtime.compile_container("x.tex", {"x.tex": b""},
                                      Mock(side_effect=[None, None, InterruptedError()]))
        child.kill.assert_called_once()
        self.assertEqual(run.call_args.args[0][1:3], ["rm", "-f"])

    @unittest.skipIf(os.name == "nt", "POSIX worker shell")
    def test_shell(self):
        subprocess.run(["sh", "-n"], input=runtime.SCRIPT.encode(), check=True)
        subprocess.run(["sh", "-n"], input=runtime.LOCAL.encode(), check=True)

    def test_cross_platform_prepare_missing_verifies_checksum_and_filters_files(self):
        import hashlib
        import lzma
        import tempfile
        from omni_paper import paper_native

        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            for name, body in [
                ("texmf-dist/tex/latex/truncate/truncate.sty", b"\\ProvidesPackage{truncate}\n"),
                ("texmf-dist/tlpkg/evil.sh", b"#!/bin/sh\n"),
                ("texmf-dist/tex/latex/truncate/run.exe", b"MZ"),
            ]:
                info = tarfile.TarInfo(name)
                info.size = len(body)
                tf.addfile(info, io.BytesIO(body))
        xz_payload = lzma.compress(buf.getvalue())
        valid_hash = hashlib.sha256(xz_payload).hexdigest()

        class FakeResp:
            status = 200
            def __init__(self, payload):
                self._payload = io.BytesIO(payload)
                self.headers = {"Content-Length":str(len(payload))}
            def geturl(self):
                return "https://example.invalid"
            def read(self, n=-1):
                return self._payload.read(n)
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        for plat in ("win32", "linux", "darwin"):
            with tempfile.TemporaryDirectory() as tmp, \
                    patch("sys.platform", plat), \
                    patch.dict(os.environ, {"OMNI_TEXMF": tmp}, clear=False), \
                    patch.dict(paper_native._catalog(), {"truncate.sty": ("truncate", valid_hash)}), \
                    patch("urllib.request.urlopen", return_value=FakeResp(b"tampered")):
                self.assertFalse(paper_native.prepare_missing("truncate.sty", lambda: None))
                self.assertFalse(list(runtime.Path(tmp).rglob("*")))

            with tempfile.TemporaryDirectory() as tmp, \
                    patch("sys.platform", plat), \
                    patch.dict(os.environ, {"OMNI_TEXMF": tmp}, clear=False), \
                    patch.dict(paper_native._catalog(), {"truncate.sty": ("truncate", valid_hash)}), \
                    patch("urllib.request.urlopen", return_value=FakeResp(xz_payload)):
                self.assertTrue(paper_native.prepare_missing("truncate.sty", lambda: None))
                self.assertTrue((runtime.Path(tmp) / "tex/latex/truncate/truncate.sty").is_file())
                self.assertFalse(list(runtime.Path(tmp).rglob("*.sh")))
                self.assertFalse(list(runtime.Path(tmp).rglob("*.exe")))

    def test_windows_native_tex_discovery_and_isolated_execution(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            miktex_bin = runtime.Path(tmp) / "MiKTeX" / "miktex" / "bin" / "x64"
            miktex_bin.mkdir(parents=True)
            for exe in ("xelatex.exe", "xdvipdfmx.exe", "bibtex.exe", "mgs.exe"):
                (miktex_bin / exe).write_bytes(b"stub")
            texmf = runtime.Path(tmp) / "omni-texmf"
            (texmf / "tex" / "xelatex").mkdir(parents=True)

            recorded = []

            def fake_run(cmd, *, cwd, env, deadline, check_cancel):
                recorded.append((cmd, dict(env), cwd))
                exe_name = runtime.Path(cmd[0]).name.lower()
                if exe_name == "xelatex.exe":
                    (cwd / "omni-result.log").write_bytes(b"This is XeTeX\n")
                    (cwd / "omni-result.aux").write_bytes(b"\\relax\n")
                    (cwd / "omni-result.xdv").write_bytes(b"xdv")
                elif exe_name == "xdvipdfmx.exe":
                    (cwd / "omni-result.pdf").write_bytes(b"%PDF-1.5\nbody\n%%EOF\n")
                return 0

            with patch("sys.platform", "win32"), \
                    patch.dict(os.environ, {"OMNI_TEXBIN": str(miktex_bin), "OMNI_TEXMF": str(texmf), "OPENAI_API_KEY": "secret-key"}), \
                    patch("omni_paper.runtime._run_windows_sandboxed", side_effect=fake_run):
                toolchain = runtime.discover_windows_tex()
                self.assertIsNotNone(toolchain)
                self.assertEqual(toolchain["flavor"], "miktex")
                pdf = runtime.compile_local("中文 目录/main.tex", {"中文 目录/main.tex": b"\\documentclass{article}\\begin{document}Hi\\end{document}"}, lambda: None)
                self.assertTrue(pdf.startswith(b"%PDF-1.5"))
                self.assertEqual(len(recorded), 2)
                xe_cmd, xe_env, _ = recorded[0]
                self.assertIn("-no-shell-escape", xe_cmd)
                self.assertIn("--disable-installer", xe_cmd)
                self.assertTrue(any(arg.startswith("--include-directory=") for arg in xe_cmd))
                self.assertEqual(xe_env["openin_any"], "p")
                self.assertEqual(xe_env["openout_any"], "p")
                self.assertEqual(xe_env["shell_escape"], "f")
                self.assertEqual(xe_env["MIKTEX_ENABLEWRITE18"], "n")
                self.assertNotIn("OPENAI_API_KEY", xe_env)
                drv_cmd, drv_env, _ = recorded[1]
                self.assertNotIn("--disable-installer", drv_cmd)
                # Persistent isolated Windows profile cache is reused across compiles while TEMP is ephemeral
                self.assertTrue(xe_env["LOCALAPPDATA"].startswith(str(runtime.Path(tmp).resolve())))
                self.assertNotEqual(xe_env["TEMP"], xe_env["USERPROFILE"])

            # Verify per-user MiKTeX package root discovery and Windows Microsoft YaHei font cascade safety
            user_miktex = runtime.Path(tmp) / "RealAppData" / "MiKTeX"
            (user_miktex / "tex" / "latex").mkdir(parents=True)
            recorded.clear()
            with patch("sys.platform", "win32"), \
                    patch.dict(os.environ, {
                        "OMNI_TEXBIN": str(miktex_bin),
                        "OMNI_TEXMF": str(texmf),
                        "APPDATA": str(runtime.Path(tmp) / "RealAppData"),
                    }), \
                    patch("omni_paper.runtime._run_windows_sandboxed", side_effect=fake_run):
                runtime.compile_local("main.tex", {"main.tex": b"\\documentclass{article}\\begin{document}Hi\\end{document}"}, lambda: None)
                xe_cmd2, xe_env2, _ = recorded[0]
                self.assertIn(user_miktex.resolve().as_posix(), xe_env2["TEXINPUTS"])
                # Real APPDATA itself is NOT exposed as APPDATA inside the sandbox
                self.assertNotEqual(xe_env2["APPDATA"], str(runtime.Path(tmp) / "RealAppData"))

        from omni_paper import paper_native
        self.assertNotIn("Microsoft YaHei Bold", paper_native._CJK_FONT_CASCADE)
        self.assertNotIn("Microsoft YaHei Bold", paper_native._LUA_CJK_FONT_CASCADE)

    def test_cjk_glyph_check_ignores_non_cjk_and_catches_missing_cjk(self):
        self.assertFalse(runtime.has_missing_cjk_glyph(
            b"Missing character: There is no \xd0\x9f (U+041F) in font [lmroman10-regular]!"
        ))
        self.assertTrue(runtime.has_missing_cjk_glyph(
            b"Missing character: There is no \xe4\xb8\xad (U+4E2D) in font [lmroman10-regular]!"
        ))

    def test_modern_fontspec_wrapped_missing_font_log_maps_to_native_font_missing(self):
        wrapped_log = (
            b"! Package fontspec Error: \n"
            b"(fontspec)                The font \"NonExistentOmniFontXYZ999\" cannot be\n"
            b"(fontspec)                found.\n"
            b"l.2 \\begin{document}\n"
        )
        err = runtime.parse_compile_failure(wrapped_log, "xelatex", 1)
        self.assertEqual(str(err), "native_font_missing")

    def test_win32_job_struct_alignment_and_64bit_ctypes_abi(self):
        import ctypes
        from types import SimpleNamespace

        self.assertEqual(ctypes.sizeof(runtime._WIN32_IO_COUNTERS), 48)
        self.assertEqual(ctypes.sizeof(runtime._WIN32_JOBOBJECT_BASIC_UI_RESTRICTIONS), 4)
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            # Verify exact Win64 MSVC winnt.h struct sizes and field offsets
            self.assertEqual(ctypes.sizeof(runtime._WIN32_JOBOBJECT_BASIC_LIMIT_INFORMATION), 64)
            self.assertEqual(runtime._WIN32_JOBOBJECT_BASIC_LIMIT_INFORMATION.LimitFlags.offset, 16)
            self.assertEqual(runtime._WIN32_JOBOBJECT_BASIC_LIMIT_INFORMATION.MinimumWorkingSetSize.offset, 24)
            self.assertEqual(runtime._WIN32_JOBOBJECT_BASIC_LIMIT_INFORMATION.ActiveProcessLimit.offset, 40)
            self.assertEqual(runtime._WIN32_JOBOBJECT_BASIC_LIMIT_INFORMATION.Affinity.offset, 48)
            self.assertEqual(runtime._WIN32_JOBOBJECT_BASIC_LIMIT_INFORMATION.PriorityClass.offset, 56)
            self.assertEqual(runtime._WIN32_JOBOBJECT_BASIC_LIMIT_INFORMATION.SchedulingClass.offset, 60)
            self.assertEqual(ctypes.sizeof(runtime._WIN32_JOBOBJECT_EXTENDED_LIMIT_INFORMATION), 144)
            self.assertEqual(runtime._WIN32_JOBOBJECT_EXTENDED_LIMIT_INFORMATION.IoInfo.offset, 64)
            self.assertEqual(runtime._WIN32_JOBOBJECT_EXTENDED_LIMIT_INFORMATION.ProcessMemoryLimit.offset, 112)
            self.assertEqual(runtime._WIN32_JOBOBJECT_EXTENDED_LIMIT_INFORMATION.JobMemoryLimit.offset, 120)
            self.assertEqual(runtime._WIN32_JOBOBJECT_EXTENDED_LIMIT_INFORMATION.PeakProcessMemoryUsed.offset, 128)
            self.assertEqual(runtime._WIN32_JOBOBJECT_EXTENDED_LIMIT_INFORMATION.PeakJobMemoryUsed.offset, 136)

        # Build real libffi CFuncPtr callbacks so 64-bit HANDLE (> 0x7FFFFFFF) truncation/overflow is caught at C ABI boundary
        high_job_handle = 0x0000000180001234 if ctypes.sizeof(ctypes.c_void_p) == 8 else 0x80001234
        high_proc_handle = 0x0000000290005678 if ctypes.sizeof(ctypes.c_void_p) == 8 else 0x90005678
        calls = []

        @ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p)
        def c_create_job(attrs, name):
            calls.append(("CreateJobObjectW", attrs, name))
            return high_job_handle

        @ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32)
        def c_set_info(job, info_class, info_ptr, info_len):
            if info_class == 9:
                self.assertEqual(info_len, ctypes.sizeof(runtime._WIN32_JOBOBJECT_EXTENDED_LIMIT_INFORMATION))
                ext = runtime._WIN32_JOBOBJECT_EXTENDED_LIMIT_INFORMATION.from_address(info_ptr)
                calls.append(("SetInformationJobObject:9", job, ext.BasicLimitInformation.LimitFlags,
                              ext.BasicLimitInformation.ActiveProcessLimit, ext.ProcessMemoryLimit, ext.JobMemoryLimit))
            elif info_class == 4:
                self.assertEqual(info_len, ctypes.sizeof(runtime._WIN32_JOBOBJECT_BASIC_UI_RESTRICTIONS))
                ui = runtime._WIN32_JOBOBJECT_BASIC_UI_RESTRICTIONS.from_address(info_ptr)
                calls.append(("SetInformationJobObject:4", job, ui.UIRestrictionsClass))
            return 1

        assign_ok = True

        @ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
        def c_assign(job, proc):
            calls.append(("AssignProcessToJobObject", job, proc))
            return 1 if assign_ok else 0

        @ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32)
        def c_terminate(job, code):
            calls.append(("TerminateJobObject", job, code))
            return 1

        @ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p)
        def c_close(handle):
            calls.append(("CloseHandle", handle))
            return 1

        @ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
        def c_short_path(long_path, short_buf, buf_len):
            calls.append(("GetShortPathNameW", long_path, buf_len))
            short_val = "C:\\PROGRA~1\\OMNI~1"
            ctypes.memmove(short_buf, ctypes.create_unicode_buffer(short_val), (len(short_val) + 1) * ctypes.sizeof(ctypes.c_wchar))
            return len(short_val)

        fake_k32 = runtime._configure_win32_kernel32(
            SimpleNamespace(
                CreateJobObjectW=c_create_job,
                SetInformationJobObject=c_set_info,
                AssignProcessToJobObject=c_assign,
                TerminateJobObject=c_terminate,
                CloseHandle=c_close,
                GetShortPathNameW=c_short_path,
            )
        )
        for fn_name in (
            "CreateJobObjectW",
            "SetInformationJobObject",
            "AssignProcessToJobObject",
            "TerminateJobObject",
            "CloseHandle",
            "GetShortPathNameW",
        ):
            fn = getattr(fake_k32, fn_name)
            self.assertIsNotNone(fn.argtypes, f"{fn_name} missing argtypes")
            self.assertIsNotNone(fn.restype, f"{fn_name} missing restype")

        fake_os = SimpleNamespace(name="nt", environ=os.environ)
        with patch.object(runtime, "os", fake_os), \
                patch("omni_paper.runtime._get_win32_kernel32", return_value=fake_k32):
            with runtime._WindowsJobSandbox(memory_mb=1536, max_processes=8) as sb:
                self.assertEqual(sb.handle, high_job_handle)
                fake_proc = Mock(_handle=high_proc_handle)
                fake_proc.poll.return_value = None
                sb.assign_and_resume(fake_proc)
                sb.terminate(1)

                # Fast-exiting child process (poll() is not None) must NOT misreport native_compiler_unavailable
                assign_ok = False
                exited_proc = Mock(_handle=high_proc_handle)
                exited_proc.poll.return_value = 1
                sb.assign_and_resume(exited_proc)
                exited_proc.kill.assert_not_called()

                # Live child process failing assignment must be killed and fail closed
                live_proc = Mock(_handle=high_proc_handle)
                live_proc.poll.return_value = None
                with self.assertRaisesRegex(RuntimeError, "native_compiler_unavailable"):
                    sb.assign_and_resume(live_proc)
                live_proc.kill.assert_called_once()

        self.assertIn(("CreateJobObjectW", None, None), calls)
        self.assertIn(
            ("SetInformationJobObject:9", high_job_handle, 0x2708, 8, 1024 * 1024**2, 1536 * 1024**2),
            calls,
        )
        self.assertIn(("SetInformationJobObject:4", high_job_handle, 0xFF), calls)
        self.assertIn(("AssignProcessToJobObject", high_job_handle, high_proc_handle), calls)
        self.assertIn(("TerminateJobObject", high_job_handle, 1), calls)
        self.assertIn(("CloseHandle", high_job_handle), calls)

    def test_windows_path_hardening_reserved_names_eps_and_miktex_profile(self):
        import tempfile
        from types import SimpleNamespace
        from omni_paper.paper_source import SourceError

        # 1. Extended prefix stripping and non-existent leaf 8.3 conversion
        self.assertEqual(runtime._strip_win_extended_prefix(r"\\?\C:\Users\demo\work"), r"C:\Users\demo\work")
        self.assertEqual(runtime._strip_win_extended_prefix(r"\\?\UNC\srv\share\dir"), r"\\srv\share\dir")

        with tempfile.TemporaryDirectory() as tmp:
            non_ascii_base = runtime.Path(tmp) / "中文用户"
            non_ascii_base.mkdir()
            uncreated_leaf = non_ascii_base / "omni-win-profile"
            short_base = str(runtime.Path(tmp) / "ZHUSER~1")

            def fake_short(src, buf, n):
                self.assertEqual(src, str(non_ascii_base))
                buf.value = short_base
                return len(short_base)

            fake_k32 = SimpleNamespace(GetShortPathNameW=fake_short)
            fake_os = SimpleNamespace(name="nt", environ=os.environ)
            with patch.object(runtime, "os", fake_os), \
                    patch("omni_paper.runtime._get_win32_kernel32", return_value=fake_k32):
                shortened = runtime._win_safe_path(uncreated_leaf)
            self.assertEqual(shortened, runtime.Path(short_base) / "omni-win-profile")

        # 2. Windows DOS device filenames are rejected before touching NTFS
        for bad in ("CON.tex", "aux.sty", "sub/nul.pdf", "lpt1/main.tex", "PRN"):
            self.assertTrue(runtime._is_windows_reserved_relpath(bad), bad)
        for good in ("context.tex", "auxiliary.sty", "sub/nullify.pdf", "main.tex"):
            self.assertFalse(runtime._is_windows_reserved_relpath(good), good)

        with tempfile.TemporaryDirectory() as tmp:
            miktex_bin = runtime.Path(tmp) / "MiKTeX" / "miktex" / "bin" / "x64"
            miktex_bin.mkdir(parents=True)
            for exe in ("xelatex.exe", "xdvipdfmx.exe"):
                (miktex_bin / exe).write_bytes(b"stub")
            texmf = runtime.Path(tmp) / "omni-texmf"
            (texmf / "fonts" / "map" / "dvips" / "newtx").mkdir(parents=True)
            (texmf / "fonts" / "map" / "dvips" / "newtx" / "newtx.map").write_bytes(b"map")
            profile = runtime.Path(tmp) / "win-prof"

            # Quoted OMNI_TEXBIN pointing directly to xelatex.exe still discovers toolchain cleanly
            with patch.dict(os.environ, {"OMNI_TEXBIN": f'"{miktex_bin / "xelatex.exe"}"'}):
                tc = runtime.discover_windows_tex()
                self.assertIsNotNone(tc)
                self.assertEqual(tc["bin"], miktex_bin)

            # Reserved filename rejected in _compile_windows_native
            with patch.dict(os.environ, {"OMNI_TEXMF": str(texmf), "OMNI_WIN_PROFILE": str(profile)}):
                with self.assertRaisesRegex(SourceError, "paper_invalid"):
                    runtime._compile_windows_native("CON.tex", {"CON.tex": b"x"}, lambda: None, tc)

            # Case-insensitive EPS+PDF pair does not duplicate/collide, and MiKTeX AutoInstall=0 + TEXFONTMAPS are set
            seen_envs = []

            def fake_run(cmd, *, cwd, env, deadline, check_cancel):
                seen_envs.append((cmd, dict(env)))
                exe_name = runtime.Path(cmd[0]).name.lower()
                if exe_name == "xelatex.exe":
                    (cwd / "omni-result.log").write_bytes(b"This is XeTeX\n")
                    (cwd / "omni-result.aux").write_bytes(b"\\relax\n")
                    (cwd / "omni-result.xdv").write_bytes(b"xdv")
                elif exe_name == "xdvipdfmx.exe":
                    (cwd / "omni-result.pdf").write_bytes(b"%PDF-1.5\nbody\n%%EOF\n")
                return 0

            files = {
                "main.tex": b"\\documentclass{article}\\begin{document}\\includegraphics{Fig1.eps}\\end{document}",
                "Fig1.EPS": b"%!PS-Adobe-3.0 EPSF-3.0\n",
                "Fig1.PDF": b"%PDF-1.5\nfig\n%%EOF\n",
            }
            with patch.dict(os.environ, {"OMNI_TEXMF": str(texmf), "OMNI_WIN_PROFILE": str(profile)}), \
                    patch("omni_paper.runtime._run_windows_sandboxed", side_effect=fake_run):
                out_pdf = runtime._compile_windows_native("main.tex", files, lambda: None, tc)
            self.assertTrue(out_pdf.startswith(b"%PDF-1.5"))
            self.assertNotIn("Fig1.EPS", files)
            self.assertIn("Fig1.PDF", files)
            self.assertIn(b"\\includegraphics{Fig1.pdf}", files["main.tex"])
            miktex_ini = profile / "AppData" / "Roaming" / "MiKTeX" / "miktex" / "config" / "miktex.ini"
            self.assertTrue(miktex_ini.is_file())
            self.assertIn("AutoInstall=0", miktex_ini.read_text(encoding="utf-8"))
            drv_cmd, drv_env = seen_envs[-1]
            self.assertIn("-f", drv_cmd)
            self.assertIn("TEXFONTMAPS", drv_env)
            self.assertIn("VFFONTS", drv_env)
            self.assertIn("TEXMFVAR", drv_env)

    def test_prepare_windows_cli_and_cmd_batch_safety(self):
        with patch("omni_paper.runtime.discover_windows_tex", return_value=None):
            self.assertEqual(runtime._prepare_windows_cli(), 2)

        fake_tc = {"flavor": "texlive", "engine": runtime.Path("C:/texlive/bin/windows/xelatex.exe")}
        missing_err = RuntimeError("native_compile_failed")
        missing_err.detail = "tool=xelatex exit=1 line=1 reason=missing xstring.sty"
        with patch("omni_paper.runtime.discover_windows_tex", return_value=fake_tc), \
                patch("omni_paper.paper_native.prepare_missing", return_value=True) as prep, \
                patch("omni_paper.runtime.compile_local", side_effect=[missing_err, b"%PDF-1.5\n%%EOF\n"]):
            self.assertEqual(runtime._prepare_windows_cli(), 0)
            self.assertTrue(any(c.args[0] == "xstring.sty" for c in prep.call_args_list))

        with patch("omni_paper.runtime.discover_windows_tex", return_value=fake_tc), \
                patch("omni_paper.paper_native.prepare_missing", return_value=False), \
                patch("omni_paper.runtime.compile_local", side_effect=RuntimeError("native_font_missing")):
            self.assertEqual(runtime._prepare_windows_cli(), 1)

        cmd_path = runtime.Path(__file__).resolve().parents[2] / "server" / "Prepare-Omni-Paper-Windows.cmd"
        raw_cmd = cmd_path.read_bytes()
        # Windows cmd.exe requires CRLF line endings and no raw LaTeX/caret quoting hazards in -c strings
        self.assertIn(b"\r\n", raw_cmd)
        self.assertNotIn(b"\n", raw_cmd.replace(b"\r\n", b""))
        cmd_text = raw_cmd.decode("utf-8")
        self.assertNotIn("$E=mc^2$", cmd_text)
        self.assertIn("_prepare_windows_cli", cmd_text)
        self.assertIn("OMNI_NONINTERACTIVE", cmd_text)

    def test_omni_local_win32_console_ctrl_handler_signature_and_cleanup(self):
        import ctypes
        from types import SimpleNamespace
        import omni_local

        registered = []

        def make_fake_dll():
            class FakeK32:
                pass

            k32 = FakeK32()

            @ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_int)
            def set_ctrl(routine, add):
                registered.append((routine, add))
                return 1

            k32.SetConsoleCtrlHandler = set_ctrl
            return k32

        fake_k32 = make_fake_dll()
        triggered = []
        with patch("ctypes.WinDLL", create=True, return_value=fake_k32):
            unreg = omni_local._register_win_console_handler(lambda: triggered.append(True))
            self.assertIsNotNone(fake_k32.SetConsoleCtrlHandler.argtypes)
            self.assertEqual(fake_k32.SetConsoleCtrlHandler.restype, ctypes.c_int)
            self.assertEqual(len(omni_local._WIN_CTRL_HANDLERS), 1)
            cb = omni_local._WIN_CTRL_HANDLERS[-1]
            self.assertEqual(cb(0), 0)
            self.assertEqual(triggered, [])
            self.assertEqual(cb(2), 0)
            self.assertEqual(triggered, [True])
            unreg()
            self.assertEqual(len(omni_local._WIN_CTRL_HANDLERS), 0)
            self.assertEqual(registered[-1][1], 0)
