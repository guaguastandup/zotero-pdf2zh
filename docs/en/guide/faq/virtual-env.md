# Virtual Environment

::: tip Coming Soon
English documentation is under construction. Please switch to Chinese for complete documentation: [虚拟环境问题](/zh/guide/faq/virtual-env).
:::

::: warning Windows Conda (v4.1.1)
Upgrade, then run `python update_packages.py --env-tool conda`. This release installs into the canonical Conda environment and uses `conda run` to locate Python. It no longer creates staging or backup environments.
:::

## Can I skip virtual environment management?

If you only use one engine (pdf2zh_next or pdf2zh) and have Python 3.12 globally, you can skip virtual environment management:

```shell
# Current main baseline for pdf2zh_next, in the Python environment used for the Server
python -m pip install -r requirements.txt pdf2zh_next==2.10.2 BabelDOC==0.7.1 PyMuPDF==1.28.2 "bitstring>=4.3.0,<5"
python server.py --enable_venv=False
```

The legacy pdf2zh engine needs a different PyMuPDF version. Use a separate [managed environment](../installation.md) for it.
