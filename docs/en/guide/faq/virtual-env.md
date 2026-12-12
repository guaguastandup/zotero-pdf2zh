# Virtual environments

## Do I need Python or uv before starting?

For a new local installation, follow [Quick start](../quick-start.md). The bundled launcher prepares uv, Python 3.12 and the packages needed by the Server. A working Conda installation can also be used. The Server and each translation engine can have separate Python environments, so seeing a successful connection does not confirm the engine is ready.

With managed environments enabled, `auto` reuses an existing uv or Conda environment and prefers uv for a fresh one. The current source prepares the default `pdf2zh_next` environment in the background. Other engines can remain pending until first use. Release 4.2.0 may begin setup during the first task.

## How do I check which environment is used?

Start with **Doctor & Logs** on the Server monitor. For manual checks, open the extracted Server folder and use the Python environment that runs `server.py`. The following read-only commands show the detected paths, versions, runtime health and package source connectivity.

```sh
python manage_packages.py status --engine pdf2zh_next
python manage_packages.py doctor --engine pdf2zh_next
python manage_packages.py network
```

Replace `pdf2zh_next` with `pdf2zh` or `wenyi` when checking a different engine. If an older package lacks a command, consult `python manage_packages.py --help`. With [Docker](../docker.md), inspect the affected container instead.

## uv or Conda is missing in my terminal

After installation, open a new terminal and try `uv --version` or `conda --version`. A launcher-local copy of uv in `.launcher-tools` may be unavailable on your normal PATH. If the launcher works, keep using it. For a manual Conda setup, check `conda env list` and confirm which interpreter runs the Server.

## Windows Conda cannot find Python

Conda places `python.exe` at the environment root. Windows uv environments use `Scripts\\python.exe`. Version 4.1.0 could mistake a healthy Conda environment for a broken one. Use a matching plugin and Server from 4.1.1 or later and keep the working environment. This command checks the interpreter path.

```sh
conda run -n zotero-pdf2zh-next-venv python -c "import sys; print(sys.executable)"
```

If the engine needs repair, wait for active translations to finish and run `python update_packages.py --engine pdf2zh_next --env-tool conda` in the Server folder.

## Failed to canonicalize script path

Moving or renaming a Server folder can leave an existing uv environment pointing to its old location. Check the executable path in the task log and compare it with the current folder. If possible, restore the original path and update the shortcut. If you need to keep the new location, stop the Server, move the affected uv environment aside as a backup, and let managed setup recreate it. Preserve `config/`, `translated/` and other working environments.

## What does CalledProcessError mean?

An engine subprocess exited with an error. Open the failed task in the Server monitor and look for the first concrete message before the exit code. An import failure points to that interpreter's packages. An API authentication error calls for a [service configuration check](./translation-service.md). For BabelDOC download retries, check the [asset download steps](./network.md). Python package mirrors and model or font downloads use different sources.

## How do I update the translation engine?

For the current managed installation, update the Server source first. Once active jobs finish, run `python update_packages.py --engine pdf2zh_next`, check versions again and restart the Server. The update uses the managed environment and the version combination supported by that Server. See [Engine updates](../package-update.md) and [BabelDOC 0.8.2 compatibility](../babeldoc-0.8.2.md) before changing packages individually.

## Can I skip virtual environment management?

The following advanced alternative is for the published 4.2.0 pdf2zh_next / BabelDOC 0.7.1 combination on Python 3.12. For the current 0.8.2 adaptation, use a managed environment and `python update_packages.py --engine pdf2zh_next`; simply replacing the version in this pip command causes a dependency conflict.

```shell
# Published 4.2.0 baseline, in the Python environment used for the Server
python -m pip install -r requirements.txt pdf2zh_next==2.10.2 BabelDOC==0.7.1 PyMuPDF==1.28.2 "bitstring>=4.3.0,<5"
python server.py --enable_venv=False
```

The legacy pdf2zh engine needs a different PyMuPDF version. Use a separate [managed environment](../installation.md) for it.
