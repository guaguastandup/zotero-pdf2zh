# 网络问题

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
   - 版本号应该是 4.1.x，而不是旧版本 3.0.x 或 2.4.3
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

pdf2zh_next 在首次启动时，需要远程下载字体和模型文件，这个过程比较慢。下载的文件包括：
- BabelDOC 资源文件
- 字体文件
- OCR 模型（如果使用）

### 解决方案

1. **用预热模式，继续等待下载**
   - 首次下载可能需要 10-30 分钟，取决于网络速度
   - 请保持耐心等待，不要关闭终端

2. **Windows 手动下载资源文件**
   - 访问 [pdf2zh_next 最新 release](https://github.com/PDFMathTranslate/PDFMathTranslate-next/releases)
   - 下载其中的 exe 包，选择与当前引擎及 BabelDOC 版本匹配的 Windows `with-assets` 包
   - 如果由于网络问题无法下载，请加入 QQ 群下载群文件
   - 解压后打开其中的 pdf2zh.exe
   - 浏览器会自动打开 GUI 页面（`http://127.0.0.1:7860/`）
   - 在 GUI 中翻译一篇文章后退出
   - 回到 Zotero 插件重新翻译

3. **检查网络连接**
   - 确保网络连接正常
   - 如果在国内，可能需要使用镜像源

---

## 预热步骤卡住

### 问题描述

使用 `--warmup` 参数时，卡在 warmup 步骤不动。

### 原因

与"翻译卡在某个地方不动"相同，是因为需要下载 babeldoc 的资源文件。

### 解决方案

见上方"翻译卡在某个地方不动"的解决方案。

---

## 第一次翻译时进度条一直卡在某一处

### 问题描述

没使用预热方法，在 pdf2zh_next 的第一次翻译时，进度条一直卡在某一处（如 10/100），或出现 "assets download failed" 的问题。

### 原因

pdf2zh_next 首次翻译需要下载字体和模型文件。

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
