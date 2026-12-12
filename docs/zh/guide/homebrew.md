# Homebrew 部署

macOS 和 Linux 用户可以通过[社区维护的 Homebrew 包](https://github.com/NightWatcher314/zotero-pdf2zh-server)安装 Server。Zotero 插件仍需单独安装。社区包的更新进度可能与本项目不同，如果要使用 Wenyi 或新版 BabelDOC 选项，请先核对 [Formula 版本](https://github.com/NightWatcher314/homebrew-formula)。需要同一发行版的插件和 Server 时，见[安装指南](./installation.md)。

## 安装与首次启动

先安装 [Homebrew](https://brew.sh/)，然后按社区维护者为原版 Zotero PDF2zh 提供的方式安装。

```sh
brew --version
brew tap NightWatcher314/formula
brew info zotero-pdf2zh
brew install zotero-pdf2zh
zotero-pdf2zh --port 47700
```

首次启动请保持终端打开，等待依赖和资源准备。这里指定的端口是 **47700**。在 Zotero 的 PDF2zh 设置中手动填写 `http://127.0.0.1:47700`，点击「检查连接」。如果使用了其他端口，以终端输出的监听地址为准。访问该地址下的 `/health` 核对实际运行版本，然后[选择翻译服务](./configuration.md)，用一页 PDF 试译。

## 后台运行

macOS 用户等翻译任务结束后，按 Ctrl+C 停止前台进程，再启动后台服务并重新核对地址。下列命令依次用于启动、查看服务状态和读取最近 50 行日志。

```sh
brew services start zotero-pdf2zh
brew services list
tail -n 50 "$(brew --prefix)/var/log/zotero-pdf2zh.log"
```

Linux 用户如需后台运行，可使用 systemd 等系统服务管理工具。若遇到端口冲突，先检查是否已经启动过同一个 Server。启动或依赖准备失败时，请对照后台日志和前台运行的第一条具体错误。

## 更新与卸载

先等待任务完成，备份需要保留的配置和译文。使用 macOS 后台服务时先运行 `brew services stop zotero-pdf2zh`。

- **更新**时运行 `brew upgrade zotero-pdf2zh`，重启服务并核对版本与连接。
- **卸载**时运行 `brew uninstall zotero-pdf2zh`。

反馈安装包问题时，可将 `brew info zotero-pdf2zh` 的输出和已脱敏的相关日志提交给[社区维护者](https://github.com/NightWatcher314/zotero-pdf2zh-server/issues)。
