# 环境配置问题

关于 DLL 错误、路径配置、Python 版本等问题。

---

## 动态链接库(DLL)初始化例程失败 🔥

### 问题描述

出现错误："动态链接库(DLL)初始化例程失败"，或英文错误 "DLL initialization routine failed"。

### 原因

缺少必要的 Visual C++ 运行库，或 onnx 版本与系统不兼容。

### 解决方案

### 方案 1：降级 onnx 版本

仅当旧环境的报错明确指向 onnx 时，再参考下列历史方案。先确认报错来自哪个引擎，并记录当前包版本。

**pdf2zh 对应的虚拟环境名为 `zotero-pdf2zh-venv`**

**pdf2zh_next 对应的虚拟环境名为 `zotero-pdf2zh-next-venv`**

#### 使用 conda

```shell
# 进入虚拟环境
conda activate zotero-pdf2zh-next-venv

# 降级 onnx
pip install onnx==1.16.1
```

#### 使用 uv

**macOS/Linux:**
```shell
# 进入虚拟环境
source ./zotero-pdf2zh-next-venv/bin/activate

# 降级 onnx
pip install onnx==1.16.1
```

**Windows:**
```shell
# 进入虚拟环境
.\zotero-pdf2zh-next-venv\Scripts\activate

# 降级 onnx
pip install onnx==1.16.1
```

::: tip 不会操作？
如果您依然不会操作，可以把这段内容发送给 AI，并告诉它您正在使用 uv 还是 conda 进行虚拟环境管理。
:::

### 方案 2：安装 Visual C++ 运行库

若 Windows 在加载 ONNX Runtime 时报告 `0xC0000005`，先查看本次自检的故障模块。如果指向系统目录中的 `MSVCP140.dll`，请按 **Python 的架构** 选择一个微软 Visual C++ v14 安装程序，更新或修复运行库。

- [x64（常用）](https://aka.ms/vc14/vc_redist.x64.exe)
- [ARM64](https://aka.ms/vc14/vc_redist.arm64.exe)
- [x86（32 位 Python）](https://aka.ms/vc14/vc_redist.x86.exe)

按安装程序提示重启后，重新启动 Server。版面分析自检通过即可使用，无需处理以前的崩溃记录。若仍失败，或故障模块来自 Python 包目录，请保留本次日志中 `[layout]` 的检查阶段、模块和版本。

### 方案 3：macOS 旧版本系统

Windows DLL 的处理方法只适用于 Windows。macOS 用户请先确认具体报错和正在使用的解释器；当前项目使用 Python 3.12。

### 方案 4：其他方法

群友贡献的解决方案：

![onnx 解决方案](https://raw.githubusercontent.com/guaguastandup/zotero-pdf2zh/main/images/onnx-solution.png)

---

## Python 版本不兼容

### 问题描述

提示 Python 版本不兼容或某些功能无法正常工作。

### 原因

项目的测试基线使用 Python 3.12，使用其他版本可能导致兼容性问题。

### 解决方案

1. **检查当前 Python 版本**
   ```shell
   python --version
   # 或
   python3 --version
   ```

2. **安装 Python 3.12**
   - 前往 [Python 官网](https://www.python.org/downloads/)
   - 下载并安装 Python 3.12 版本

3. **macOS 旧版本系统**
   - 先检查所装 Python 3.12 和依赖是否支持当前 macOS 版本
   - 在创建虚拟环境时指定 Python 版本

4. **使用虚拟环境指定版本**
   ```shell
   # conda
   conda create -n zotero-pdf2zh-next-venv python=3.12

   # uv
   uv venv --python 3.12
   ```

---

## 插件与 Zotero 版本不兼容

### 问题描述

插件安装后无法正常工作或 Zotero 提示不兼容。

### 原因

插件版本与 Zotero 版本不匹配。

### 解决方案

1. **确认 Zotero 版本**
   - 插件支持 Zotero 7 至 11
   - 请从 [最新 Release](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest) 安装 XPI
   - Zotero 8 适配由 @[Aphcity](https://github.com/Aphcity) 完成

2. **下载正确的插件版本**
   - 最新版本：[最新版本](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/zotero-pdf-2-zh.xpi)
   - 旧版本 v2.4.3 / v3.0.x 可能存在兼容性问题

3. **在 Zotero 中检查更新**
   - 打开「工具 → 插件」
   - 点击"检查更新"按钮

---

## 路径包含中文或特殊字符

### 问题描述

安装或运行时出现与路径相关的错误。

### 原因

项目路径包含中文、空格或特殊字符，可能导致 Python 或其他工具无法正确识别路径。

### 解决方案

1. **避免使用中文路径**
   - 建议将项目放在纯英文路径下
   - 例如：`C:\Users\Username\zotero-pdf2zh` 而不是 `C:\Users\用户名\我的文件\zotero-pdf2zh`

2. **避免使用空格**
   - 路径中尽量不要包含空格
   - 如果必须包含空格，请用引号包裹路径

3. **重新创建项目**
   ```shell
   # 在英文路径下重新创建
   cd C:\Users\Username\
   mkdir zotero-pdf2zh && cd zotero-pdf2zh
   # 然后按照安装指南继续
   ```

---

## 权限问题

### 问题描述

安装或运行时提示权限不足（Permission denied）。

### 原因

1. 安装目录、缓存目录或输出目录对运行 Server 的账号只读
2. 文件或文件夹权限设置不当
3. macOS/Linux 需要执行权限

### 解决方案

### Windows

1. 根据报错路径确认是 Server 目录、翻译输出还是用户缓存。用日常运行 Server 的账号检查该目录的写权限和所在盘的可用空间。
2. 受保护目录无法写入时，选择当前用户可写的固定文件夹。迁移已有安装前保留配置和译文，并核对启动图标的目标、工作目录。仅在组织管理的目录确需授权时联系管理员。

### macOS/Linux

在完整解压的 `server/` 目录中打开终端，按系统为启动入口添加执行权限。

```shell
# macOS
chmod +x ./Start-Server-macOS.command

# Linux 桌面
chmod +x ./Start-Server-Linux.desktop
```

如果 Linux 文件管理器仍不允许启动，可在该目录运行 `sh ./Start-Server-macOS.command`。如果报错指向依赖安装或缓存目录，请检查当前用户的写权限，按[安装指南](../installation.md)使用托管环境。

---

## 镜像源配置问题

### 问题描述

使用国内镜像源时安装失败或速度很慢。

### 原因

1. 镜像源地址配置错误
2. 镜像源暂时不可用
3. 网络连接问题

### 解决方案

1. **先区分下载阶段**
   - 双击 `Start-Server` 后，如果 Server 依赖安装失败，启动器会依次尝试清华、中科大和官方 PyPI 源。
   - Server 已启动、安装翻译引擎时，默认会自动选择可用的依赖源。若要关闭引擎安装镜像，请在已安装 Server 依赖的 Python 环境中运行：
     ```shell
     python server.py --enable_mirror=False
     ```

2. **切换镜像源**
   ```shell
   # 使用清华镜像
   python server.py --mirror_source="https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple/"

   # 使用阿里云镜像
   python server.py --mirror_source="https://mirrors.aliyun.com/pypi/simple/"
   ```

3. **检查资源下载**

   如果日志显示 BabelDOC 正在下载字体或模型，切换 PyPI 镜像不会改变资源下载地址。请参考[网络问题](./network.md)。
