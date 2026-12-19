# Contributing Guide

Thank you for your interest in Zotero PDF2zh! We welcome contributions in all forms.

::: tip Contribution Types
You can participate in the project by:
- Reporting bugs
- Suggesting new features
- Submitting code improvements
- Improving documentation
- Helping other users solve problems
:::

---

## How to Report Bugs

Before submitting an issue, please search if the same problem already exists.

### Bug Report Template

```markdown
**Problem Description**
Briefly describe the issue you encountered

**Environment Information**
- Operating System:
- Zotero Version:
- Plugin Version:
- Python Version:
- Translation Service:

**Steps to Reproduce**
1.
2.
3.

**Expected Behavior**
Describe what you expected to happen

**Actual Behavior**
Describe what actually happened

**Log Information**
```
Paste relevant logs here
```

**Screenshots**
Add screenshots if necessary
```

---

## How to Submit Code

### Development Environment Setup

1. Fork this repository

2. Clone your fork:
```bash
git clone https://github.com/YOUR_USERNAME/zotero-pdf2zh.git
cd zotero-pdf2zh
```

3. Add upstream repository:
```bash
git remote add upstream https://github.com/guaguastandup/zotero-pdf2zh.git
```

4. Create a new branch:
```bash
git checkout -b feature/your-feature-name
```

### Code Style Guidelines

- Follow the existing code style of the project
- Add necessary comments
- Update relevant documentation
- Ensure code passes tests

### Offline Server tests

From the repository root, create a test environment without using the Server's
managed translation environments:

```bash
uv venv .venv-test --python 3.12
uv pip install --python .venv-test/bin/python -r server/requirements.txt
PYTHONPATH=server .venv-test/bin/python -m unittest discover -s server/tests
```

`test_wenyi_core_contract.py` additionally requires compatible `wenyi-cli` and
`wenyi-core` packages in this test environment; otherwise those tests are skipped.
Install `wenyi-cli` there, or install both packages from a Wenyi source checkout:

```bash
uv pip install --python .venv-test/bin/python -e /path/to/wenyi/packages/core -e /path/to/wenyi/packages/cli
PYTHONPATH=server .venv-test/bin/python -m unittest discover -s server/tests -p test_wenyi_core_contract.py
```

These contracts run the real CLI and Core with a FakeClient, an offline tokenizer,
synthetic PDFs and a loopback HTTP fixture. No BabelDOC, API key, paid service or
user documents are needed. They cover checkpoint reuse, port changes, missing
sessions, independent receipts and Core's cross-process locks. On Windows, use
`.venv-test\Scripts\python.exe` and set `PYTHONPATH=server` in the current shell.

### Submit a Pull Request

1. Push your branch:
```bash
git push origin feature/your-feature-name
```

2. Create a Pull Request on GitHub

3. Fill in the PR description template:
```markdown
**Type of Change**
- [ ] Bug fix
- [ ] New feature
- [ ] Code refactoring
- [ ] Documentation update

**Description of Changes**
Describe your changes

**Related Issues**
Closes #issue_number
```

---

## Documentation Contributions

Documentation is located in the `docs` directory and built with VitePress.

### Editing Documentation

1. Edit the corresponding Markdown file
2. Preview locally:
```bash
cd docs
npm run docs:dev
```
3. Commit your changes

---

## Community Code of Conduct

- Respect different viewpoints and experiences
- Use friendly and inclusive language
- Accept constructive criticism gracefully
- Focus on what is best for the community
- Show empathy towards other community members

---

## Get Help

- [Current QQ groups and joining instructions](https://github.com/guaguastandup/zotero-pdf2zh#community)
- 📖 Check [FAQ](/en/guide/faq/)
- 🐛 [Submit an Issue](https://github.com/guaguastandup/zotero-pdf2zh/issues)

---

## Roadmap & Issues

Active tasks, bug reports, and feature discussions are tracked in [GitHub Issues](https://github.com/guaguastandup/zotero-pdf2zh/issues). Please open an issue before working on large features to align with project direction.

---

## Active Contributor Rewards

This project partners with [Immersive Translate](https://immersivetranslate.com) to provide monthly Pro membership redemption codes for active contributors.

Details: [CONTRIBUTOR_REWARD.md](https://github.com/funstory-ai/BabelDOC/blob/main/docs/CONTRIBUTOR_REWARD.md)

---

## Acknowledgments

Thanks to all developers who have contributed to this project! Every PR, Issue, and comment makes this project better.

<a href="https://github.com/guaguastandup/zotero-pdf2zh/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=guaguastandup/zotero-pdf2zh" alt="Contributors"/>
</a>
