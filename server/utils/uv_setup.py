"""Compatibility entry point for the old Windows uv setup script."""
import argparse
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    from utils import package_network
    from utils.venv import VirtualEnvManager
    from utils.asset_warmup import AssetWarmup

    parser = argparse.ArgumentParser()
    parser.add_argument("--no-mirror", action="store_true")
    parser.add_argument("--upgrade", action="store_true")
    parser.add_argument("--warmup", action="store_true")
    args = parser.parse_args()
    if args.no_mirror:
        package_network.DEFAULT_INDEXES = [("PyPI", "https://pypi.org/simple")]
    manager = VirtualEnvManager(None, None, "uv", enable_mirror=not args.no_mirror, prompt_update=False)
    for engine in ("pdf2zh", "pdf2zh_next"):
        if not (manager.install_packages(engine, "uv") if args.upgrade else manager.ensure_env(engine)):
            return 1
    if args.warmup:
        python, env = manager.get_python_and_env("pdf2zh_next")
        AssetWarmup().prepare(python, env)
    return 0


if __name__ == "__main__":
    sys.exit(main())
