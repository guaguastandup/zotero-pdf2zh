"""Run the installed pdf2zh_next engine with optional runtime policies."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    from importlib.metadata import distribution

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
        if parse_provider(provider)[0] == GO and '--config-file' in sys.argv:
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
        if mode or reference_skip or flash_patch or effort_patch or math_compat or edge or provider:
            restores.append(
                install_table_process_policy(
                    mode, reference_skip=reference_skip,
                    flash_patch=flash_patch or effort_patch,
                    **({"math_compat": True} if math_compat else {}),
                    **({"provider": provider} if provider else {}),
                    **({"edge": True} if edge else {}),
                )
            )
        entry = next(
            entry
            for entry in distribution("pdf2zh-next").entry_points
            if entry.group == "console_scripts" and entry.name == "pdf2zh_next"
        )
        sys.argv[0] = "pdf2zh_next"
        return entry.load()()
    finally:
        for restore in reversed(restores):
            restore()


if __name__ == "__main__":
    sys.exit(main())
