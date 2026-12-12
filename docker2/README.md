# 🐳 Docker 部署指南（推荐）

Docker 将服务所需的一切打包，一键启动，无需关心复杂的环境配置，是**最简单、最稳定**的部署方式，强烈推荐新手用户使用。

## 第零步：安装 Docker

在使用 Docker 前，请根据您的操作系统完成 Docker 环境的安装。

<details>
<summary><b>点击展开/折叠 Docker 安装教程</b></summary>

### Windows 用户

1.  **开启 WSL2**：以**管理员身份**打开 PowerShell，执行 `wsl --install`，然后重启电脑。
2.  **安装 Docker Desktop**：访问 [Docker Desktop 官网](https://www.docker.com/products/docker-desktop/) 下载并安装。

### macOS 用户

访问 [Docker Desktop 官网](https://www.docker.com/products/docker-desktop/) 下载并安装。

### Linux 用户

执行以下命令一键安装：

```shell
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh
sudo usermod -aG docker $USER
# 重启或重新登录以生效
```

### 验证安装

打开终端，执行 `docker --version` 和 `docker compose version`，如果能看到版本号，说明安装成功。

</details>

## 第一步：获取部署源码

```sh
git clone https://github.com/guaguastandup/zotero-pdf2zh.git
cd zotero-pdf2zh/docker2
```

镜像默认从当前仓库内的 `server/` 构建。翻译结果保存在
`docker2/zotero-pdf2zh/translated/`，可选字体放在同一上级目录。

## 第二步：启动服务

在确保您位于含 Compose 文件的 `zotero-pdf2zh/docker2` 文件夹内后，执行以下命令：

```shell
# 首次启动或需要查看日志时，在前台启动
# 该命令会自动完成镜像构建和容器启动
docker compose up

# 日常使用，在后台静默运行
docker compose up -d
```

服务启动后，在宿主机打开 [健康检查](http://localhost:8890/health)，确认返回的 `status` 为 `ok`。

> 当前 Server 在容器启动时只通知更新，不会等待用户输入。旧版 Server 不支持此模式时，容器会关闭更新检查。翻译配置由 Zotero 插件随请求传入，普通用户无需额外准备 `config/` 目录。

## 第三步：配置 Zotero 插件

按 [README 的插件安装步骤](../README.md#download) 安装 XPI。同机部署时，在 Zotero 插件设置中将 **Python Server IP** 设置为 `http://localhost:8890`，然后检查连接。

## 第四步：容器管理常用命令

| 功能               | 命令                                                  |
| :----------------- | :---------------------------------------------------- |
| **查看状态**       | `docker compose ps`                                   |
| **查看日志**       | `docker compose logs -f`                              |
| **停止服务**       | `docker compose stop`                                 |
| **停止并删除容器** | `docker compose down`                                 |
| **重启服务**       | `docker compose restart`                              |
| **更新服务**       | 见[手动更新](#手动更新) |

---

## 💡 高级用法与常见问题

<details>
<summary><b>Q1: 什么是生产模式和开发模式？如何使用开发模式？</b></summary>

- **生产模式**：使用 `docker-compose.yaml` 将本地 Server 源码构建进镜像。
- **开发模式**：把仓库的 `server/` 映射到容器，可重启容器加载 Python 源码修改。

```sh
docker compose -f docker-compose.dev.yaml up -d --build
```

</details>

<details>
<summary><b>Q2: Docker 镜像下载太慢怎么办？</b></summary>

配置国内镜像加速器可大幅提升下载速度。推荐使用 `https://docker.xuanyuan.me`。

**Windows / macOS (Docker Desktop):**

1.  打开 Docker Desktop 设置 -> Docker Engine。
2.  在 JSON 配置中加入以下内容后，点击 "Apply & Restart"。
    ```json
    {
        "registry-mirrors": ["https://docker.xuanyuan.me"]
    }
    ```

**Linux:**
执行以下命令自动配置并重启 Docker。

```shell
sudo mkdir -p /etc/docker
sudo tee /etc/docker/daemon.json <<-'EOF'
{
  "registry-mirrors": ["https://docker.xuanyuan.me"]
}
EOF
sudo systemctl daemon-reload
sudo systemctl restart docker
```

</details>

<details>
<summary><b>Q3: 如何使用自定义字体？</b></summary>

挂载后，容器可以访问字体文件。是否能选用该字体取决于翻译引擎和插件支持的选项。

1.  将您的字体文件（如 `LXGWWenKai-Regular.ttf`）放入 `docker2/zotero-pdf2zh/` 文件夹。
2.  修改 `docker-compose.yaml`，取消字体挂载的注释：
    ```yaml
    # ...
    volumes:
        - ./zotero-pdf2zh/translated:/app/server/translated
        # 取消下面一行的注释
        - ./zotero-pdf2zh/LXGWWenKai-Regular.ttf:/app/LXGWWenKai-Regular.ttf
    ```
3.  重启容器：`docker compose up -d --build`。
</details>

<details>
<summary><b>Q4: 端口 8890 被占用了怎么办？</b></summary>

修改 `docker-compose.yaml` 中的端口映射，将冒号前的端口改成其他未被占用的端口，如 `8891`。

```yaml
ports:
    - "8891:8890" # 本地端口:容器端口
```

同时，在 Zotero 插件中将服务地址改为 `http://localhost:8891`。

</details>

<details>
<summary><b>Q5: 什么是 `restart: unless-stopped`？</b></summary>

这是 Docker 的一项重启策略，能确保服务的稳定性。它意味着：

- **除非您手动执行 `docker compose stop` 命令**，否则容器在任何情况下（如服务器重启、程序崩溃）都会自动重新启动。
- 这让您无需担心服务意外中断，是后台服务的最佳实践。
  </details>

<details>
<summary><b>Q6: 新版 Docker 部署和旧版插件(v2.4.3)的部署有什么区别？</b></summary>

本方案使用预装 `pdf2zh_next` 的镜像，仅支持该引擎，无需手动创建 `config.json`。

构建时需要仓库中的 `server/` 目录，请按第一步获取完整仓库。默认使用本地源码。若要改用指定的 `server.zip`，请在构建前将 `ZOTERO_PDF2ZH_SERVER_FILE_DOWNLOAD_URL` 设为该发行包的下载地址。

</details>

---

## 手动更新

此部署将引擎放在 Server 镜像内，与 `docker/` 的子容器方案不同。
等待任务结束。在 `docker2/` 目录下，默认源码部署先运行 `git pull --ff-only` 更新仓库。若指定了发行包地址，请先将其改为目标版本。确认更新成功后，依次执行以下命令，构建失败时不要替换现有容器。

```sh
docker compose build --pull --no-cache zotero-pdf2zh-v3
docker compose up -d --no-deps --no-build zotero-pdf2zh-v3
```

更新沿用 Compose 的基础镜像配置，不覆盖挂载的结果文件。
自定义服务名需替换命令中的名称。配置文件需显式挂载到 `/app/server/config` 才能跨重建保留。
不要用 `down -v` 更新，也不要在容器内交互覆盖源码。
