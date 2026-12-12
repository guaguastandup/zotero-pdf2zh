# Homebrew on macOS and Linux

The [community Homebrew package](https://github.com/NightWatcher314/zotero-pdf2zh-server) installs the Server separately from the Zotero plugin. Its version can lag behind plugin releases. Check [the formula](https://github.com/NightWatcher314/homebrew-formula) before relying on features such as Wenyi or new BabelDOC options. For a matching plugin and Server pair, see [Installation](./installation.md).

## Install and verify

With [Homebrew](https://brew.sh/) installed, follow the community package's instructions for the original Zotero PDF2zh Server.

```sh
brew --version
brew tap NightWatcher314/formula
brew info zotero-pdf2zh
brew install zotero-pdf2zh
zotero-pdf2zh --port 47700
```

Keep this first session open while dependencies and resources are prepared. The example uses **47700**. In Zotero, enter `http://127.0.0.1:47700` in PDF2zh settings and click **Check Connection**. If you chose another port, use the address shown in the terminal. Verify the running version at `/health`, then [configure a translation service](./configuration.md) and translate a one-page PDF.

## Run in the background

On macOS, stop the foreground process with Ctrl+C after any active tasks finish. Start the service and verify its address again.

```sh
brew services start zotero-pdf2zh
brew services list
tail -n 50 "$(brew --prefix)/var/log/zotero-pdf2zh.log"
```

On Linux, use your system's service manager if you need background startup. If the port is occupied, check for an existing instance before starting a second one. For startup or dependency failures, compare the service log with the first error from a foreground run.

## Update or remove

Stop active jobs first and back up any configuration or translations you want to keep. On macOS, stop the managed service with `brew services stop zotero-pdf2zh`. Run `brew upgrade zotero-pdf2zh` to update, restart the service, then check its version and connection. To remove the package, run `brew uninstall zotero-pdf2zh`.

For package-specific issues, share the output of `brew info zotero-pdf2zh` and a redacted log excerpt with the [community maintainer](https://github.com/NightWatcher314/zotero-pdf2zh-server/issues).
