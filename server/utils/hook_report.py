"""Report only policy outcomes, independent of terminal encoding and log chunking."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import tempfile

ENV = "ZOTERO_PDF2ZH_REPORT_DIR"
COUNTERS = {"references": ("count",), "tables": ("count", "preserved"),
            "math": ("count", "rules", "fonts")}
STATES = {"none", "native", "applied", "ocr", "fuse", "rotated"}


def emit_marker(message):
    """Keep machine-readable hook events out of the shared Windows console."""
    pipe = sys.__stderr__
    if os.environ.get("ZOTERO_NATIVE_CONSOLE") == "1" and pipe and not pipe.isatty():
        # table_runner reserves the original stderr for the per-job observer.
        # A spawned worker has no access to the CLI's live cursor position.
        try:
            pipe.write("\n" + message + "\n")
            pipe.flush()
        except (OSError, ValueError):
            pass
        return
    print(message, flush=True)


def record(kind, status, **counts):
    """A per-job directory is inherited by spawned workers. Never report PDF text."""
    folder = os.environ.get(ENV)
    if not folder or kind not in COUNTERS or status not in STATES:
        return
    try:
        data = {key: int(counts.get(key, 0)) for key in COUNTERS[kind]}
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, prefix=kind + "-",
                                         suffix=".json", delete=False) as f:
            json.dump(dict(data, status=status), f)
    except (OSError, TypeError, ValueError):
        pass  # Diagnostics must never abort a translation.


def _collect(folder, kind):
    result = {"status": "unknown"}
    # Read after the engine exits. Count matched regions across document parts.
    for path in sorted(Path(folder).glob(kind + "-*.json")):
        try:
            if path.is_symlink() or path.stat().st_size > 512:
                continue
            data = json.loads(path.read_bytes())
            if not isinstance(data, dict) or data.get("status") not in STATES:
                continue
            if any(type(data.get(k)) is not int or not 0 <= data[k] <= 10**8
                   for k in COUNTERS[kind]):
                continue
            if result["status"] in ("unknown", "none") or data["status"] == "applied":
                result["status"] = data["status"]
            for key in COUNTERS[kind]:
                result[key] = result.get(key, 0) + data[key]
        except (OSError, ValueError, TypeError):
            continue
    return result


@contextmanager
def job_report(config, effects):
    requested = [key for key, enabled in (
        ("references", config.skip_references), ("tables", config.table_mode),
        ("math", config.math_compatibility)) if enabled]
    if not requested:
        yield {}
        return
    try:
        temp = tempfile.TemporaryDirectory(prefix="pdf2zh-report-")
    except OSError:
        effects.update({k: {"status": "unknown"} for k in requested})
        yield {ENV: ""}
        return
    try:
        yield {ENV: temp.name}
        for key in requested:
            effects[key] = _collect(temp.name, key)
    finally:
        try:
            temp.cleanup()
        except OSError:
            pass
