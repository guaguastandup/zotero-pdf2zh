"""Narrow installation bridge for next 2.10.2's stale BabelDOC upper bound.

No global --no-deps: install the complete upstream dependency set first, then
the tested BabelDOC release and its dependencies. Keep the metadata exception
explicit until pdf2zh-next publishes support for the new release.
"""
from __future__ import annotations

from importlib import metadata
from pathlib import Path
import sys

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def install_phases(requirements: list[str]) -> list[list[str]]:
    parsed = [Requirement(raw) for raw in requirements]
    next_pins = [r for r in parsed if canonicalize_name(r.name) == "pdf2zh-next"]
    babel_pins = [r for r in parsed if canonicalize_name(r.name) == "babeldoc"]
    if (len(next_pins) != 1 or len(babel_pins) != 1
            or str(next_pins[0].specifier) != "==2.10.2"
            or str(babel_pins[0].specifier) != "==0.8.2"
            or next_pins[0].marker or babel_pins[0].marker
            or next_pins[0].extras or babel_pins[0].extras):
        return [list(requirements)]
    # This is deliberately exact, not a general dependency override mechanism.
    base = ["BabelDOC==0.7.1" if canonicalize_name(r.name) == "babeldoc" else raw
            for raw, r in zip(requirements, parsed)]
    # Retain explicit user constraints in the second resolution as well. Only
    # next itself is omitted because its declared upper bound is the exception.
    final = [raw for raw, r in zip(requirements, parsed)
             if canonicalize_name(r.name) != "pdf2zh-next"]
    return [base, final]


def known_metadata_exception(parent: str, parent_version: str,
                             dependency: Requirement, installed: str) -> bool:
    return (canonicalize_name(parent) == "pdf2zh-next"
            and parent_version == "2.10.2"
            and canonicalize_name(dependency.name) == "babeldoc"
            and str(dependency.specifier) == "<0.8.0,>=0.7.1"
            and installed == "0.8.2")


def check_dependencies() -> list[str]:
    errors = []
    for dist in metadata.distributions():
        name = dist.metadata["Name"]
        for raw in dist.requires or ():
            req = Requirement(raw)
            if req.marker and not req.marker.evaluate({"extra": ""}):
                continue
            try:
                installed = metadata.version(req.name)
            except metadata.PackageNotFoundError:
                errors.append(f"{name} requires {raw}, which is missing")
                continue
            if req.specifier and not req.specifier.contains(installed, prereleases=True):
                if known_metadata_exception(name, dist.version, req, installed):
                    print("Known metadata exception: pdf2zh-next 2.10.2 requires BabelDOC <0.8.0; using tested 0.8.2")
                else:
                    errors.append(f"{name} requires {raw}, installed {installed}")
    return errors


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "check"))
    parser.add_argument("--tool", choices=("uv", "conda"), default="conda",
                        help="conda uses this interpreter's pip, without creating an environment")
    parser.add_argument("--index-url", default="https://pypi.org/simple")
    args = parser.parse_args()
    if args.action == "install":
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from utils.environment_lifecycle import load_requirements, _run_install
        _, requirements = load_requirements("pdf2zh_next", args.tool)
        if not _run_install(args.tool, Path(sys.executable), requirements, [args.index_url]):
            return 1
    errors = check_dependencies()
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
