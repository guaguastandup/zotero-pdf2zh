# 开发者指南

面向贡献者与维护者的仓库结构、开发环境与发布流程说明。使用类问题请看
[README](README.md) 与[文档站](https://zotero-pdf2zh.github.io/)。

## 仓库结构

| 位置 | 用途 |
| --- | --- |
| `plugin/` | Zotero 插件源码与插件测试 |
| `server/` | Python Server、引擎配置与运行时工具 |
| `server/tests/` | Server 单元测试（`python -m unittest discover -s server/tests`） |
| `tools/` | 维护者打包、发布和文档部署脚本（含 `tools/tests/`） |
| `docs/` | 文档站源文件（VitePress，中英双语） |
| `images/`、`i18n/` | README 图片与多语言版本 |
| `docker/`、`docker2/` | 两套 Docker 部署（含 `update.sh` / `update.ps1` 更新脚本） |
| `dist/` | 本地构建产物，Git 忽略该目录 |

旧自动化脚本保存在
[automation 归档分支](https://github.com/guaguastandup/zotero-pdf2zh/tree/archive/automation/automation)；
旧版插件与 Server 保存在
[2.4.3 归档分支](https://github.com/guaguastandup/zotero-pdf2zh/tree/archive/v2.4.3/2.4.3%20version)。

## 开发环境

### Server（Python 3.10+）

```bash
cd server
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python server.py --check_update False               # 默认 127.0.0.1:8890
```

翻译引擎环境（uv/conda 托管）不用手动建：首次翻译时 Server 自动创建，
或手动运行 `python update_packages.py --engine all`。

### 插件（Node 18+）

```bash
cd plugin
npm install        # 中国大陆用户可加 --registry=https://registry.npmmirror.com
npm run lint:check # prettier + eslint
npm test           # node --test
npm run build      # tsc --noEmit + 打包 XPI 到 build/
npm start          # 开发模式: 热重载 + 独立 Zotero 实例(见 plugin/.env)
```

推送前三件套必须全绿：`lint:check` + `npm test` + `npm run build`
（`tsc --noEmit` 是唯一能抓类型错误的环节）。

### 测试

```bash
python -m unittest discover -s server/tests -p 'test_*.py'   # 需 PYTHONPATH=server
python -m unittest discover -s tools/tests -p 'test_*.py'
cd plugin && npm test
```

Server 端改动原则上用一次性脚本验证（`server/tests` 以外的路径），
插件侧测试照常添加。

## 维护者入口

| 操作 | 命令 |
| --- | --- |
| 打包 server.zip（git 白名单，默认排除 tests） | `python tools/package_server.py --output dist/server.zip` |
| 发布（校验版本一致 + 打包 + 传 Release 资产） | `python tools/release.py` |
| 部署文档站 | `bash tools/deploy-docs.sh` |
| 更新翻译引擎环境 | `python update_packages.py --engine all` |

## CI 与发布流程

- `ci.yml`：push/PR 触发——Server 测试 + 安全/更新器不变量断言、插件
  测试/lint/build、发布产物布局模拟。
- `windows-env-ci.yml`：Windows 下的环境管理语义测试。
- `release.yml`：仅 `v*` tag 触发——校验 tag 与两处版本号一致 → 密钥扫描
  → 插件 lint/build → `tools/package_server.py` 白名单打包 → 上传 Release
  资产。

**发版步骤**：

1. 确认 `plugin/package.json` 的 `version` 与 `server/server.py` 的
   `__version__` 一致（release.yml 会拒绝不一致的 tag）；
2. 先让 Git 跟踪新增源码，再运行 `python tools/package_server.py --refresh-mirrors`。一并提交版本号、根目录的 `server.zip` 和 `docker.zip`。发版时会逐项校验内容和权限，避免备用下载与 Release 不一致。
3. 打 tag 并推送：`git tag v4.3.0 && git push origin v4.3.0`；
4. CI 通过后 GitHub Release 自动带上 XPI 与 server.zip；
5. 同步 Gitee 镜像、重跑 `tools/deploy-docs.sh`（README 版本号如有提及一并更新）。

## 分支惯例

- 功能/修复分支：`fix/...`、`feat/...`，走 PR 合入 main；
- `wip/...`：未完成工作的备份分支，**不参与发版**；
- `archive/...`：历史产物归档（automation、旧版本）；
- `dependabot/...`：依赖升级自动分支。

## 贡献约定

- 提交信息用 `fix:` / `feat:` / `docs:` / `chore:` 前缀，中文描述可；
- 改错误处理时保持"原始错误绝不能被藏"的原则：拦截/翻译层只附加提示，
  原文必须保留；
- 改引擎旗标（`table_runner` 策略类）时同步检查
  `table_runtime.prepare_table_runtime_command` 的旗标清单，避免旗标裸漏
  进引擎 CLI；
- 效果档位/参数名等跨端字段，改动时 grep 插件与 server 两端全部出现点
  （编辑器 XHTML、wenyiConfig、config_map、settings 校验、ftl 文案）。
