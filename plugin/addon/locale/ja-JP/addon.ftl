startup-begin = プラグインを読み込んでいます
startup-finish = プラグインの準備完了

prefs-title = PDF2zh
prefs-menu-translate = PDF を翻訳
prefs-menu-cut = PDF を分割
prefs-menu-crop-compare = 対訳 PDF を作成（分割後）
prefs-menu-compare = 対訳 PDF を作成

operation-progress-title = PDF2zh
operation-progress-processing = リクエストを準備中…
operation-progress-submitting = 「{ $fileName }」を送信中…
operation-progress-accepted = 受付完了。{ $action }「{ $fileName }」
operation-progress-running = { $action }「{ $fileName }」{ $suffix }
operation-progress-importing = 「{ $fileName }」の添付ファイルを取り込み中…
operation-progress-file-done = 「{ $fileName }」を取り込みました
operation-progress-file-cancelled = 「{ $fileName }」をキャンセルしました
operation-progress-file-failed = 「{ $fileName }」の処理に失敗しました。{ $message }
operation-progress-waiting = 「{ $fileName }」の処理待ち
operation-progress-reconnecting = 接続を再確認しています。処理は続いている可能性があります。
operation-progress-summary = { $total } 件中 { $done } 件処理済み
operation-action-translate = 翻訳中
operation-action-crop = 分割中
operation-action-compare = 対訳を作成中
operation-action-crop-compare = 分割後の対訳を作成中
operation-batch-progress = { $current }/{ $total } · { $text }
operation-error-translate = 原文 PDF または親アイテムを選択してください。
operation-error-crop = 分割する原文、訳文、または対訳 PDF を選択してください。
operation-error-compare = 対訳には原文または対訳 PDF を選択してください。
operation-error-crop-compare = 原文、対訳または分割済みの対訳 PDF を選択してください。
operation-error-crop-compare-terminal = すでに分割・結合済みです。原文または対訳 PDF を選択してください。
operation-error-compare-terminal = すでに結合済みです。原文または対訳 PDF を選択してください。

operation-error-no-selection = アイテムまたは添付 PDF を選択してください。
operation-error-wenyi-translate-only = Wenyi では「PDF を翻訳」を選びます。対訳が必要な場合は Wenyi の設定で有効にしてください。
operation-error-wenyi-key-required = Wenyi には DeepSeek の API キーが必要です。LLM API 設定で追加して有効にしてください。
operation-error-unknown = 原因が不明です。サーバーのログを確認してください。
operation-error-single-file = 「{ $fileName }」の処理に失敗しました

    { $message }
operation-batch-started = { $count } 件の処理を開始しました。しばらくお待ちください。
operation-batch-completed =
    { $kind ->
        [cancelled] 成功 { $succeeded } 件、失敗 { $failed } 件、キャンセル { $cancelled } 件
        [failed] 失敗 { $failed } 件
        [mixed] 成功 { $succeeded } 件、失敗 { $failed } 件
       *[success] すべて完了しました。成功 { $succeeded } 件
    }
operation-error-no-output-selected = PDF2zh の設定で出力する PDF を 1 つ以上選択してください。
operation-error-no-files = 取り込めるファイルがありません。タスクと出力先を確認してください。
operation-error-completed-no-files = 処理は完了しましたが、ファイルが返されませんでした。再実行前に出力先を確認してください。
operation-table-native-fallback = このサーバーは表の拡張機能に対応していないため、標準モードで翻訳します。
operation-error-partial-attachments = { $total } 件中 { $attached } 件を取り込みました。残りは出力先を確認してください。
operation-reference-native-fallback = このサーバーは参考文献の除外に対応していないため、参考文献も翻訳します。

operation-error-no-attachments = 添付ファイルを取り込めませんでした。出力先にファイルがあれば手動で追加してください。
operation-error-no-attachment = 利用できる PDF がありません。PDF を追加するか直接選択してください。
operation-error-not-pdf = 未対応の形式です。PDF を選択してください。
operation-error-source-missing = この端末に PDF がありません。Zotero で開いてダウンロードするか、ローカルファイルのリンクを修正してください。
operation-error-source-read = PDF を読み込めなかったため送信していません。Zotero で開けるか確認してください。

    { $detail }
operation-error-no-task-id = タスク ID が返されませんでした。再送信前にタスク一覧を確認してください。
operation-error-task-missing = サーバーが再起動した可能性があり、タスクが見つかりません。二重課金を防ぐため、再送信前にログと出力先を確認してください。
operation-error-wait-timeout = 待機時間を超えました。サーバーのタスク一覧で実行状況を確認してください。
operation-error-task-pending = 処理中です。サーバーで進捗を確認してください。
operation-error-flash-server = このサーバーは deepseek-flash の思考設定に未対応です。送信していません。対応するサーバーを使用してください。
operation-error-result-empty = 「{ $fileName }」が空です。出力先を確認してください。
operation-error-result-invalid = 「{ $fileName }」は無効な PDF です。出力先から開いて確認してください。

    { $detail }
operation-error-import-no-item = Zotero が添付ファイルを作成できませんでした。
operation-error-import-file = 「{ $fileName }」を取り込めません。ライブラリの編集権限を確認するか、ファイルを手動で追加してください。

    { $detail }
operation-error-detail-truncated = 詳細は Zotero のデバッグログを確認してください。

server-error-missing-address-title = サーバーのアドレスが未設定です
server-error-missing-address-help = PDF2zh の設定でサーバーのアドレスを入力してください。例　http://localhost:8890
server-error-invalid-address-title = サーバーのアドレスが無効です
server-error-invalid-address-help = http:// または https:// で始まるアドレスを入力してください。例　http://localhost:8890
server-error-unreachable-title = PDF2zh サーバーに接続できません
server-error-unreachable-help = 起動状態とアドレス、ネットワークを確認し、設定で「接続テスト」を押してください。
server-error-timeout-title = サーバーが時間内に応答しませんでした
server-error-timeout-help = サーバーの起動状態とネットワークを確認してください。
server-error-unexpected-response-title = サーバーの応答が無効です
server-error-unexpected-response-help = アドレスとプラグイン・サーバーのバージョンを確認してください。
server-error-access-denied-title = サーバーがアクセスを拒否しました
server-error-access-denied-help = サーバーとプロキシの権限を確認してください。共有サーバーの場合は管理者にお問い合わせください。
server-error-file-too-large-title = PDF が容量制限を超えています
server-error-file-too-large-help = PDF を小さくするか、管理者に制限の変更を依頼してください。
server-error-file-missing-title = 出力ファイルが見つかりません
server-error-file-missing-help = 保存場所を確認し、ファイルがあれば手動で追加してください。
server-error-http-title = リクエストに失敗しました（HTTP { $status }）
server-error-http-help = サーバーのログを確認するか、管理者にお知らせください。
server-error-phase-check = ファイルは未送信です。
server-error-phase-submit = 送信を確認できません。再送信前にタスク一覧を確認してください。
server-error-phase-poll = 送信済みです。再接続後にタスク一覧を確認してください。
server-error-phase-download = 処理は完了しています。再度取り込む前に出力先を確認してください。
server-error-phase-rejected = サーバーまたはプロキシが送信を拒否しました。
server-error-details = 詳細　{ $detail }

glossary-no-file = 用語集が未選択です
glossary-picker = 用語集 CSV を選択
glossary-error-format = 空でない CSV を選択してください。
glossary-error-read = 読み込めません。UTF-8 の CSV を選び直してください。
glossary-error-size = 用語集は 1 MiB 以下にしてください。
glossary-error-server = 用語集に対応したサーバーに接続するか、選択した CSV を解除してください。
operation-error-wenyi-server = Wenyi 対応のサーバーを使うか、別のエンジンを選んでください。
glossary-template-saved = { $path } に保存しました。用語を入力し、設定から読み込んでください。
glossary-template-failed = 保存できませんでした。{ $error }

custom-service-server-required = このサーバーはカスタム設定に未対応です。更新するか既定のサービスを選択してください。

# Server progress and warnings
stage-start = 初期化中…
stage-queue = 待機中。先行タスクは { $count } 件です
stage-install = 翻訳エンジンをインストール中です。数分かかる場合があります。
stage-repair = 翻訳環境を修復中…
stage-download = 初回翻訳に必要なファイルをダウンロード中です。所要時間は回線によって異なります。サーバーのウィンドウを閉じないでください。
stage-check = 初回翻訳に必要なファイルを確認中です。サーバーのウィンドウを閉じないでください。
stage-parse = PDF のレイアウトを解析中…
stage-glossary = 用語を抽出中…
stage-layout = 対訳のレイアウトを変換中…
stage-crop = ページを分割中…
stage-compare = 対訳ページを結合中…
stage-running = 処理中…
warning-saved-key = { $service } のキーが送信されなかったため、サーバーの保存済みキーを使用します。料金が発生する場合があります。API 設定を確認してください。

# Settings dialog
settings-invalidFont = .ttf、.otf、.woff、.woff2 のフォントを選択してください。
settings-colService = サービス
settings-colModel = モデル
settings-colApiUrl = API URL
settings-colApiKey = API キー
settings-colActivate = 有効
settings-colExtraData = 追加パラメーター
settings-connectionTitle = サーバー接続
settings-checking = 接続を確認中…
settings-successLine = ✓ サーバー { $version } に接続しました
settings-synced = 以前のアドレス { $url } から自動更新しました

# LLM API editor
editor-windowTitle = LLM API 設定
editor-serviceName = LLM サービス名
editor-servicePlaceholder = サービスを選択または入力（例 deepseek）
editor-deleteCustomService = カスタムサービスを削除
editor-modelName = モデル名
editor-modelPlaceholder = モデルを選択または入力（例 deepseek-flash）
editor-deleteCustomModel = カスタムモデルを削除
editor-apiKey = API キー
editor-showApiKey = API キーを表示
editor-hideApiKey = API キーを隠す
editor-deleteApiKey = 保存した API キーを削除
editor-baseUrl = ベース URL
editor-deleteCustomUrl = カスタム URL を削除
editor-activate = 有効化する（同じサービスの他の設定は無効になります）
editor-extraParams = 追加パラメーター
editor-addParam = + パラメーターを追加
editor-zhipuFree = GLM-4.7-Flash は無料です。BigModel の API キーを入力し、有効にして保存してください。他のモデルは有料の場合があります。
editor-getApiKey = BigModel に登録して API キーを取得
editor-customServiceChoice = カスタム（名前を入力）
editor-customServiceHint = 任意の名前を付け、OpenAI 互換サービスのモデル、API キー、ベース URL を入力してください。追加パラメーターは OpenAI 互換形式です。
editor-modelList = 対応モデル一覧
editor-cancel = キャンセル
editor-save = 保存
editor-editTitle = LLM API 設定を編集
editor-addTitle = LLM API 設定を追加
editor-parameterName = パラメーター名
editor-parameterValue = 値
editor-selectPlaceholder = 選択…
editor-openModelList = モデル一覧を開く
editor-deleteRecord = この履歴を削除
editor-cannotDelete = 削除できません
editor-confirmDeleteService = { $value } の履歴を削除しますか？
editor-deepseekThinkingModeTitle = 思考モード（費用を抑えるため初期設定はオフ）
editor-deepseekReasoningEffortTitle = 思考強度（思考モード有効時のみ）
editor-deprecatedDeepSeekModel = deepseek-flash などの DeepSeek V4 を選択してください。旧名 deepseek-chat と deepseek-reasoner は保存できません。
editor-deepseekNonFlashSpellingAlert = 思考設定への対応を確認できません。モデル名（deepseek-flash や deepseek-v4-flash）を確認してください。
editor-deepseekThinkingCompatWarning = このサーバーでは deepseek-flash の思考が有効になり追加料金が発生する可能性があります。OK で deepseek-v4-flash に変更して保存、キャンセルで編集に戻ります。
editor-extraFieldsHint = 一覧から選択するか独自のパラメーターを入力できます。空欄では既定値を使用します。対応項目　{ $value }
editor-customServiceModelRequired = モデル名を入力してください。
editor-customServiceUrlInvalid = http:// または https:// で始まる URL を入力してください。API キーは専用欄に入力します。
editor-extraFieldsHintEmpty = 設定済みの項目はありません。必要に応じて入力してください。
editor-extraFieldUnset = 既定値
editor-selectExtraField = 項目を選択…
editor-customExtraField = カスタム…
editor-fetchModels = モデルを取得
editor-fetching = モデルを取得中…
editor-fetched = { $value } 件取得しました。既定のモデルも使用できます。
editor-noModels = モデル一覧が見つかりません
editor-baseUrlRequired = ベース URL を入力してください
editor-apiKeyRequired = API キーが必要です
editor-modelRequired = モデルを入力または選択してください
editor-failed = 取得失敗。{ $value }
editor-testConn = 接続テスト
editor-testingConn = 接続を確認中…
editor-testOk = ✓ 接続成功 ({ $value } ms)
editor-testOkTrailingWarning = ✓ 接続成功 ({ $value } ms)。ベース URL 末尾の /chat/completions を削除してください。
editor-testSkipped = 保存後に翻訳して確認してください
editor-testAuthFailed = 認証失敗 (401)。API キーとサービスを確認してください。
editor-testQuotaFailed = 残高または利用枠が不足しています (402)。アカウントを確認してください。
editor-testRateLimit = 制限に達しました (429)。利用枠を確認するか QPS を下げてください。
editor-testModelNotFound = { $value } が使えません。モデル名と権限を確認してください。
editor-testOllamaMissingModel = Ollama に接続しました。モデルを取得してください。ollama pull { $value }
editor-testOllamaOffline = Ollama の起動とポートを確認してください。
editor-testHtmlEndpoint = Web ページが返されました。API の URL（通常は /v1 で終わる）を確認してください。
editor-testInvalidUrl = ベース URL は http:// または https:// で始めてください
editor-testNetworkFailed = 接続できません。保存は可能です。{ $value }
editor-testAdvisoryHint = テスト結果に関係なく保存できます。
editor-legacyModel = { $value } を deepseek-v4-flash に更新しました。思考モードは既存の設定を維持し、未設定ならオフです。
editor-unsupported = モデル一覧を取得できない場合も既定のモデルを使用できます。
editor-disabled = オフ
editor-enabled = オン
editor-low = 低
editor-high = 高
editor-max = 最大
editor-timeout = タイムアウト（秒）
editor-temperature = 温度
editor-reasoning = 推論強度（一部のモデルのみ none 対応）
editor-json = JSON モード（初期設定はオフ）
editor-sendTemperature = temperature を送信
editor-sendReasoning = 推論強度を送信
editor-maxTokens = 最大予測トークン数
editor-apiVersion = API バージョン
editor-thinking = 思考を有効化
editor-sendThinking = 思考設定を送信
editor-thinkingMode = 思考モード
editor-thinkingEffort = 思考強度
editor-domain = 専門分野

# Translation errors
engine-ASSET_PREPARATION_FAILED-title = 初回翻訳に必要なファイルの準備ができていません。
engine-ASSET_PREPARATION_FAILED-hint = しばらくしてから再試行し、失敗が続く場合はタスクのログでダウンロード状況を確認してください。
engine-PDF_UNREADABLE_TEXT-title = PDF からテキストを抽出できません。
engine-PDF_UNREADABLE_TEXT-hint = テキストを選択できる PDF を使うか、先に OCR を行ってください。
engine-PDF_ALREADY_TRANSLATED-title = この PDF は翻訳済みです。
engine-PDF_ALREADY_TRANSLATED-hint = Zotero で原文 PDF を選択してください。
engine-PDF_ENCRYPTED_OR_CORRUPTED-title = PDF が保護されているか破損しています。
engine-PDF_ENCRYPTED_OR_CORRUPTED-hint = パスワードを確認するか、完全なファイルを再取得してください。
engine-BITSTRING_INCOMPATIBLE-title = bitstring を読み込めません。
engine-BITSTRING_INCOMPATIBLE-hint = サーバーのフォルダーで python manage_packages.py doctor を実行してください。
engine-API_QUOTA_EXCEEDED-title = 残高または無料利用枠が不足しています。
engine-API_QUOTA_EXCEEDED-hint = 残高を確認するか別のサービスを選択してください。
engine-API_RATE_LIMIT-title = リクエストが制限されました（HTTP 429）。
engine-API_RATE_LIMIT-hint = 利用枠を確認し、QPS または同時実行数を下げてください。
engine-API_KEY_MISSING-title = 翻訳エンジンに API キーが渡されていません。
engine-API_KEY_MISSING-hint = PDF2zh の LLM API 設定で選択中のサービスのキーを追加し、有効にしてください。OpenAI 互換の場合は利用先のキーを入力します。
engine-API_CONFIG_MISSING-title = サービス設定に必須項目がありません。
engine-API_CONFIG_MISSING-hint = API キーと URL を確認し、該当する設定を有効にしてください。
engine-API_AUTH_FAILED-title = サービスの API 認証に失敗しました。
engine-API_AUTH_FAILED-hint = サービス、API キー、モデルの利用権限を確認してください。
engine-API_MODEL_NOT_FOUND-title = モデルが見つからないか、アクセス権限がありません。
engine-API_MODEL_NOT_FOUND-hint = LLM API 設定でモデル名を確認し、接続テストを実行してください。
engine-API_ENDPOINT_INVALID-title = API の URL が無効か、Web ページが返されました。
engine-API_ENDPOINT_INVALID-hint = API のベース URL（通常は /v1 で終わる）を入力し、末尾の /chat/completions は削除してください。
engine-API_CONTENT_FILTERED-title = 文書の一部がサービスのコンテンツ制限に該当しました。
engine-API_CONTENT_FILTERED-hint = 対象箇所とサービスの利用条件を確認してください。
engine-LOCAL_SERVICE_UNREACHABLE-title = ローカルモデルに接続できません。
engine-LOCAL_SERVICE_UNREACHABLE-hint = Ollama などのサービスが起動し、ベース URL のポートが一致しているか確認してください。
engine-NETWORK_CONNECTION_FAILED-title = サービスへの接続またはダウンロードが中断されました。
engine-NETWORK_CONNECTION_FAILED-hint = ネットワーク、プロキシ、SSL 設定を確認してください。
engine-DISK_OR_FILE_LOCKED-title = 出力ファイルを書き込めません。
engine-DISK_OR_FILE_LOCKED-hint = 他のアプリでファイルを閉じ、ディスクの空き容量を確認してください。
engine-PDF_RESOURCE_LIMIT-title = PDF の構造が複雑すぎて処理できません。
engine-PDF_RESOURCE_LIMIT-hint = PDF を再出力するか、短いファイルに分割してください。
engine-ENGINE_SUBPROCESS_CRASHED-title = 翻訳エンジンが停止したか、通信が途切れました。
engine-ENGINE_SUBPROCESS_CRASHED-hint = メモリの空き容量とタスクのログを確認してください。
engine-LEGACY_TENCENT_SDK_INCOMPATIBLE-title = Tencent Cloud SDK が旧版 pdf2zh と互換性がありません。
engine-LEGACY_TENCENT_SDK_INCOMPATIBLE-hint = サーバーのフォルダーで python manage_packages.py doctor を実行してください。
engine-detail = 技術情報
engine-fingerprint = エラー識別子
engine-exit = 翻訳エンジンが停止しました。診断画面で失敗したタスクのログをコピーしてください。
engine-unknown = 翻訳に失敗しました。タスクのログを確認するか、エラーをコピーしてください。
dialog-close = 閉じる
dialog-copy = エラーをコピー
dialog-open = ログと診断を開く

stage-translating = 翻訳中 { $current }/{ $total }
progress-details = 詳細
progress-collapse = 閉じる
progress-monitor = ログを開く
progress-cancel = このファイルを中止
progress-cancelling = 中止を確認中…
progress-too-late = 保存中または完了のため中止できません
progress-cancel-error = 中止を確認できません。ログをご確認ください。
progress-elapsed = 経過 { $time }
progress-wait = エンジンの更新待ち
effect-references = 参考文献
effect-tables = 表の最適化
effect-math = 数式互換
effect-references-applied = { $count } 箇所を保持
effect-tables-applied = テキストセル { $count } 個を選択、表 { $preserved } 個を保持
effect-math-applied = 変数 { $count } 箇所を保護、線 { $rules } 本を調整、フォントパターン { $fonts } 件を追加
effect-none = 対象なし
effect-native = 標準処理を使用
effect-ocr = OCR またはスキャンを検出したため無効
effect-fuse = 誤検出の可能性があり通常翻訳
effect-rotated = 回転または切り抜きのため通常翻訳
effect-unknown = 詳細情報なし
stage-output = 翻訳ファイルを作成中…
