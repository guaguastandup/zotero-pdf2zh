startup-begin = 플러그인 로드 중
startup-finish = 플러그인 준비 완료

prefs-title = PDF2zh
prefs-menu-translate = PDF 번역
prefs-menu-cut = PDF 분할
prefs-menu-crop-compare = 분할 후 대역 PDF 만들기
prefs-menu-compare = 대역 PDF 만들기

operation-progress-title = PDF2zh
operation-progress-processing = 요청 준비 중…
operation-progress-submitting = «{ $fileName }» 제출 중…
operation-progress-accepted = 접수 완료. { $action } «{ $fileName }»
operation-progress-running = { $action } «{ $fileName }»{ $suffix }
operation-progress-importing = «{ $fileName }» 첨부 파일 가져오는 중…
operation-progress-file-done = «{ $fileName }» 가져오기 완료
operation-progress-file-cancelled = «{ $fileName }» 취소됨
operation-progress-file-failed = «{ $fileName }» 처리 실패. { $message }
operation-progress-waiting = «{ $fileName }» 대기 중
operation-progress-reconnecting = 연결을 확인하고 있습니다. 작업이 진행 중일 수 있습니다.
operation-progress-summary = { $total }개 중 { $done }개 처리됨
operation-action-translate = 번역 중
operation-action-crop = 분할 중
operation-action-compare = 대역 PDF 생성 중
operation-action-crop-compare = 분할한 대역 PDF 생성 중
operation-batch-progress = { $current }/{ $total } · { $text }
operation-error-translate = 원본 PDF 또는 상위 항목을 선택하세요.
operation-error-crop = 분할할 원문, 번역 또는 대역 PDF를 선택하세요.
operation-error-compare = 대역 비교에는 원문 또는 대역 PDF를 선택하세요.
operation-error-crop-compare = 원문, 대역 또는 분할된 대역 PDF를 선택하세요.
operation-error-crop-compare-terminal = 이미 분할하고 결합한 대역 문서입니다. 원문 또는 대역 PDF를 선택하세요.
operation-error-compare-terminal = 이미 결합한 대역 문서입니다. 원문 또는 대역 PDF를 선택하세요.

operation-error-no-selection = 항목이나 첨부 PDF를 선택하세요.
operation-error-wenyi-translate-only = Wenyi에서는 ‘PDF 번역’을 선택하세요. 대역 파일은 Wenyi 설정에서 켤 수 있습니다.
operation-error-wenyi-key-required = Wenyi에는 DeepSeek API 키가 필요합니다. LLM API 설정에서 추가하고 활성화하세요.
operation-error-unknown = 오류 메시지가 없습니다. 서버 로그를 확인하세요.
operation-error-single-file = «{ $fileName }» 처리 실패

    { $message }
operation-batch-started = 파일 { $count }개 처리 중입니다. 잠시 기다려 주세요.
operation-batch-completed =
    { $kind ->
        [cancelled] 성공 { $succeeded }개 · 실패 { $failed }개 · 취소 { $cancelled }개
        [failed] 실패 { $failed }개
        [mixed] 성공 { $succeeded }개 · 실패 { $failed }개
       *[success] 모두 완료했습니다. 성공 { $succeeded }개
    }
operation-error-no-output-selected = PDF2zh 설정에서 PDF 출력 형식을 하나 이상 선택하세요.
operation-error-no-files = 가져올 파일이 없습니다. 작업 기록과 출력 폴더를 확인하세요.
operation-error-completed-no-files = 완료된 작업에서 파일을 받지 못했습니다. 다시 번역하기 전에 출력 폴더를 확인하세요.
operation-table-native-fallback = 서버가 고급 표 기능을 지원하지 않아 기본 모드로 번역합니다.
operation-error-partial-attachments = { $total }개 중 { $attached }개를 가져왔습니다. 나머지는 출력 폴더에서 확인하세요.
operation-reference-native-fallback = 서버가 참고 문헌 건너뛰기를 지원하지 않아 참고 문헌도 번역합니다.

operation-error-no-attachments = 첨부 파일을 가져오지 못했습니다. 출력 폴더에 파일이 있으면 직접 추가하세요.
operation-error-no-attachment = 사용할 수 있는 PDF가 없습니다. PDF를 추가하거나 직접 선택하세요.
operation-error-not-pdf = 지원하지 않는 형식입니다. PDF를 선택하세요.
operation-error-source-missing = 이 컴퓨터에 원본 PDF가 없습니다. Zotero에서 열어 다운로드하거나 로컬 파일을 다시 연결하세요.
operation-error-source-read = PDF를 읽을 수 없어 제출하지 않았습니다. Zotero에서 열리는지 확인하세요.

    { $detail }
operation-error-no-task-id = 작업 ID를 받지 못했습니다. 다시 보내기 전에 작업 목록을 확인하세요.
operation-error-task-missing = 서버가 재시작되어 작업이 사라졌을 수 있습니다. 중복 과금을 피하려면 다시 보내기 전에 로그와 출력 폴더를 확인하세요.
operation-error-wait-timeout = 대기 시간이 초과되었습니다. 서버에서 작업이 진행 중인지 확인하세요.
operation-error-task-pending = 작업이 진행 중입니다. 서버에서 진행 상황을 확인하세요.
operation-error-flash-server = 서버가 deepseek-flash 사고 설정을 지원하지 않아 제출하지 않았습니다. 지원하는 서버를 사용하세요.
operation-error-result-empty = «{ $fileName }» 파일이 비어 있습니다. 출력 폴더를 확인하세요.
operation-error-result-invalid = «{ $fileName }» PDF가 올바르지 않습니다. 출력 폴더에서 직접 열어 보세요.

    { $detail }
operation-error-import-no-item = Zotero에서 첨부 파일을 만들지 못했습니다.
operation-error-import-file = «{ $fileName }» 파일을 가져오지 못했습니다. 라이브러리 편집 권한을 확인하거나 직접 추가하세요.

    { $detail }
operation-error-detail-truncated = 자세한 내용은 Zotero 디버그 로그를 확인하세요.

server-error-missing-address-title = 서버 주소가 없습니다
server-error-missing-address-help = PDF2zh 설정에서 서버 주소를 입력하세요. 예시　http://localhost:8890
server-error-invalid-address-title = 서버 주소가 올바르지 않습니다
server-error-invalid-address-help = http:// 또는 https://로 시작하는 주소를 입력하세요. 예시　http://localhost:8890
server-error-unreachable-title = PDF2zh 서버에 연결할 수 없습니다
server-error-unreachable-help = 서버 실행 상태와 주소, 네트워크를 확인한 뒤 설정에서 ‘연결 확인’을 누르세요.
server-error-timeout-title = 서버 응답 시간 초과
server-error-timeout-help = 서버 실행 상태와 네트워크를 확인하세요.
server-error-unexpected-response-title = 서버 응답이 올바르지 않습니다
server-error-unexpected-response-help = 서버 주소와 플러그인 및 서버 버전을 확인하세요.
server-error-access-denied-title = 서버가 접근을 거부했습니다
server-error-access-denied-help = 서버 또는 프록시 권한을 확인하세요. 공유 서버는 관리자에게 문의하세요.
server-error-file-too-large-title = PDF가 업로드 용량 제한을 초과했습니다
server-error-file-too-large-help = PDF 크기를 줄이거나 관리자에게 용량 제한 변경을 요청하세요.
server-error-file-missing-title = 결과 파일을 찾지 못했습니다
server-error-file-missing-help = 저장 위치를 확인하고 파일을 찾으면 직접 추가하세요.
server-error-http-title = 서버 요청 실패 (HTTP { $status })
server-error-http-help = 서버 로그를 확인하거나 관리자에게 메시지를 전달하세요.
server-error-phase-check = 파일을 보내지 않았습니다.
server-error-phase-submit = 제출 여부를 확인할 수 없습니다. 다시 보내기 전에 서버 작업 목록을 확인하세요.
server-error-phase-poll = 이미 제출했습니다. 다시 연결한 뒤 작업 목록을 확인하세요.
server-error-phase-download = 결과가 있습니다. 다시 가져오기 전에 출력 폴더를 확인하세요.
server-error-phase-rejected = 서버 또는 프록시가 업로드를 거부했습니다.
server-error-details = 세부 정보　{ $detail }

glossary-no-file = 선택한 용어집 없음
glossary-picker = 용어집 CSV 선택
glossary-error-format = 비어 있지 않은 CSV 파일을 선택하세요.
glossary-error-read = 읽을 수 없습니다. UTF-8 CSV를 다시 선택하세요.
glossary-error-size = 용어집은 1 MiB 이하여야 합니다.
glossary-error-server = 용어집을 지원하는 서버에 연결하거나 선택한 CSV를 제거하세요.
operation-error-wenyi-server = Wenyi를 지원하는 서버를 사용하거나 다른 엔진을 선택하세요.
glossary-template-saved = { $path } 에 저장했습니다. 용어를 입력하고 설정에서 가져오세요.
glossary-template-failed = 서식을 저장하지 못했습니다. { $error }

custom-service-server-required = 서버가 사용자 지정 모델을 지원하지 않습니다. 서버를 업데이트하거나 기본 서비스를 선택하세요.

# Server progress and warnings
stage-start = 초기화 중…
stage-queue = 대기 중. 앞선 작업 { $count }개
stage-install = 번역 엔진을 설치하고 있습니다. 몇 분 정도 걸릴 수 있습니다.
stage-repair = 번역 환경 복구 중…
stage-download = 첫 번역에 필요한 리소스를 다운로드하고 있습니다. 소요 시간은 네트워크에 따라 달라집니다. 서버 창을 열어 두세요.
stage-check = 첫 번역 리소스를 확인하고 있습니다. 서버 창을 열어 두세요.
stage-parse = PDF 레이아웃 분석 중…
stage-glossary = 용어 추출 중…
stage-layout = 대역 레이아웃 변환 중…
stage-crop = 페이지 분할 중…
stage-compare = 대역 페이지 결합 중…
stage-running = 처리 중…
warning-saved-key = { $service } 키가 전송되지 않아 서버에 저장된 키를 사용합니다. 요금이 발생할 수 있습니다. API 설정을 확인하세요.

# Settings dialog
settings-invalidFont = .ttf, .otf, .woff 또는 .woff2 글꼴을 선택하세요.
settings-colService = 서비스
settings-colModel = 모델
settings-colApiUrl = API URL
settings-colApiKey = API 키
settings-colActivate = 활성
settings-colExtraData = 추가 매개변수
settings-connectionTitle = 서버 연결
settings-checking = 연결 확인 중…
settings-successLine = ✓ 서버 { $version } 연결됨
settings-synced = { $url } 에서 자동으로 주소를 변경했습니다

# LLM API editor
editor-windowTitle = LLM API 설정 편집기
editor-serviceName = LLM 서비스 이름
editor-servicePlaceholder = 서비스 선택 또는 입력 (예 deepseek)
editor-deleteCustomService = 사용자 지정 서비스 삭제
editor-modelName = 모델 이름
editor-modelPlaceholder = 모델 선택 또는 입력 (예 deepseek-flash)
editor-deleteCustomModel = 사용자 지정 모델 삭제
editor-apiKey = API 키
editor-showApiKey = API 키 표시
editor-hideApiKey = API 키 숨기기
editor-deleteApiKey = 저장한 API 키 삭제
editor-baseUrl = 기본 URL
editor-deleteCustomUrl = 사용자 지정 URL 삭제
editor-activate = 이 설정 활성화 (같은 서비스의 다른 설정은 비활성화)
editor-extraParams = 추가 매개변수
editor-addParam = + 매개변수 추가
editor-zhipuFree = GLM-4.7-Flash는 무료입니다. BigModel API 키를 입력하고 활성화한 다음 저장하세요. 다른 모델은 유료일 수 있습니다.
editor-getApiKey = BigModel 가입 및 API 키 발급
editor-customServiceChoice = 사용자 지정 (이름 입력)
editor-customServiceHint = 서비스 이름과 OpenAI 호환 모델, API 키, 기본 URL을 입력하세요. 추가 매개변수는 OpenAI 호환 형식입니다.
editor-modelList = 지원 모델 목록
editor-cancel = 취소
editor-save = 저장
editor-editTitle = LLM API 설정 편집
editor-addTitle = LLM API 설정 추가
editor-parameterName = 매개변수 이름
editor-parameterValue = 값
editor-selectPlaceholder = 선택…
editor-openModelList = 모델 목록 열기
editor-deleteRecord = 기록 삭제
editor-cannotDelete = 삭제할 수 없음
editor-confirmDeleteService = { $value } 서비스 기록을 삭제할까요?
editor-deepseekThinkingModeTitle = 사고 모드 (비용 절감을 위해 기본값은 꺼짐)
editor-deepseekReasoningEffortTitle = 사고 강도 (사고 모드에서만 적용)
editor-deprecatedDeepSeekModel = deepseek-flash 등 DeepSeek V4 모델을 선택하세요. 이전 이름 deepseek-chat과 deepseek-reasoner로는 저장할 수 없습니다.
editor-deepseekNonFlashSpellingAlert = 사고 설정 지원 여부를 확인할 수 없습니다. 모델 이름(deepseek-flash 또는 deepseek-v4-flash)을 확인하세요.
editor-deepseekThinkingCompatWarning = 서버에서 deepseek-flash 사고 모드가 켜져 추가 요금이 발생할 수 있습니다. 확인하면 deepseek-v4-flash로 저장하고 취소하면 편집으로 돌아갑니다.
editor-extraFieldsHint = 목록에서 선택하거나 직접 입력하세요. 비워 두면 기본값을 사용합니다. 지원 항목　{ $value }
editor-customServiceModelRequired = 모델 이름을 입력하세요.
editor-customServiceUrlInvalid = http:// 또는 https://로 시작하는 URL을 입력하세요. API 키는 별도 입력란에 입력하세요.
editor-extraFieldsHintEmpty = 기본 항목이 없습니다. 필요하면 직접 입력하세요.
editor-extraFieldUnset = 기본값
editor-selectExtraField = 항목 선택…
editor-customExtraField = 사용자 지정…
editor-fetchModels = 모델 가져오기
editor-fetching = 모델 가져오는 중…
editor-fetched = 모델 { $value }개를 가져왔습니다. 기본 모델도 유지됩니다.
editor-noModels = 모델 목록이 없습니다
editor-baseUrlRequired = 기본 URL을 입력하세요
editor-apiKeyRequired = API 키가 필요합니다
editor-modelRequired = 모델을 선택하거나 입력하세요
editor-failed = 가져오기 실패. { $value }
editor-testConn = 연결 테스트
editor-testingConn = 연결 확인 중…
editor-testOk = ✓ 연결 성공 ({ $value } ms)
editor-testOkTrailingWarning = ✓ 연결 성공 ({ $value } ms). 기본 URL 끝의 /chat/completions를 제거하세요.
editor-testSkipped = 저장 후 번역으로 확인하세요
editor-testAuthFailed = 인증 실패 (401). API 키와 서비스 제공업체를 확인하세요.
editor-testQuotaFailed = 잔액 또는 할당량 부족 (402). 계정을 확인하세요.
editor-testRateLimit = 요청 제한 (429). 할당량을 확인하거나 QPS를 낮추세요.
editor-testModelNotFound = { $value } 모델을 사용할 수 없습니다. 이름과 권한을 확인하세요.
editor-testOllamaMissingModel = Ollama에 연결했습니다. 다음 명령으로 모델을 받으세요. ollama pull { $value }
editor-testOllamaOffline = Ollama 실행 상태와 포트를 확인하세요.
editor-testHtmlEndpoint = 웹페이지가 반환되었습니다. API 주소(보통 /v1로 끝남)를 확인하세요.
editor-testInvalidUrl = 기본 URL은 http:// 또는 https://로 시작해야 합니다
editor-testNetworkFailed = 연결 실패. 저장은 가능합니다. { $value }
editor-testAdvisoryHint = 테스트 결과와 관계없이 저장할 수 있습니다.
editor-legacyModel = { $value } 모델을 deepseek-v4-flash로 변경했습니다. 기존 설정이 없으면 사고 모드는 꺼집니다.
editor-unsupported = 목록을 지원하지 않는 서비스에서도 기본 모델을 사용할 수 있습니다.
editor-disabled = 끄기
editor-enabled = 켜기
editor-low = 낮음
editor-high = 높음
editor-max = 최대
editor-timeout = 시간 제한 (초)
editor-temperature = 온도
editor-reasoning = 추론 강도 (일부 모델만 none 지원)
editor-json = JSON 모드 (기본값 꺼짐)
editor-sendTemperature = temperature 전송
editor-sendReasoning = 추론 강도 전송
editor-maxTokens = 최대 예측 토큰 수
editor-apiVersion = API 버전
editor-thinking = 사고 모드 사용
editor-sendThinking = 사고 매개변수 전송
editor-thinkingMode = 사고 모드
editor-thinkingEffort = 사고 강도
editor-domain = 전문 분야

# Translation errors
engine-ASSET_PREPARATION_FAILED-title = 첫 번역에 필요한 리소스가 준비되지 않았습니다.
engine-ASSET_PREPARATION_FAILED-hint = 잠시 후 다시 시도하세요. 계속 실패하면 작업 로그에서 다운로드 상태를 확인하세요.
engine-PDF_UNREADABLE_TEXT-title = PDF에서 텍스트를 추출할 수 없습니다.
engine-PDF_UNREADABLE_TEXT-hint = 텍스트를 선택할 수 있는 PDF를 사용하거나 먼저 OCR을 실행하세요.
engine-PDF_ALREADY_TRANSLATED-title = 이미 번역된 PDF입니다.
engine-PDF_ALREADY_TRANSLATED-hint = Zotero에서 원본 PDF를 선택하세요.
engine-PDF_ENCRYPTED_OR_CORRUPTED-title = PDF가 암호로 보호되었거나 손상되었습니다.
engine-PDF_ENCRYPTED_OR_CORRUPTED-hint = 암호를 확인하거나 완전한 PDF를 다시 다운로드하세요.
engine-BITSTRING_INCOMPATIBLE-title = bitstring을 불러올 수 없습니다.
engine-BITSTRING_INCOMPATIBLE-hint = 서버 폴더에서 python manage_packages.py doctor 명령으로 확인하세요.
engine-API_QUOTA_EXCEEDED-title = 잔액 또는 무료 할당량이 부족합니다.
engine-API_QUOTA_EXCEEDED-hint = 계정의 잔액을 확인하거나 다른 서비스를 선택하세요.
engine-API_RATE_LIMIT-title = 서비스 요청이 제한되었습니다 (HTTP 429).
engine-API_RATE_LIMIT-hint = 할당량을 확인한 뒤 QPS 또는 동시 작업 수를 줄이세요.
engine-API_KEY_MISSING-title = 번역 엔진이 API 키를 받지 못했습니다.
engine-API_KEY_MISSING-hint = PDF2zh의 LLM API 설정에서 선택한 서비스의 키를 추가하고 활성화하세요. OpenAI 호환 서비스는 해당 업체의 키를 사용하세요.
engine-API_CONFIG_MISSING-title = 서비스 설정에 필수 항목이 빠졌습니다.
engine-API_CONFIG_MISSING-hint = API 키와 URL을 확인하고 해당 설정을 활성화하세요.
engine-API_AUTH_FAILED-title = 서비스 API 인증에 실패했습니다.
engine-API_AUTH_FAILED-hint = 서비스 제공업체, API 키와 모델 접근 권한을 확인하세요.
engine-API_MODEL_NOT_FOUND-title = 모델이 없거나 접근 권한이 없습니다.
engine-API_MODEL_NOT_FOUND-hint = LLM API 설정에서 모델 이름을 확인하고 연결을 테스트하세요.
engine-API_ENDPOINT_INVALID-title = API 주소가 잘못되었거나 웹페이지가 반환되었습니다.
engine-API_ENDPOINT_INVALID-hint = API 기본 URL(보통 /v1로 끝남)을 입력하고 끝의 /chat/completions는 제거하세요.
engine-API_CONTENT_FILTERED-title = 문서 일부가 서비스의 콘텐츠 제한에 걸렸습니다.
engine-API_CONTENT_FILTERED-hint = 해당 부분과 서비스 이용 조건을 확인하세요.
engine-LOCAL_SERVICE_UNREACHABLE-title = 로컬 모델에 연결할 수 없습니다.
engine-LOCAL_SERVICE_UNREACHABLE-hint = Ollama 등 로컬 서비스 실행 상태와 기본 URL의 포트를 확인하세요.
engine-NETWORK_CONNECTION_FAILED-title = 서비스 연결 또는 다운로드가 중단되었습니다.
engine-NETWORK_CONNECTION_FAILED-hint = 네트워크, 프록시 및 SSL 설정을 확인하세요.
engine-DISK_OR_FILE_LOCKED-title = 결과 파일을 저장할 수 없습니다.
engine-DISK_OR_FILE_LOCKED-hint = 다른 앱에서 파일을 닫고 여유 공간을 확인하세요.
engine-PDF_RESOURCE_LIMIT-title = PDF 구조가 너무 복잡해 처리 한도를 초과했습니다.
engine-PDF_RESOURCE_LIMIT-hint = PDF를 다시 내보내거나 작은 파일로 나누세요.
engine-ENGINE_SUBPROCESS_CRASHED-title = 번역 엔진이 중지되었거나 통신이 끊겼습니다.
engine-ENGINE_SUBPROCESS_CRASHED-hint = 사용 가능한 메모리와 작업 로그를 확인하세요.
engine-LEGACY_TENCENT_SDK_INCOMPATIBLE-title = Tencent Cloud SDK가 이전 pdf2zh 엔진과 호환되지 않습니다.
engine-LEGACY_TENCENT_SDK_INCOMPATIBLE-hint = 서버 폴더에서 python manage_packages.py doctor 명령으로 확인하세요.
engine-detail = 기술 정보
engine-fingerprint = 오류 식별자
engine-exit = 번역 엔진이 종료되었습니다. 진단 페이지에서 실패한 작업의 로그를 복사하세요.
engine-unknown = 번역에 실패했습니다. 작업 로그를 확인하거나 오류를 복사하세요.
dialog-close = 닫기
dialog-copy = 오류 복사
dialog-open = 로그 및 진단 열기

stage-translating = 번역 중 { $current }/{ $total }
progress-details = 상세 보기
progress-collapse = 접기
progress-monitor = 웹 로그
progress-cancel = 현재 파일 취소
progress-cancelling = 취소 확인 중…
progress-too-late = 저장 중이거나 완료되어 취소할 수 없습니다.
progress-cancel-error = 취소 여부를 웹 로그에서 확인하세요.
progress-elapsed = 경과 { $time }
progress-wait = 엔진 응답 대기 중
effect-references = 참고문헌
effect-tables = 고급 표
effect-math = 수식 호환
effect-references-applied = { $count }개 구절 유지
effect-tables-applied = 텍스트 셀 { $count }개 선택, 표 { $preserved }개 유지
effect-math-applied = 변수 { $count }개 보호, 선 { $rules }개 조정, 글꼴 패턴 { $fonts }개 추가
effect-none = 해당 내용 없음
effect-native = 기본 처리 사용
effect-ocr = OCR 또는 스캔 감지로 비활성화
effect-fuse = 오인식 가능성으로 일반 번역
effect-rotated = 회전 또는 잘린 페이지로 일반 번역
effect-unknown = 엔진 세부 정보 없음
stage-output = 번역 파일 생성 중…
