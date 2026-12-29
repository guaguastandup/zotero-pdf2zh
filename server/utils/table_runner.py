"""Run the installed pdf2zh_next engine with optional runtime policies."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class _ConsoleMirror:
    """Let Rich write directly to the console and send a copy to Server."""

    def __init__(self, console, diagnostics):
        self.console = console
        self.diagnostics = diagnostics
        self.rich_console = None
        self.viewport = None
        self.frames = None

    def follow_window(self, rich_console):
        # Adapt the renderer to the window. Never resize the user's terminal.
        from utils.windows_console import native_frames
        self.frames = native_frames()
        self.rich_console = rich_console
        self._sync_size()

    def _sync_size(self):
        try:
            cols, rows = os.get_terminal_size(self.console.fileno())
        except (OSError, ValueError, AttributeError):
            return
        if cols > 0 and rows > 0 and (cols, rows) != self.viewport:
            self.viewport = cols, rows
            self.rich_console.size = (max(1, cols - 1), rows)
            if self.frames:
                self.frames.reset()

    def __getattr__(self, name):
        return getattr(self.console, name)

    def write(self, text):
        rewind = ""
        if self.rich_console is not None:
            self._sync_size()
            if self.frames:
                try:
                    rewind = self.frames.rewind(text)
                except (OSError, ValueError):
                    self.frames = None
        result = self.console.write(rewind + text)
        if self.diagnostics is not None:
            try:
                self.diagnostics.write(text)
                self.diagnostics.flush()
            except (OSError, ValueError):
                # Losing the observer must not stop a translation.
                self.diagnostics = None
        return result if not rewind else max(0, result - len(rewind))

    def writelines(self, lines):
        for line in lines:
            self.write(line)


# Windows spawn imports this script as __mp_main__. Hook markers use the
# original stderr directly, so they cannot interrupt the main Rich display.
if (__name__ in ("__main__", "__mp_main__")
        and os.environ.get("ZOTERO_NATIVE_CONSOLE") == "1"
        and sys.stdout is not None and sys.stderr is not None and not sys.stderr.isatty()):
    sys.stdout = sys.stderr = _ConsoleMirror(sys.stdout, sys.stderr)


def main():
    from importlib.metadata import distribution

    if sys.platform == "win32" and isinstance(sys.stdout, _ConsoleMirror):
        from rich import get_console
        sys.stdout.follow_window(get_console())

    from utils.table_process import install_table_process_policy
    from utils.table_mode import parse_table_mode
    from utils.math_compat import FLAG as MATH_FLAG
    from utils.table_runtime import (
        REFERENCE_FLAG,
        table_policy_supported,
        warn_native_table_fallback,
    )
    from utils.reference_skip import policy_supported, warn_native_fallback
    from utils.deepseek_thinking import EFFORT_PATCH_FLAG, FLASH_PATCH_FLAG

    mode = sys.argv.pop(1)
    mode = None if mode == "none" else parse_table_mode(mode)
    reference_skip = len(sys.argv) > 1 and sys.argv[1] == REFERENCE_FLAG
    if reference_skip:
        sys.argv.pop(1)
    flash_patch = len(sys.argv) > 1 and sys.argv[1] == FLASH_PATCH_FLAG
    if flash_patch:
        sys.argv.pop(1)
    # 校验绕过补丁与 flash 补丁走同一个安装器(后者已含 validate_settings 包裹)
    effort_patch = len(sys.argv) > 1 and sys.argv[1] == EFFORT_PATCH_FLAG
    if effort_patch:
        sys.argv.pop(1)
    math_compat = len(sys.argv) > 1 and sys.argv[1] == MATH_FLAG
    if math_compat:
        sys.argv.pop(1)
    from utils.bing_edge import FLAG as EDGE_FLAG
    edge = len(sys.argv) > 1 and sys.argv[1] == EDGE_FLAG
    if edge:
        sys.argv.pop(1)
        if "--bing" not in sys.argv:
            raise ValueError("Bing (Edge) requires --bing")
    from utils.chat_providers import FLAG as CHAT_FLAG, GO, parse_provider
    provider = None
    if sys.argv[1:2] == [CHAT_FLAG]:
        sys.argv.pop(1)
        provider = sys.argv.pop(1)
        from utils.free_routes import ROUTES
        if provider in ROUTES:
            if ROUTES[provider] not in sys.argv or edge:
                raise ValueError("Unexpected free translation route")
        elif parse_provider(provider)[0] == GO and '--config-file' in sys.argv:
            # Keep stop sequences out of argv and pass settings to spawned workers.
            path = Path(sys.argv[sys.argv.index('--config-file') + 1]).with_suffix('.go.json')
            if path.is_file():
                provider = (provider, json.loads(path.read_text(encoding='utf-8')))
    if mode and not table_policy_supported():
        warn_native_table_fallback()
        # Restore native table OCR for an unverified upstream version.
        if "--translate-table-text" not in sys.argv:
            sys.argv.append("--translate-table-text")
        mode = None
    if reference_skip and not policy_supported():
        warn_native_fallback()
        reference_skip = False
    restores = []
    try:
        # The parent handles debug/in-process translation. The composed
        # process policy also reinstalls hooks in fork/spawn child workers.
        if mode or reference_skip or flash_patch or effort_patch or math_compat or edge or provider or os.environ.get("ZOTERO_NEXT_MANAGED"):
            restores.append(
                install_table_process_policy(
                    mode, reference_skip=reference_skip,
                    flash_patch=flash_patch or effort_patch,
                    **({"math_compat": True} if math_compat else {}),
                    **({"provider": provider} if provider else {}),
                    **({"edge": True} if edge else {}),
                )
            )
        from utils.startup_diagnostics import install_progress_ipc
        dist = distribution("pdf2zh-next")
        restores.append(install_progress_ipc(getattr(dist, "version", "")))
        entry = next(
            entry
            for entry in dist.entry_points
            if entry.group == "console_scripts" and entry.name == "pdf2zh_next"
        )
        sys.argv[0] = "pdf2zh_next"
        return entry.load()()
    finally:
        for restore in reversed(restores):
            restore()


if __name__ == "__main__":
    sys.exit(main())
