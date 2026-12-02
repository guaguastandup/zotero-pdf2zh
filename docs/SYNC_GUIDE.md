# 文档同步指南

## 仓库结构

- **源仓库**: `zotero-pdf2zh/docs` - 文档源文件
- **部署仓库**: `zotero-pdf2zh.github.io` - GitHub Pages 托管
  - `source` 分支: 存放源文件
  - `main` 分支: 存放构建后的静态文件

## 同步步骤

只同步对外说明时，复制改动的页面、资源及侧栏配置即可。先在部署仓库运行 `git status` 核对已有修改。下面的整目录示例保留部署仓库自己的工作流；推送 `source` 会触发线上发布。

### 方法一：手动执行命令

```bash
# 1. 同步源文件到 github.io 仓库
rsync -av \
  --exclude='.github' \
  --exclude='.git' \
  --exclude='node_modules' \
  --exclude='.vitepress/dist' \
  --exclude='.vitepress/cache' \
  --exclude='.DS_Store' \
  /Users/zhangxinyue/personal/code/-new-code-space-/Zotero/zo-dev/zotero-pdf2zh/docs/ \
  /Users/zhangxinyue/personal/code/-new-code-space-/Zotero/zo-dev/zotero-pdf2zh.github.io/

# 2. 检查同步后的差异，准备发布时再提交并推送
cd /Users/zhangxinyue/personal/code/-new-code-space-/Zotero/zo-dev/zotero-pdf2zh.github.io
git add .
git commit -m "Update docs"
git push origin source
```

### 方法二：创建同步脚本

在 `zotero-pdf2zh` 根目录创建 `sync-docs.sh`：

```bash
#!/bin/bash
set -e

DOCS_SRC="/Users/zhangxinyue/personal/code/-new-code-space-/Zotero/zo-dev/zotero-pdf2zh/docs"
DOCS_DEST="/Users/zhangxinyue/personal/code/-new-code-space-/Zotero/zo-dev/zotero-pdf2zh.github.io"

echo "Syncing docs..."
rsync -av \
  --exclude='.github' \
  --exclude='.git' \
  --exclude='node_modules' \
  --exclude='.vitepress/dist' \
  --exclude='.vitepress/cache' \
  --exclude='.DS_Store' \
  "$DOCS_SRC/" "$DOCS_DEST/"

echo "Committing and pushing..."
cd "$DOCS_DEST"
git add .
git commit -m "Update docs" || echo "No changes to commit"
git push origin source

echo "Done! Check https://github.com/zotero-pdf2zh/zotero-pdf2zh.github.io/actions for build status."
```

然后执行：
```bash
chmod +x sync-docs.sh
./sync-docs.sh
```

## 查看部署状态

- Actions: https://github.com/zotero-pdf2zh/zotero-pdf2zh.github.io/actions
- 网站: https://zotero-pdf2zh.github.io/

## 本地预览

```bash
cd /Users/zhangxinyue/personal/code/-new-code-space-/Zotero/zo-dev/zotero-pdf2zh/docs
pnpm install
pnpm docs:dev
```
