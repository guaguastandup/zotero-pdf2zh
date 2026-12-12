# Docker 部署

本页介绍仓库的 `docker/` 方案。Server 在一个容器中运行，`pdf2zh_next` 任务交给单独的引擎容器执行。[docker2 方案](https://github.com/guaguastandup/zotero-pdf2zh/tree/main/docker2)有独立的 Compose 配置和启动说明。

## 启动服务

先确认 `docker version` 和 `docker compose version` 都能正常运行。Compose 文件挂载了宿主机的 Docker 套接字，以便 Server 启动引擎容器。仅在可信的主机上使用可信镜像。如果仅供本机使用，建议启动前将 `docker-compose.yaml` 中的端口映射从 `"8890:8890"` 改成 `"127.0.0.1:8890:8890"`。

```sh
git clone https://github.com/guaguastandup/zotero-pdf2zh.git
cd zotero-pdf2zh/docker
docker pull awwaawwa/pdfmathtranslate-next:latest
docker compose up -d --build
docker compose logs --tail=50 pdf2zh-server
```

已有仓库时，直接进入 `docker/` 目录，从拉取引擎镜像开始。在宿主机访问 `http://127.0.0.1:8890/health`，核对运行版本。在 Zotero 中填写宿主机地址，去掉末尾的 `/health`，选择 `pdf2zh_next`，点击「检查连接」，再[试译一页](./configuration.md)。

如果宿主机端口冲突，只需更改端口映射中的宿主机端口，并在 Zotero 填写对应地址。例如，`"127.0.0.1:8891:8890"` 对应 `http://127.0.0.1:8891`。

下列命令分别用于查看实时日志、停止和重新启动服务。

```sh
docker compose logs -f pdf2zh-server
docker compose stop pdf2zh-server
docker compose start pdf2zh-server
```

配置和译文保存在宿主机的 `docker/config/` 与 `docker/translated/` 目录。迁移前请备份。

## 选择 Server 与引擎版本

默认构建会复制当前仓库的 `server/`。如需指定发行版，请在 `docker/.env` 中将 `ZOTERO_PDF2ZH_SERVER_FILE_DOWNLOAD_URL` 设置为该版本 `server.zip` 的完整下载地址。可通过 `ZOTERO_PDF2ZH_GITHUB_PROXY_PREFIX` 为这次下载添加代理前缀。修改后重新构建镜像。

Compose 的 `ZOTERO_PDF2ZH_FROM_IMAGE` 指定引擎镜像。当前启动脚本调用 `pdf2zh_next`，请使用提供该命令且依赖兼容的镜像。仅替换镜像名无法切换至旧版 `pdf2zh` 或 Wenyi。使用其他引擎可参考[本地安装指南](./installation.md)。

引擎镜像的 `latest` 标签会独立更新。使用[依赖特定 BabelDOC 版本的选项](./babeldoc-0.8.2.md)前，先核对镜像中的实际包版本。本地托管环境的 `python update_packages.py` 无法更新 Docker 镜像。

## 在宿主机上主动更新

等翻译结束后，将仓库更新至需要的版本，或修改固定的 Server ZIP 下载地址。进入 `docker/` 目录，按平台和更新范围选择一条命令执行。

| 更新范围 | macOS 或 Linux | Windows PowerShell |
| --- | --- | --- |
| 仅重新构建 Server | `sh update.sh` | `.\update.ps1` |
| 同时拉取配置的引擎镜像 | `sh update.sh all` | `.\update.ps1 all` |

脚本先检查 Compose 配置并构建镜像，再重建 Server 容器。构建或引擎拉取失败时，现有服务继续运行。重建期间会短暂中断服务，已有挂载保留。完成后检查 `docker compose logs --tail=50 pdf2zh-server` 和 `/health`。容器内发现新版时只提示，无需在容器里输入 y/n。

## 依赖警告排查

先确认错误来自 Server 容器还是引擎容器。遇到 Requests 的字符编码警告时，在实际报错的环境中分别核对 `charset-normalizer` 与 `chardet`。如果使用其他引擎镜像，请替换第二条命令中的镜像名。

```sh
docker compose exec -T pdf2zh-server python -m pip show requests charset-normalizer chardet
docker run --rm --entrypoint python awwaawwa/pdfmathtranslate-next:latest -m pip show requests charset-normalizer chardet
```

没有 pip 时可用 Python 的 `importlib.metadata.version()` 查询。确认具体依赖冲突后，调整镜像或构建配置并重新构建。直接在运行中的容器里改包，重建后可能丢失。另见[分阶段排障](./faq/by-stage.md)。
