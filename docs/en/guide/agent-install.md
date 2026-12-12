# Set up Zotero PDF2zh with an AI agent

Copy this prompt into an agent that can operate your computer.

> Read https://zotero-pdf2zh.github.io/en/guide/agent-install.html and help me install or troubleshoot Zotero PDF2zh. Follow the six steps in order. Reuse working settings and use the official Start-Server launcher for a new local installation. Verify the address Zotero connects to. Help me choose a service and output format, let me enter any API key myself, and ask me to start one translation in Zotero. Watch resource preparation and verify that I can open the new attachment. For local use, verify a shortcut for next time. If a step fails, start with the first specific error and check the project README. Keep debug mode off and leave the launcher, Server and engine source unchanged.

## Six steps for installation and troubleshooting

Check what already works before making changes. Start with the first unverified step, change one relevant setting at a time, and retest the same sample. Follow the [project README](https://github.com/guaguastandup/zotero-pdf2zh#readme) and the [FAQ by stage](./faq/by-stage.md) for the failing step.

1. **Prepare the environment.** Check the active Zotero profile and installed plugin version. Download `zotero-pdf-2-zh.xpi` and `server.zip` from the [same release](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest). Install the XPI in **Tools → Plugins**. Extract the entire ZIP to a permanent, writable folder with space for dependencies and caches. Keep previous configurations and translations. Run the launcher in the folder containing `server.py` and `requirements.txt`. The launcher prepares uv, Python 3.12 and Server dependencies. Keep a working Conda, Docker or remote setup if the user already has one.
2. **Match Zotero to the running Server.** Compare the listening address in the log with the plugin's Server URL. Test `/health` from the Zotero computer and have the user click **Check Connection**. The usual local address is `http://127.0.0.1:8890`. Check the discovered address if the launcher selected another port. With multiple instances, confirm the intended process and version. For [Docker](./docker.md), use the published host port. After changing a launcher or proxy, verify which process owns the port before testing again.
3. **Choose an engine, provider and output.** Start with `pdf2zh_next` and `siliconflowfree` for a trial without a key. Show the user [API configuration](./configuration.md) if they prefer their own provider. Have them enter the key directly in Zotero, activate the configuration, and select the matching service. Confirm the language pair and choose Mono for translation only or Dual for both languages.
4. **Have the user start a translation.** Use a non-sensitive one-page PDF with selectable text. Expand its parent item, right-click the original PDF attachment and choose **PDF2zh → Translate PDF**. Record the task ID or time. If no task appears, check the attachment, menu and connection before investigating the engine.
5. **Watch resource preparation.** With the current managed source build, the Server prepares the default engine and checks BabelDOC assets in the background. The first task waits for that preparation. Release 4.2.0 may start downloads only on the first task. Warmup checks cached resources locally and downloads missing or damaged files without a model API call. If bytes or file sizes are increasing, keep the Server window open. When a download fails, check the specific URL, proxy, cache permissions and disk space on the engine host. A Python package mirror only covers package downloads.
6. **Verify the result.** Match the completed task with the new attachment under the original Zotero item. Have the user open it and check language, layout and unexpected colored boxes. If the engine finished but the attachment is missing, compare the output files with the Server response and Zotero import log. For local installations, make a shortcut to the existing launcher and verify the next launch after any running jobs finish.

## Local launchers

| Platform | Launch from the fully extracted folder |
| --- | --- |
| Windows | Double-click `Start-Server-Windows.cmd`. |
| macOS | Double-click `Start-Server-macOS.command`. |
| Linux | Open `Start-Server-Linux.desktop`, allowing execution if needed. The shell alternative is `sh ./Start-Server-macOS.command`. |

Keep the launcher next to the Server files. If a shortcut fails, check the working directory, quoting and interpreter path. See [Installation](./installation.md) for manual setup of earlier packages.

## Diagnose only the failing step

- **Environment.** In the Server folder, use its Python to check `python manage_packages.py --help`. Where available, run `python manage_packages.py status --engine pdf2zh_next` and `python manage_packages.py doctor --engine pdf2zh_next`. Replace the engine name if needed. For package download failures use `python manage_packages.py network`. See [Engine updates](./package-update.md).
- **Assets.** Once network access is restored, `babeldoc --warmup` in the same engine environment can complete missing downloads. Preserve existing caches. See [Network troubleshooting](./faq/network.md).
- **Provider.** Investigate credentials or quota only after the task reaches the provider. Check the active service, model ID and Base URL against the provider response. For a rate limit, lower QPS and respect the retry interval. Stop repeated paid requests if quota is exhausted.
- **Logs.** In 4.2.0 and later, copy the redacted task log from the Server monitor. The last 160 lines may omit the start of the task. For older or unavailable logs, look up the corresponding time in `server/logs/server.log`. Review personal information before sharing and keep API keys out of chat.

Use normal translation mode throughout. If a fix would require editing source, collect the versions, reproduction steps and redacted evidence for the maintainer. Report separately whether the connection, engine check and actual translated attachment were verified.
