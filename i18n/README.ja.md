<div align="center">

![Zotero PDF2zh](../favicon@0.5x.svg)

<h2 id="title">Zotero PDF2zh</h2>

[![zotero target version](https://img.shields.io/badge/Zotero-7--11-blue?style=flat-square&logo=zotero&logoColor=CC2936)](https://www.zotero.org/download/)
[![Using Zotero Plugin Template](https://img.shields.io/badge/Using-Zotero%20Plugin%20Template-blue?style=flat-square&logo=github)](https://github.com/windingwind/zotero-plugin-template)
![Downloads release](https://img.shields.io/github/downloads/guaguastandup/zotero-pdf2zh/total?color=yellow)
[![License](https://img.shields.io/github/license/guaguastandup/zotero-pdf2zh)](https://github.com/guaguastandup/zotero-pdf2zh/blob/main/LICENSE)

Zoteroで[PDF2zh](https://github.com/Byaidu/PDFMathTranslate)と[PDF2zh_next](https://github.com/PDFMathTranslate/PDFMathTranslate-next)を使用してPDF翻訳を行う

バージョン v4.3.0 | [旧バージョン v2.4.3](https://github.com/guaguastandup/zotero-pdf2zh/tree/archive/v2.4.3/2.4.3%20version)

**📝 利用可能な言語:** [English](README.en.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Italiano](README.it.md) | [Français](README.fr.md)

> **注意:** この翻訳はAIによって生成されたものであり、不正確な情報が含まれている可能性があります。最も正確な情報については、[元の中国語版](../README.md)を参照してください。

</div>

> 4.3.0 は Python 3.12 の `pdf2zh_next 2.10.2 + BabelDOC 0.8.2` に対応します。4.2.0 では BabelDOC 0.7.1 を使用します。付属の Start-Server と管理環境の更新機能をご利用ください。起動後にバックグラウンドでリソースを検証し、不足・破損したファイルだけを取得します。翻訳 API は呼び出しません。[互換性の詳細（英語）](../docs/en/guide/babeldoc-0.8.2.md)。

# プラグインの使用方法

このガイドでは、Zotero PDF2zhプラグインのインストールと設定について説明します。

❓ ヘルプが必要ですか？

- FAQへ移動: [よくある質問](#よくある質問faq)
- [GitHub Issuesで質問する](https://github.com/guaguastandup/zotero-pdf2zh/issues)
- [現在のQQグループ](../README.md#community)

# インストールガイド

**Agent に送るメッセージ**

> <https://zotero-pdf2zh.github.io/en/guide/agent-install.html> に沿って Zotero PDF2zh の設定を手伝ってください。既存の環境を確認し、OS に合う付属の Start-Server で起動して Zotero の接続先を確認してください。翻訳サービスを一緒に選び、必要な API キーは私が入力します。私が 1 ページの翻訳を開始するのを待ち、初回ダウンロードの進捗と翻訳後の添付ファイルを一緒に確認してください。

## ステップ 1. プラグインをインストールして Server を展開する

1. [Zotero 7～11](https://www.zotero.org/download/) をインストールし、同じリリースの [プラグイン](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/zotero-pdf-2-zh.xpi) と [server.zip](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/server.zip) をダウンロードします。
2. Zoteroで「ツール→プラグイン」を開き、xpiファイルをドラッグしてインストールします。必要に応じてZoteroを再起動してください。
3. 書き込み可能なフォルダーに**アーカイブ全体**を展開し、`server.py` と `requirements.txt` が両方あるフォルダーを開きます。

## ステップ 2. ローカル Server を起動する

OS に合うファイルをダブルクリックします。ランチャーが uv、Python 3.12、Server の依存パッケージを準備するので、事前に Python や Conda をインストールする必要はありません。

- **Windows** → `Start-Server-Windows.cmd`
- **macOS** → `Start-Server-macOS.command`
- **Linux** → `Start-Server-Linux.desktop`

Linux で確認が表示された場合は起動を許可します。翻訳中はターミナルを開いたままにしてください。デスクトップから使う場合は元のファイルを移動せず、ショートカットを作成します。

パッケージのインストールに失敗すると、別の PyPI ミラーで再試行します。BabelDOC のフォントやモデルは別途ダウンロードされます。

<details>
<summary>上級者向けの手動起動（uv または Conda）</summary>

環境を自分で管理する場合は、展開したフォルダーで以下のどちらかを実行します。ランチャーを使う場合は次へ進んでください。

**[uv](https://docs.astral.sh/uv/)**

```shell
uv run --no-project --python 3.12 --with-requirements requirements.txt server.py
```

**[Conda](https://www.anaconda.com/docs/getting-started/miniconda/install)**

```shell
conda create -n zotero-pdf2zh-server python=3.12 -y
conda activate zotero-pdf2zh-server
python -m pip install -r requirements.txt
python server.py --env_tool=conda
```

### デフォルト設定

**`python server.py`で起動時のデフォルトオプション：**
- 仮想環境管理：有効
- 環境ツール：自動検出（uv/conda）
- Pythonバージョン：3.12
- 自動インストール依存関係：有効
- 自動更新チェック：有効
- 更新ソース：gitee
- ポート番号：8890
- ミラーソース：中科大

### よく使うコマンドラインパラメータ

| パラメータ | 説明 | 使用方法 |
|-----------|-------------|----------|
| 基本起動 | デフォルト設定 | `python server.py` |
| `--port` | ポート番号を変更 | `python server.py --port=9999` |
| `--check_update` | 自動更新チェック | `python server.py --check_update=False` |
| `--update_source` | 更新ソース選択 | `python server.py --update_source="github"` |
| `--enable_mirror` | ミラー加速 | `python server.py --enable_mirror=False` |
| `--mirror_source` | カスタムミラーソース | `python server.py --mirror_source="URL"` |
| `--enable_winexe` | Windows exeモード | `python server.py --enable_winexe=True --winexe_path="PATH"` |

> [!TIP]
> - update_source の選択肢：`github` / `gitee`（デフォルト）
> - mirror_source デフォルト：中科大ミラー

### 注意事項

- uv方式を使用する場合、インストール後にserverフォルダを移動したり名前を変更したりしないでください（仮想環境パスに影響します）。
- conda方式を使用する場合、仮想環境はcondaのenvsディレクトリに保存されるため、serverフォルダを安全に移動できます。
- 起動時の更新チェックが失敗した場合は、ネットワーク状況に応じて更新ソースを切り替えてください：`python server.py --update_source="gitee"` または `python server.py --update_source="github"`

</details>

## ステップ 3. 接続を確認して PDF を翻訳する

Zotero → 設定 → PDF2zh で、Server が表示するアドレス（通常は `http://127.0.0.1:8890`）への接続をテストして、翻訳元と翻訳先の言語を選びます。

まずは `pdf2zh_next` と API キー不要の `siliconflowfree` で試せます。他のサービスでキーが必要な場合は、LLM API 設定で追加して有効化します。短い PDF を右クリックし、**PDF2zh → PDF を翻訳**を選択して、同じ項目に添付された訳文を開きます。

[プラグイン設定一覧（英語）](https://zotero-pdf2zh.github.io/en/guide/settings-reference.html)

## 翻訳エンジンとサービス

オプションの [Wenyi](../docs/en/guide/wenyi.md) は DeepSeek を使います。追加処理を有効にすると時間と費用が増えるため、まず数ページでお試しください。

**翻訳エンジンの比較**

| 特徴 | PDF2ZH (旧版) | PDF2ZH Next (新版) |
|------|---------------|-------------------|
| **メンテナンス状態** | ❌ メンテナンス終了 | ✅ 継続的に更新中 |
| **翻訳速度** | ⚡ 高速 | やや遅い |
| **カスタムフォント** | ✅ カスタムフォント対応 | ❌ 非対応 |
| **設定ファイル** | `config.json` | `config.toml` |
| **デュアルレイアウト** | 基本的なデュアルレイアウトのみ | 左右/上下の複数モード対応 |
| **用語集機能** | ❌ 非対応 | 自動抽出と独自 CSV の読み込み |
| **表翻訳** | ❌ 非対応 | ✅ 表内テキスト翻訳対応 |
| **OCR互換性** | ❌ 非対応 | ✅ OCR互換モード・自動OCR対応 |
| **透かし削除** | ❌ 非対応 | BabelDOC 0.7 以降は既定で透かしが付きません。 |
| **対応サービス** | 比較的少ない | より多くのサービス対応（無料 siliconflowfree 含む） |
| **上流プロジェクト** | [Byaidu/PDFMathTranslate](https://github.com/Byaidu/PDFMathTranslate) | [PDFMathTranslate-next](https://github.com/PDFMathTranslate/PDFMathTranslate-next) |

> [!TIP]
> カスタムフォントが必要であったり、最高速度を求める場合を除き、**PDF2ZH Next** エンジンの使用をお勧めします。

- サービスプロバイダーに基づいて**qps**と**poolsize**を設定
- pdf2zhエンジンのカスタムフォント

**翻訳サービス**

| サービスタイプ | サービス名 | 説明 |
|--------------|--------------|-------------|
| 無料・設定不要 | siliconflowfree | pdf2zh_next |
| 無料・設定不要 | bing/google | 公式機械翻訳 |
| OpenAI 互換サービス | `openailiked` | サービス提供元のキーとベース URL を使います。 |
| API キーが必要 | `silicon` | SiliconFlow |
| 高品質 | deepseek | 翻訳品質が良い、キャッシュメカニズムあり |
| 高品質 | aliyunDashScope | 良い結果、新規ユーザーボーナス |

## 翻訳オプション

Zoteroでエントリ/PDFを右クリックし、PDF2zh翻訳オプションを選択します。

オプション:
- **PDF翻訳**: 翻訳されたPDFを生成
- **PDFクロップ**: モバイル閲覧用にクロップして結合
- **PDF比較**: 元のテキストと翻訳を並べて表示
- **クロップ比較**: デュアルカラムPDF用

## アップデート

[リリースページ](https://github.com/guaguastandup/zotero-pdf2zh/releases) でプラグインと Server を一緒に更新します。管理対象のエンジンのパッケージのみ更新する場合は、展開先で Server と同じ Python を使います。

```shell
python update_packages.py
```

# よくある質問（FAQ）

### 仮想環境について

**Q: uv/condaのインストールに失敗しました。仮想環境をスキップできますか？**

選択した Python 環境に Server とエンジンの依存パッケージをすべて導入済みの場合に限ります。Python 単体では動作しません。

```shell
python server.py --enable_venv=False
```

### ネットワークについて

**Q: リソースの取得時にネットワークエラーが発生しました？**

Server に表示されたアドレスを確認してください。複数の Server が起動中なら、接続したい URL を Zotero に入力してテストします。リモートの場合はアドレスを手動で指定します。

**Q: 翻訳が特定の場所で止まってしまいます？**

A: Server のウィンドウは開いたままにしてください。4.3.0 では、管理モードで起動するとバックグラウンドでリソースを確認します。4.2.0 では初回翻訳時に準備が始まる場合があります。Windows でダウンロードに何度も失敗する場合は、翻訳エンジンと BabelDOC のバージョンに合う `with-assets` パッケージをお試しください。アカウントとキャッシュフォルダーは同じものを使用してください。

### 環境について

**Q: DLL初期ルーチンが失敗しました？**

A:
- エラーに出た DLL と Python のアーキテクチャを確認し、[環境ガイド](https://zotero-pdf2zh.github.io/en/guide/faq/environment.html)を参照してください。

### リモートサービスについて

**Q: API設定なしで使用できますか？**

A: siliconflowfreeやbing/googleなどの無料サービスのみがAPIなしで動作します。

**Q: トークンの消費が多すぎます？**

実際の使用量はサービスの管理画面で確認してください。用語抽出や再試行で消費量が増えることがあります。

### プラグイン機能について

**Q: スキャン済みPDFが検出されました、翻訳に失敗しました？**

A: プラグインはOCRを提供しません。スキャン済みPDFは他のツールでOCR処理を行ってください。

### 質問について

**Q: 効果的にトラブルシューティングするには？**

[GitHub Issues](https://github.com/guaguastandup/zotero-pdf2zh/issues) にプラグインと Server のバージョン、エンジン、サービス、操作手順、エラーを記載してください。ログやスクリーンショットを共有する前に、API キー、トークン、個人のパス、文書内容を伏せてください。

# 謝辞

- @Byaidu [PDF2zh](https://github.com/Byaidu/PDFMathTranslate)
- @awwaawwa [PDF2zh_next](https://github.com/PDFMathTranslate/PDFMathTranslate-next)
- @windingwind [zotero-plugin-template](https://github.com/windingwind/zotero-plugin-template)
- [Immersive Translate](https://immersivetranslate.com) Proメンバーシップの提供

# コントリビューター

すべてのコントリビューターに感謝します！

<a href="https://github.com/guaguastandup/zotero-pdf2zh/graphs/contributors"> <img src="https://contrib.rocks/image?repo=guaguastandup/zotero-pdf2zh" /></a>

# サポート方法

💐 無料のオープンソースプラグイン、あなたのサポートが開発の原動力です！

- ☕️ [Buy me a coffee (WeChat/Alipay)](https://github.com/guaguastandup/guaguastandup)
- 🐳 [Afdian](https://afdian.com/a/guaguastandup)
- 🤖 [SiliconFlow招待リンク](https://cloud.siliconflow.cn/i/WLYnNanQ)

# Star History

[![Star History Chart](https://api.star-history.com/svg?repos=guaguastandup/zotero-pdf2zh&type=Date)](https://www.star-history.com/#guaguastandup/zotero-pdf2zh&Date)
