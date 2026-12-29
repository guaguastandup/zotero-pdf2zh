# Asking Questions

## How to Ask Effectively

Before asking, please:

1. **Read documentation** - Check FAQ and terminal error messages
2. **Search existing issues** - Ensure it's not a known problem
3. **Provide information**:
   - Relevant log lines for this task after removing credentials, filenames and personal paths
   - A settings screenshot with keys and private information hidden
   - Error popup screenshot
   - Description of attempted solutions

## Get Help

- [Current QQ groups and joining instructions](https://github.com/guaguastandup/zotero-pdf2zh#community)
- **GitHub Issues**: [Submit Issue](https://github.com/guaguastandup/zotero-pdf2zh/issues)

### 4.2.0: task diagnostics

Select **Copy task log** in the Zotero error dialog or beside a task or history entry. The plugin and dashboard read the matching job from `server/logs/server.log` and its rotated files, including repeated retries and tracebacks. A missing start is marked as partial. Older Servers may provide only an excerpt. Check for secrets, filenames, paths and document content before sharing.
