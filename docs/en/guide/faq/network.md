# Network Issues

## NetworkError when attempting to fetch resource

Open the address printed by the Server on the computer running Zotero. For a local installation the default is `http://127.0.0.1:8890`. If you see another application, check the port. If you see the PDF2zh monitor, use that exact address in the plugin and check the connection.

## Downloads or translation requests time out

A reachable Server can still have trouble reaching an external service. Check whether the log mentions uv or PyPI, BabelDOC assets, or the translation provider. Changing the package index only affects Python packages. Keep the Server open while assets are downloading. See [troubleshooting by stage](./by-stage.md) for the next step.
