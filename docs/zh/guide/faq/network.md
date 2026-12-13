# 网络问题

## 先看启动窗口中的地址

使用默认本机启动器时，若已有 PDF2zh Server 在候选端口运行，启动器会复用它。此时关闭新开的提示窗口即可。若版本或目录不对，等原任务结束后停止原服务，再启动新目录的脚本。

如果 8890 由其他程序占用，Server 会尝试 8891 至 8899，全部占用时请求系统分配空闲端口。插件先检查已配置的地址。连接失败时，本机默认配置可通过发现文件或候选端口查找服务。自动发现失败时，在「Python Server IP」填入终端实际地址。指定端口、远程服务和 Docker 映射请按实际部署核对。

关于网络连接、端口占用、下载卡顿等问题。

---

## NetworkError when attempting to fetch resource 🔥

### 问题描述

翻译时提示 "NetworkError when attempting to fetch resource" 或类似网络错误。

### 原因

1. 插件版本过旧
2. server.py 脚本未运行
3. 端口被占用或防火墙阻止
4. 杀毒软件拦截

### 解决方案

请按以下顺序逐步排查：

1. **确保插件是最新版**
   - 检查 Zotero 插件和 Server 是否来自同一发布版本
   - 在 Zotero 中检查更新或重新下载最新 xpi 文件

2. **确保 server.py 脚本正在运行**
   - 翻译过程中需要保证 server.py 脚本开启
   - 检查终端是否有输出日志

3. **核实是谁在监听**。以下以本机 8890 为例，自定义端口请替换。Windows PowerShell 可运行：

   ```powershell
   Get-NetTCPConnection -LocalPort 8890 -State Listen |
     Select-Object -ExpandProperty OwningProcess -Unique |
     ForEach-Object { Get-CimInstance Win32_Process -Filter "ProcessId = $_" } |
     Select-Object ProcessId, CreationDate, ExecutablePath, CommandLine
   ```

   Windows CMD 可用 `netstat -ano -p tcp` 找本地端口为 8890 的 LISTENING 行及 PID；macOS / Linux 用 `lsof -nP -iTCP:8890 -sTCP:LISTEN`，再用 `ps -p <PID> -o pid,lstart,args` 核对启动时间和命令。命令行只在本机查看，分享前遮盖密钥。Docker 或后台服务还要对照容器映射或服务管理器。关闭快捷方式的提示窗口后，再查一次监听 PID。

4. **按端口归属处理**
   - 已是预期的 PDF2zh，可直接使用。如果刚改过启动环境或代码，请按 [Agent 指南](../agent-install.md)核实旧进程退出、新进程接手。其他程序需要保留该端口时，可为 PDF2zh 选择空闲端口（如 9999）。
   - 切换端口需要修改两个地方：
     - Zotero 插件配置里的 "Python Server IP" 中的 `:8890` 修改为 `:9999`
     - 在原启动命令的 `server.py` 后追加 `--port=9999`，保留原有参数

5. **检查防火墙**
   - 确保防火墙允许 Python 访问网络
   - Windows：允许 Python 通过 Windows 防火墙
   - macOS：系统偏好设置 → 安全性与隐私 → 防火墙选项

6. **核对本机连接和安全软件记录**
   - 在 Server 所在电脑打开 `http://127.0.0.1:8890/health`，改过端口时使用实际端口
   - 若能看到状态和版本，核对 Zotero 中的 Server 地址；跨设备访问时再检查监听地址和拦截记录

7. **检查终端日志**
   - 如果执行翻译时终端有日志输出/正在尝试翻译，此后报网络错误
   - 应该优先解决终端中提示的具体报错，而不是网络问题

---

## 翻译卡在某个地方不动 🔥

### 问题描述

翻译进度条卡在某个位置（如 10/100）不动，或者长时间没有响应。

### 原因

4.3.0 的托管 Server 会在启动后后台预热 BabelDOC 的字体、排版模型等资源。缓存完整时只做本地校验；缺失或损坏时才下载。旧版仍可能在第一次翻译时准备资源。

### 解决方案

正在下载首次翻译所需资源，耗时取决于网络。请保持 Server 窗口打开。

出现 `retrying` 时任务可能仍在自动重试。最终失败后，查看本次资源地址、错误、代理与缓存目录权限；恢复网络后可重新提交任务。PyPI 镜像不负责 BabelDOC assets 下载。

持续无法下载时，可考虑与实际引擎和 BabelDOC 版本匹配的 Windows `with-assets` 包。确认使用同一账号及缓存目录；不同版本的缓存不保证互通。4.3.0 的预热不需要试译文章，也不需要调用翻译 API。

---

## 预热步骤卡住

### 问题描述

Server 后台预热或在引擎环境中运行 `babeldoc --warmup` 时，长时间没有进展。

### 原因

预热先校验本地资源，缺失或损坏时才下载。请结合最新下载日志判断是否仍有进展。

### 解决方案

见上方"翻译卡在某个地方不动"的解决方案。

---

## 第一次翻译时进度条一直卡在某一处

### 问题描述

没使用预热方法，在 pdf2zh_next 的第一次翻译时，进度条一直卡在某一处（如 10/100），或出现 "assets download failed" 的问题。

### 原因

如果后台预热未完成，或使用的是 4.2.0，首次翻译可能还在等待字体和模型下载。

### 解决方案

见上方"翻译卡在某个地方不动"的解决方案。

---

## Gitee 自动更新提示 File is not a zip file 🔥

### 问题描述

启动 Server 后检查更新，选择 Gitee，提示发现 4.1.1，确认更新后失败：

```text
尝试下载 Server 发布包: https://gitee.com/guaguastandup/zotero-pdf2zh/repository/archive/v4.1.1.zip
✅ Server 发布包 下载完成
❌ 更新失败: File is not a zip file
```

### 原因

v4.1.0 的 Gitee 更新误用了仓库源码归档地址。Gitee 对该地址常返回 HTML 登录页（HTTP 200），不是 zip。下载被当成成功，解压才失败。因此卡在 4.1.0，无法自动升到 4.1.1。

v4.0.3 用的是仓库里的 `raw/main/server.zip`。新版本改为 Release 附件 `server.zip`，不能再下源码归档。

### 解决方案

新版本会同时尝试 Gitee 与 GitHub：Gitee Release 附件失败时，会再试 `raw/vX.Y.Z/server.zip`、GitHub Release，以及 GitHub 仓库里的同版本 `server.zip`。不必再手动改 `--update_source`。

如果当前还是 v4.1.0，请手动下载后覆盖本地 `server` 目录（保留 `config` 和虚拟环境）：

```text
https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/server.zip
https://gitee.com/guaguastandup/zotero-pdf2zh/raw/v4.1.1/server.zip
```

不要下载 `v4.1.1.zip` 源码包。

---

## server.zip 下载失败

### 问题描述

使用 wget 下载 server.zip 时下载失败。

### 原因

网络连接问题或 GitHub 访问受限。

### 解决方案

1. **手动下载**
   - 从 [Gitee Release](https://gitee.com/guaguastandup/zotero-pdf2zh/releases) 或 [GitHub Release](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/server.zip) 下载 `server.zip`
   - 不要使用 Gitee 源码归档 `repository/archive/*.zip`
   - 将下载的文件移动到 zotero-pdf2zh 文件夹
   - 手动解压：
     ```shell
     # macOS/Linux
     unzip server.zip
     # Windows
     # 右键解压或使用以下命令
     tar -xf server.zip
     ```

2. **使用镜像源**
   - 尝试使用 gitee 镜像源（如果可用）

3. **使用代理**
   - 如果网络受限，可以配置代理后重试

---

## bing/google 翻译报错或中止 🔥

### 问题描述

使用 bing/google 免费翻译服务时，翻译到一半就报错/卡住/中止。

### 原因

bing 和 google 的翻译服务都存在**限流**，当请求频率过高时会拒绝服务。

### 解决方案

1. **降低并发数**
   - 将插件设置中的并发数设置得非常低（建议 2 及以下）
   - 将 QPS 设置为 1 或更低

2. **更换翻译服务**
   - bing/google 的限流较为严重，不适合长期使用
   - 建议使用更加稳定的服务：
     - [siliconflowfree](/zh/guide/configuration.md#llm-api-配置) - 免费但可能漏翻译
     - [deepseek](/zh/guide/configuration.md#deepseek) - 翻译效果好，有缓存机制
     - 其他付费服务

::: tip 建议
为了获得更好的翻译体验和稳定性，建议配置自己的 API Key 使用付费服务或硅基流动免费服务。
:::
