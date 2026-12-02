# zotero-pdf2zh Docker 使用说明

> 如果你想使用 **pdf2zh**（而不是 **pdf2zh_next**）作为翻译引擎，请直接跳到文末章节：**“（可选）切换为 pdf2zh”**。

## 0. 先确认 Docker 就绪

```bash
docker version
docker compose version
```

> 如果显示不了 `docker compose`，你可能安装的是老版 `docker-compose`，后续命令把 `docker compose` 换成 `docker-compose` 即可。

---

## 1. 获取部署源码

```sh
git clone https://github.com/guaguastandup/zotero-pdf2zh.git
cd zotero-pdf2zh/docker
```

已有仓库时，更新代码后进入仓库的 `docker/` 目录。镜像默认从当前仓库内的
`server/` 构建，配置和翻译文件仍保存在部署目录的 `config/` 和 `translated/` 下。

## 2. 预拉取 `pdf2zh_next` 镜像

运行时临时拉镜像容易超时，先拉更稳。

```bash
docker pull awwaawwa/pdfmathtranslate-next:latest
```

**Docker镜像加速**

如果你（或你的组织）有可靠的镜像加速端点，可以在 Docker 里配置“registry-mirrors”，让所有 docker pull 走加速：

Docker Desktop（Win/macOS）：Settings → Docker Engine，在 JSON 中加入：

```json
{
    "registry-mirrors": ["https://<your-mirror-endpoint>"]
}
```

保存并 Restart。

Linux：编辑 /etc/docker/daemon.json：

```json
{
    "registry-mirrors": ["https://<your-mirror-endpoint>"]
}
```

然后 sudo systemctl restart docker。
官方文档示例见：registry mirrors 配置说明。[Docker Documentation](https://docs.docker.com/docker-hub/image-library/mirror/)

> 注：镜像站点通常由云厂商/公司私有仓库提供，域名会有差异；配置前请确认可用性与信任度。

---

## 3. 启动服务（在 `docker/` 目录内）

```bash
docker compose up -d --build
```

看到类似输出即表示启动成功：

```cmd
* Running on http://127.0.0.1:8890
* Running on http://172.18.0.2:8890
```

常用命令：

```cmd
docker start zotero-pdf2zh
docker stop zotero-pdf2zh
docker logs -f zotero-pdf2zh   # 查看实时日志/排错
```

---

## （可选）切换为 `pdf2zh`

> 默认镜像是 `pdf2zh_next`。如果你只想用 **1.x** `pdf2zh`（`byaidu/pdf2zh:1.9.6`），按下述最小改动即可。

### 0）预拉取经典镜像

```bash
docker pull byaidu/pdf2zh:1.9.6
```

下面只给“改哪儿、怎么改”的最小改动，改完后重构即可。

---

## 1) 修改 Dockerfile

**A. 更换镜像变量，改为1.x**

找到：

```dockerfile
    ZOTERO_PDF2ZH_FROM_IMAGE=awwaawwa/pdfmathtranslate-next:latest
```

改为：

```dockerfile
    ZOTERO_PDF2ZH_FROM_IMAGE=byaidu/pdf2zh:1.9.6
```

**B. 删除“next 包装器”整段**

找到

```dockerfile
RUN printf '%s\n' \
  '#!/usr/bin/env bash' \
  'set -euo pipefail' \
  'img="${ZOTERO_PDF2ZH_FROM_IMAGE:-awwaawwa/pdfmathtranslate-next:latest}"' \
  'cid="$(cat /etc/hostname)"' \
  'exec docker run --rm --volumes-from "${cid}" -e TZ -e http_proxy -e https_proxy -e HF_ENDPOINT "$img" pdf2zh_next "$@"' \
  > /usr/local/bin/pdf2zh_next && chmod +x /usr/local/bin/pdf2zh_next
```

整块修改为：

```dockerfile
RUN printf '%s\n' \
  '#!/usr/bin/env bash' \
  'set -euo pipefail' \
  'img="${ZOTERO_PDF2ZH_FROM_IMAGE:-byaidu/pdf2zh:1.9.6}"' \
  'cid="$(cat /etc/hostname)"' \
  'exec docker run --rm --volumes-from "${cid}" -e TZ -e http_proxy -e https_proxy -e HF_ENDPOINT "$img" pdf2zh "$@"' \
  > /usr/local/bin/pdf2zh && chmod +x /usr/local/bin/pdf2zh
```

> 其它构建和启动步骤保持不变。

## 2) 修改 `docker-compose.yaml`

找到

```yaml
ZOTERO_PDF2ZH_FROM_IMAGE: awwaawwa/pdfmathtranslate-next:latest
```

改为：

```yaml
ZOTERO_PDF2ZH_FROM_IMAGE: byaidu/pdf2zh:1.9.6
```

如需挂字体（可选，字体文件与 `docker-compose.yaml` 同级）：

```yaml
volumes:
    - ./translated:/app/server/translated
    - ./config:/app/server/config
    - ./LXGWWenKai-Regular.ttf:/app/LXGWWenKai-Regular.ttf:ro # 可选
    - /var/run/docker.sock:/var/run/docker.sock
```

## 3) 重构启动（在 `docker` 目录）

```bash
docker compose down
docker compose up -d --build
```

常用命令：

```cmd
docker start zotero-pdf2zh
docker stop zotero-pdf2zh
docker logs -f zotero-pdf2zh   # 查看实时日志/排错
```

> 插件里把 **翻译引擎** 选成 `pdf2zh`（经典版）。

---

## 镜像使用教程

镜像默认使用本地源码。如果要构建正式版或镜像站提供的 Server 包，可在
`docker/` 下的 `.env` 中设置下载地址，例如：

```dotenv
ZOTERO_PDF2ZH_SERVER_FILE_DOWNLOAD_URL=https://github.com/guaguastandup/zotero-pdf2zh/releases/download/v4.1.8/server.zip
```

需要 URL 代理时，可以另外设置 `ZOTERO_PDF2ZH_GITHUB_PROXY_PREFIX`。运行
`docker compose build --no-cache && docker compose up -d` 应用配置。

## 常见检查与排错

- **查看最终配置是否生效**

    ```bash
    docker compose config
    ```

    确认 `build.args.SERVER_ZIP_URL` 与（如有）`GITHUB_PROXY_PREFIX` 是你期望的值。

- **构建日志中下载地址**
  会打印 `Download server from: ...`，可以直接确认是否命中代理或 jsDelivr。

- **404 / 连接超时**

    - 404：检查 URL 是否正确、tag 或 commit 是否存在；
    - 超时：尝试切换到另一种镜像方式，或更换代理前缀域名。

- **bash: not found**

    - 如果你选择**方案 A（改用 `/bin/sh`）**，不会出现；
    - 如果坚持使用 bash，请在 Dockerfile 里把 `bash` 安装上（见上面的“方案 B”）。

### 构建与启动（通用）

```bash
# 首次或修改镜像源后建议不走缓存
docker compose build --no-cache

# 后台启动
docker compose up -d

# 查看实时日志
docker compose logs -f
```

祝您使用愉快！

## 主动更新（无需在容器中输入 y/n）

在**宿主机**的 `docker` 目录执行，先等待正在进行的翻译完成。

macOS / Linux：

```sh
sh update.sh          # 默认只更新 Server 镜像
sh update.sh all      # 同时拉取 Compose 配置指定的翻译引擎镜像
```

Windows PowerShell：

```powershell
.\update.ps1
.\update.ps1 all
```

脚本先检查 Compose 配置，再无缓存构建并拉取基础镜像，成功后重建
`pdf2zh-server` 服务。不执行 `down -v` 或清理卷；已有 `config` 和 `translated`
挂载保留。构建或引擎拉取失败时不重启现有服务。重建阶段会短暂中断服务，
不是零停机更新。最后检查 `docker compose logs --tail=50 pdf2zh-server` 确认启动成功。

脚本从当前检出的源码构建镜像。使用 Git 更新仓库后执行脚本即可部署该次修改。
设置了明确的 Server ZIP 下载地址时，脚本会继续使用该地址。

Docker 内不要运行 `python update_packages.py` 来替代镜像更新：该工具管理
uv/Conda 环境，不负责重建 Docker 镜像。运行容器内直接改包也会在重建后丢失。

### charset / Requests 版本诊断

需要区分 `charset-normalizer` 与 `chardet`。2026-11-25 核对，前者最新为
3.5.3，仍满足 Requests 的 `>=2,<4`；后者为 7.7.0，可能超出旧 Requests 的
`>=3.0.2,<6` 检查范围。不能仅凭警告里同时出现 charset 就判断前者过高。

用**实际报错的引擎 Python**执行 `python -m pip show requests charset-normalizer chardet`，
会列出版本并捕获 Requests 导入警告，不修改依赖。Docker 的 Server 和子引擎是
不同容器，应在报错对应的镜像中检查。也可以查看镜像的包列表：

```sh
docker compose exec -T pdf2zh-server python -m pip show requests charset-normalizer chardet
# 子引擎请将镜像名换成实际配置值；诊断脚本需使用包含该脚本的新 Server 包。
docker run --rm --entrypoint python awwaawwa/pdfmathtranslate-next:latest -m pip show requests charset-normalizer chardet
```

若镜像没有 pip，可用 Python 的 `importlib.metadata.version()` 查询。
确认包名、Requests 版本及警告全文后再选择兼容组合，不盲目升级或降级。

Server 统一更新策略：Docker 默认使用 `--update-mode=notify`，发现新版只在日志提示，不等待输入、不自动更新。
普通源码用户也可选择 `notify`、`prompt` 或 `off`。旧参数 `--check_update=False` 优先关闭检查。
