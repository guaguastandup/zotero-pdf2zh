# Docker deployment

Use the repository's `docker/` directory for a Server container that delegates `pdf2zh_next` tasks to a separate engine image. The [docker2 deployment](https://github.com/guaguastandup/zotero-pdf2zh/tree/main/docker2) has its own Compose files and instructions.

## Start the service

Check that `docker version` and `docker compose version` work. The Compose file mounts the host Docker socket so the Server can start engine containers. Use a trusted host and trusted images. For local-only use, change the published port mapping in `docker-compose.yaml` from `"8890:8890"` to `"127.0.0.1:8890:8890"` before starting.

```sh
git clone https://github.com/guaguastandup/zotero-pdf2zh.git
cd zotero-pdf2zh/docker
docker pull awwaawwa/pdfmathtranslate-next:latest
docker compose up -d --build
docker compose logs --tail=50 pdf2zh-server
```

For an existing checkout, start in its `docker/` directory and skip the clone. Check `http://127.0.0.1:8890/health` from the host. In Zotero, enter the host URL without `/health`, select `pdf2zh_next`, click **Check Connection** and [try one page](./quick-start.md). If the host port is taken, change only the host port in the mapping and use it in Zotero. For example, `"127.0.0.1:8891:8890"` publishes the service at `http://127.0.0.1:8891`.

```sh
docker compose logs -f pdf2zh-server
docker compose stop pdf2zh-server
docker compose start pdf2zh-server
```

The directories `docker/config/` and `docker/translated/` persist on the host. Back them up before moving the service.

## Choose the Server and engine versions

The default build copies `server/` from the current checkout. To build a particular release, set `ZOTERO_PDF2ZH_SERVER_FILE_DOWNLOAD_URL` in `docker/.env` to that release's exact `server.zip` URL. The optional `ZOTERO_PDF2ZH_GITHUB_PROXY_PREFIX` applies to this download. Rebuild after changing either value.

The engine image comes from `ZOTERO_PDF2ZH_FROM_IMAGE` in Compose. Choose an image that provides the `pdf2zh_next` command and compatible dependencies. Changing the image name alone cannot turn this wrapper into a legacy `pdf2zh` or Wenyi installation. For other engines, see [local installation](./installation.md).

The engine image's `latest` tag can change independently of the Server. Check its installed versions before using [version-specific BabelDOC options](./babeldoc-0.8.2.md). The managed local environment updater does not control these containers.

## Update from the host

Wait for translations to finish. Update the checkout to your intended revision or change the pinned ZIP URL. Run **one** of these commands from `docker/`.

| Scope | macOS or Linux | Windows PowerShell |
| --- | --- | --- |
| Rebuild the Server only | `sh update.sh` | `.\update.ps1` |
| Also pull the configured engine image | `sh update.sh all` | `.\update.ps1 all` |

The scripts validate Compose settings and rebuild before recreating the Server. A failed build or engine pull leaves the running service in place. Recreation causes a brief interruption and keeps the bind mounts. Check `docker compose logs --tail=50 pdf2zh-server` and `/health` again. Update notifications in the container require no keyboard input.

## Diagnose dependency warnings

Identify which container printed the error. For a Requests warning, check both `charset-normalizer` and `chardet` in that environment before changing packages. Replace the engine image below if you use another tag.

```sh
docker compose exec -T pdf2zh-server python -m pip show requests charset-normalizer chardet
docker run --rm --entrypoint python awwaawwa/pdfmathtranslate-next:latest -m pip show requests charset-normalizer chardet
```

If the image lacks pip, use Python's `importlib.metadata.version()`. Correct the image or its build configuration and rebuild. Changes made inside a running container may disappear when it is recreated. See [Troubleshooting by stage](./faq/by-stage.md).
