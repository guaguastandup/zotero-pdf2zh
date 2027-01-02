pref-title = Zotero PDF2zh
pref-help = { $name } バージョン { $version } { $time }

pref-config = Zotero PDF2zh 設定
pref-config-basic = PDF2zh 翻訳設定
pref-serverip = サーバーのアドレス
pref-engine = 翻訳エンジン
pref-engine-wenyi-note = Wenyi は DeepSeek を使う実験的なエンジンです。追加の処理は必要な場合のみ有効にしてください。長い文書では時間とトークンの消費が増えます。
pref-wenyi-pipeline-title = Wenyi の翻訳工程
pref-wenyi-service = 翻訳サービス（現在は DeepSeek のみ）
pref-wenyi-prompt-genre = 文体
pref-wenyi-prompt-genre-academic =
    .label = 学術
pref-wenyi-prompt-genre-literary =
    .label = 文学
pref-wenyi-book-understanding = 文書全体の事前分析
pref-wenyi-translation-mode = 3 つの訳案を統合
pref-wenyi-polish = 訳文を推敲
pref-wenyi-review = 文書全体を校閲
pref-wenyi-annotation-alignment = 注釈とリンクの位置を調整
pref-wenyi-bilingual-order = 対訳の順序（左から右）
pref-wenyi-target-first =
    .label = 訳文を先に表示
pref-wenyi-source-first =
    .label = 原文を先に表示
pref-service = 翻訳サービス
pref-threadNum = 翻訳スレッド数
pref-qps = 1 秒あたりの最大リクエスト数（QPS）
pref-poolSize = 最大並列数（0 で QPS に合わせる）
pref-attachment-naming = 添付ファイルのタイトル
pref-rename = 翻訳後に添付ファイルのタイトルを変更
pref-rename-style = タイトル形式
pref-rename-style-short =
    .label = 短縮タイトル - サービス - 種類
pref-rename-style-short-or-prefix =
    .label = 短縮タイトル優先 - サービス - 種類
pref-rename-style-prefix =
    .label = タイトル冒頭 - 年 - サービス - 種類
pref-rename-style-full =
    .label = 完全なタイトル - サービス - 種類
pref-rename-style-custom =
    .label = カスタムテンプレート
pref-rename-example-shortTitle = 例　LLM Survey-siliconflowfree-mono
pref-rename-example-shortTitleOrPrefix = 短縮タイトルがない場合は上記の語数を使用します。例　{ $prefix }-siliconflowfree-mono
pref-rename-example-titlePrefix = 例　{ $prefix }-2024-siliconflowfree-mono
pref-rename-example-fullTitle = 例　Attention Is All You Need-siliconflowfree-mono
pref-rename-example-custom = テンプレート例　{ $example }
pref-rename-prefix-length = 先頭の語数
pref-rename-template = タイトルのテンプレート
pref-showProgress = Zotero に翻訳の進捗を表示
pref-skipLastPages = 末尾から除外するページ数

pref-sourceLang = 原文の言語
pref-targetLang = 翻訳先の言語

# pdf1x
pref-babeldoc = BabelDOC を有効化（実験的）
pref-skipSubsetFonts = フォントのサブセット化を省略（表示が乱れる場合に使用。ファイルサイズが増加）
pref-fontFile = フォントファイルを選択
pref-clear =
    .label = クリア

# pdf2x
pref-ocr = OCR 互換モードを強制（非推奨）
pref-autoOcr = OCR 互換モードを自動で有効化
pref-transFirst = 対訳では訳文を先に表示（左右表示では左側）
pref-next-output = レイアウトと出力ファイル
pref-prefer-omni-paper = LaTeX ソースのある arXiv 論文では OmniPaper を優先
pref-next-content = 表、数式、参考文献
pref-next-glossary = 用語集
pref-next-scans = スキャン文書と OCR
pref-next-advanced = 互換性とキャッシュ
pref-noWatermark = 透かしなしで出力（旧エンジン用）
pref-fontFamily = フォント
pref-dualMode = 対訳の表示形式
pref-pdf1x-config-title = pdf2zh 1.x 設定
pref-pdf2x-config-title = pdf2zh 2.x 設定
pref-dualMode-lr =
    .label = 左右に並べる
pref-dualMode-tb =
    .label = 原文と訳文を交互に表示
pref-saveGlossary = 自動抽出した用語集を保存
pref-disableGlossary = 用語の自動抽出を無効化
pref-glossary-auto-help = 用語の自動抽出は初期設定でオフです。読み込んだ CSV 用語集はそのまま使えます。チェックを外すと自動抽出が有効になり、API の使用量や料金が増える場合があります。

pref-glossary-file-choose = CSV を選択
pref-glossary-file-template = テンプレート
pref-glossary-file-clear = 削除
pref-glossary-file-help = テンプレートに用語を入力し、CSV を選択してください。用語は設定に保存されます。ファイルを編集した場合は再度読み込んでください。
pref-noDual = 対訳 PDF（Dual）を作成しない
pref-noMono = 訳文のみの PDF（Mono）を作成しない
pref-skipClean = クリーンアップを省略（互換性向上）
pref-disableRichTextTranslate = 書式付きテキストの翻訳を無効化
pref-enhanceCompatibility = 互換性を高める（クリーンアップと書式付き翻訳を無効化。訳文が先になる場合あり）
pref-translateTableText = 表の文字を翻訳（実験的）
pref-skipReferences = 参考文献一覧は翻訳しない（実験的。本文中の引用は除く）
pref-prettierTables = 表のレイアウトを調整
pref-onlyIncludeTranslatedPage = 対象のページを指定した場合は翻訳したページだけを残す

pref-gen = 標準の出力ファイル
pref-open = 生成後に開く
pref-mono = 訳文のみ（Mono）
pref-dual = 対訳（Dual）
pref-mono-cut = 訳文のみを 1 段組で出力（モバイル用）
pref-dual-cut = 対訳を 1 段組で出力（モバイル用）
pref-crop-compare = 左右対訳（縦に分割して結合）
pref-compare = 左右対訳（そのまま結合）

pref-llmapi-services = 翻訳サービスの設定
pref-llmapi-add = 追加
pref-llmapi-remove = 削除
pref-llmapi-edit = 編集
pref-llmapi-activate = 有効化
pref-llmapi-totop = 先頭へ
pref-check-connection = 接続テスト
pref-open-web-dashboard = Web モニター
pref-ignoreCache = キャッシュを使わずに再翻訳（追加料金が発生する場合あり。初期設定はオフ）

pref-mathCompatibility = 数式の互換性を高める（実験的。根号、変数、分数線を改善）

pref-wenyi-book-understanding-description = 翻訳前にモデルを追加で呼び出すため、時間とトークンの消費が増えます。初期設定はオフです。
pref-wenyi-translation-mode-description = 複数の訳案を統合し、推敲も有効にします。時間とトークンの消費が大幅に増えます。初期設定はオフです。
pref-wenyi-polish-description = モデルを追加で呼び出して訳文を整えます。初期設定はオフです。
pref-wenyi-review-description = 全文を確認し、必要に応じて繰り返し修正します。長い文書では時間がかかります。初期設定はオフです。
pref-wenyi-annotation-alignment-description = 注釈とリンクの位置を合わせる工程を追加します。初期設定はオフです。

pref-rename-template-fields = { $title } タイトル · { $prefix } 冒頭 · { $short } 短縮タイトル · { $author } 著者 · { $year } 年 · { $service } サービス · { $type } 種類。{ $count } は先頭 5 語。

pref-configure-service = API 設定
pref-more-outputs = その他の出力設定
pref-request-settings = リクエストと処理の設定
pref-omni-service-config-hint = 選択したサービスの設定を確認し、有効にしてください。
pref-service-config-hint = サーバー側で設定していない場合は API キーを設定し、有効にしてください。
pref-dual-input-hint = 右のリストから選ぶか、左の欄に言語コードや独自のサービス名を入力します。
pref-next-output-advanced = 出力の詳細設定（通常は変更不要）
pref-llmapi-title = LLM API 設定
pref-llmapi-desc = ここで翻訳サービスの API キーを設定します。行をダブルクリックして編集し、有効にすると上のメニューで使用できます。
pref-notice-title = ご注意
pref-notice-server = 🌷 翻訳前にサーバーを起動し、翻訳中はターミナルを閉じないでください。プラグインとサーバーは一緒に更新してください。
pref-notice-github-label = 🌷 GitHub
pref-notice-gitee-label = 🌷 Gitee
pref-notice-docs-label = 🌷 ドキュメント
pref-notice-free = 🌷 このプラグインは無料のオープンソースです。コミュニティへのリンクはプロジェクトページにあります。

pref-ocrConflict = 強制 OCR 中は表の最適化と数式互換を一時停止し、設定は保持します。標準の表テキスト翻訳は使用できます。

pref-openai-compatible =
    .label = OpenAI 互換
pref-load-error = PDF2zh の一部の設定を読み込めませんでした。設定画面を閉じて開き直してください。解決しない場合は、ヘルプメニューのエラー報告をご確認ください。

pref-hymt-local =
    .label = テンセント Hy-MT3（ローカル）
pref-hymt-local-note = 初回翻訳時に Server 側の server/hymt-local/ に約 1.93 GB をダウンロードし、次回から再利用します。API キーや Ollama は不要です。CSV 用語集に対応し、用語の自動抽出とクラウドへの切り替えは行いません。
pref-hybrid-free-note = Bilibili、選択した GLM と混元、Bing の順に試します。オフライン利用は混元単体を選択してください。
pref-index-translate-note = 試験機能。抽出したテキストを Bilibili に送信します。キー不要、思考は無効です。 推奨は 3～5 QPS です。QPS またはプールサイズが 5 を超える場合、両方に 5 と正の設定値のうち最小の値を適用します。プールサイズ 0 は QPS に従います。

pref-opencode-go-note = 試験機能。Go はコーディング用です。文書翻訳が許可されているかご確認ください。Go キーと利用枠を使用します。

pref-pool-local =
    .label = ローカル混元 Hy-MT3 を追加（初回約 1.9 GB のダウンロード）
pref-pool-flash =
    .label = GLM-4.7-Flash を追加（有効な智譜キーを自動使用）
pref-hymt-rate-note = QPS の初期値は 10 です。Pool Size は 0 で自動調整、正の整数で並列数の上限を指定します。複数の PDF でモデルを共有し、メモリとデバイスの空きに応じて並列数を制限します。Hybrid Free は最大 3 並列です。3 分間使わないとモデルを解放します。

pref-changelog = 更新履歴と Server の更新
pref-update-both = プラグインを更新しても Server は更新されません。翻訳が終わったら両方を更新してください。
pref-changes-446 = 4.4.6 · API 設定で選択中のサービスを自動選択し、HTTP 422 の接続診断を全文表示。右クリックメニューの整理、対訳 PDF の単段トリミング、TinyTeX 準備の強化、/paper のドラッグ＆ドロップに対応。
pref-changes-445 = 4.4.5 · よく使う出力設定を上部にまとめ、選択中の翻訳サービスを直接設定できるようにしました。既存の設定と機能は保持されます。
pref-changes-444 = 4.4.4 · OmniPaper で添付ファイル名、原文言語、並列数、表の翻訳設定を共用。参考文献のスキップと Zotero 内での再試行確認に対応。
pref-changes-443 = 4.4.3 · OmniPaper で複数の形式の PDF を同時に出力できます。リクエスト設定とキャッシュ管理も Zotero 内で行えます。Server も更新してください。 TeX フォントの準備と添付ファイルの復元を改善しました。
pref-changes-442 = 4.4.2 · 無料サービスと多言語組版を追加。中国語は明朝体が既定です。TeX の準備と Windows の診断を改善。
pref-changes-441 = 4.4.1 · pdf2zh_next で LaTeX ソースのある arXiv 論文に OmniPaper を優先できます。初期設定はオフです。
pref-changes-440 = 4.4.0 · OmniPaper が arXiv の組版と段落対訳に対応。Server も更新してください。
pref-changes-436 = 4.3.6　Hybrid Free のフェイルオーバーと BabelDOC 事前準備リトライを強化し、テーブル重なり・原文保持モード修正と DeepSeek Flash 対応を改善しました。
pref-changes-435 = 4.3.5　Windows での Python の検出を修正し、Hy-MT3 のメモリ管理と設定チェックを改善しました。
pref-changes-434 = 4.3.4　Hy-MT3 のローカル翻訳に対応し、Hybrid Free に Hy-MT3 と GLM-4.7-Flash を追加できるようになりました。
pref-changes-433 = 4.3.3　Hybrid Free を追加し、Windows で進捗バーが繰り返し表示される問題を修正しました。
pref-upgrade-guide = 更新方法
pref-all-releases = すべての更新履歴

pref-omni-service = OmniPaper 翻訳サービス

pref-omni-requests = リクエストとキャッシュ
pref-omni-timeout = タイムアウト（秒）
pref-omni-retries = 再試行回数
pref-omni-rpm = RPM（0 は無制限）
pref-omni-tpm = TPM（0 は無制限）
pref-omni-stream = ストリーミング応答
pref-omni-refresh = キャッシュを表示
pref-omni-clear = 選択したキャッシュを削除
pref-quick-shortcut-label = クイック設定のショートカット
pref-quick-shortcut-reset = 既定値に戻す
pref-quick-shortcut-clear = 無効化
pref-open-quick-config = クイック設定を開く
pref-quick-shortcut-note = 初期値は 2 キーの Alt+P（macOS は Option+P）です。入力欄をクリックして任意のキー組み合わせを押すと変更でき、Backspace または「無効化」でオフにできます。
pref-omni-bilingual =
    .label = 段落ごとに対訳を表示
pref-omni-font = 中国語フォント
pref-omni-sans =
    .label = ゴシック体
pref-omni-serif =
    .label = 明朝体（既定）
pref-omni-kai =
    .label = LXGW WenKai
