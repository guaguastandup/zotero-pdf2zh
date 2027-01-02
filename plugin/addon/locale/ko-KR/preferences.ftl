pref-title = Zotero PDF2zh
pref-help = { $name } 버전 { $version } { $time }

pref-config = Zotero PDF2zh 설정
pref-config-basic = PDF2zh 번역 설정
pref-serverip = 서버 주소
pref-engine = 번역 엔진
pref-engine-wenyi-note = Wenyi는 DeepSeek을 사용하는 실험적 엔진입니다. 추가 단계는 필요할 때만 켜세요. 문서가 길면 시간과 토큰이 많이 소요될 수 있습니다.
pref-wenyi-pipeline-title = Wenyi 번역 단계
pref-wenyi-service = 번역 서비스 (현재 DeepSeek만 지원)
pref-wenyi-prompt-genre = 번역 문체
pref-wenyi-prompt-genre-academic =
    .label = 학술
pref-wenyi-prompt-genre-literary =
    .label = 문학
pref-wenyi-book-understanding = 번역 전 문서 전체 분석
pref-wenyi-translation-mode = 세 가지 번역 초안 통합
pref-wenyi-polish = 번역 다듬기
pref-wenyi-review = 문서 전체 검토
pref-wenyi-annotation-alignment = 주석과 링크 위치 맞춤
pref-wenyi-bilingual-order = 대역 순서 (왼쪽부터)
pref-wenyi-target-first =
    .label = 번역 먼저
pref-wenyi-source-first =
    .label = 원문 먼저
pref-service = 번역 서비스
pref-threadNum = 번역 스레드 수
pref-qps = 초당 최대 요청 수 (QPS)
pref-poolSize = 최대 동시 작업 수 (0이면 QPS 사용)
pref-attachment-naming = 첨부 파일 제목
pref-rename = 번역 후 첨부 파일 제목 변경
pref-rename-style = 제목 형식
pref-rename-style-short =
    .label = 짧은 제목 - 서비스 - 유형
pref-rename-style-short-or-prefix =
    .label = 짧은 제목 우선 - 서비스 - 유형
pref-rename-style-prefix =
    .label = 제목 앞부분 - 연도 - 서비스 - 유형
pref-rename-style-full =
    .label = 전체 제목 - 서비스 - 유형
pref-rename-style-custom =
    .label = 사용자 지정 서식
pref-rename-example-shortTitle = 예시　LLM Survey-siliconflowfree-mono
pref-rename-example-shortTitleOrPrefix = 짧은 제목이 없으면 위에서 지정한 단어 수를 사용합니다. 예시　{ $prefix }-siliconflowfree-mono
pref-rename-example-titlePrefix = 예시　{ $prefix }-2024-siliconflowfree-mono
pref-rename-example-fullTitle = 예시　Attention Is All You Need-siliconflowfree-mono
pref-rename-example-custom = 서식 예시　{ $example }
pref-rename-prefix-length = 앞부분 단어 수
pref-rename-template = 제목 서식
pref-showProgress = Zotero에서 번역 진행 상황 표시
pref-skipLastPages = 끝에서 건너뛸 페이지 수

pref-sourceLang = 원문 언어
pref-targetLang = 번역 언어

# pdf1x
pref-babeldoc = BabelDOC 사용 (실험적)
pref-skipSubsetFonts = 글꼴 전체 포함 (표시 오류를 줄일 수 있지만 파일 크기가 커짐)
pref-fontFile = 글꼴 파일 선택
pref-clear =
    .label = 지우기

# pdf2x
pref-ocr = OCR 호환 모드 강제 사용 (권장하지 않음)
pref-autoOcr = OCR 호환 모드 자동 사용
pref-transFirst = 대역 파일에서 번역 먼저 표시 (나란히 볼 때 왼쪽)
pref-next-output = 레이아웃 및 출력 파일
pref-prefer-omni-paper = LaTeX 소스가 있는 arXiv 논문은 OmniPaper 우선 사용
pref-next-content = 표, 수식 및 참고 문헌
pref-next-glossary = 용어집
pref-next-scans = 스캔 문서 및 OCR
pref-next-advanced = 호환성 및 캐시
pref-noWatermark = 워터마크 없이 출력 (이전 엔진용)
pref-fontFamily = 글꼴
pref-dualMode = 대역 표시 방식
pref-pdf1x-config-title = pdf2zh 1.x 설정
pref-pdf2x-config-title = pdf2zh 2.x 설정
pref-dualMode-lr =
    .label = 좌우 배치
pref-dualMode-tb =
    .label = 원문과 번역을 한 페이지씩 번갈아 표시
pref-saveGlossary = 자동 추출한 용어집 저장
pref-disableGlossary = 용어 자동 추출 끄기
pref-glossary-auto-help = 용어 자동 추출은 기본적으로 꺼져 있습니다. 가져온 CSV 용어집은 계속 사용할 수 있습니다. 체크를 해제하면 자동 추출이 켜져 API 사용량과 비용이 늘어날 수 있습니다.

pref-glossary-file-choose = CSV 선택
pref-glossary-file-template = 서식
pref-glossary-file-clear = 제거
pref-glossary-file-help = 서식에 용어를 입력한 뒤 CSV를 선택하세요. 용어는 설정에 저장됩니다. 파일을 수정했다면 다시 가져오세요.
pref-noDual = 대역 PDF(Dual) 생성 안 함
pref-noMono = 번역 전용 PDF(Mono) 생성 안 함
pref-skipClean = 정리 단계 건너뛰기 (호환성 향상)
pref-disableRichTextTranslate = 서식 있는 텍스트 번역 끄기
pref-enhanceCompatibility = 호환성 강화 (정리와 서식 번역을 건너뛰며 번역이 먼저 올 수 있음)
pref-translateTableText = 표 안의 텍스트 번역 (실험적)
pref-skipReferences = 참고 문헌 목록 번역 건너뛰기 (실험적, 본문 인용에는 영향 없음)
pref-prettierTables = 표 레이아웃 개선
pref-onlyIncludeTranslatedPage = 페이지 선택 시 번역한 페이지만 유지

pref-gen = 기본 생성 파일
pref-open = 생성 후 열기
pref-mono = 번역 전용 PDF(Mono)
pref-dual = 대역 PDF(Dual)
pref-mono-cut = 번역만 한 단으로 배치 (모바일용)
pref-dual-cut = 대역 한 단 배치 (모바일용)
pref-crop-compare = 대역 좌우 배치 (세로로 분할 후 결합)
pref-compare = 대역 좌우 배치 (바로 결합)

pref-llmapi-services = 번역 서비스 설정
pref-llmapi-add = 추가
pref-llmapi-remove = 삭제
pref-llmapi-edit = 편집
pref-llmapi-activate = 활성화
pref-llmapi-totop = 맨 위로
pref-check-connection = 연결 확인
pref-open-web-dashboard = 웹 모니터
pref-ignoreCache = 캐시를 무시하고 다시 번역 (추가 요금 발생 가능, 기본값 꺼짐)

pref-mathCompatibility = 수식 호환성 개선 (실험적, 근호·변수·분수선)

pref-wenyi-book-understanding-description = 번역 전 분석에 추가 모델 호출과 시간, 토큰이 필요합니다. 기본값은 꺼짐입니다.
pref-wenyi-translation-mode-description = 여러 초안을 종합하고 다듬기 단계도 켭니다. 시간과 토큰 사용량이 크게 늘어납니다. 기본값은 꺼짐입니다.
pref-wenyi-polish-description = 모델을 추가로 호출해 첫 번역을 다듬습니다. 기본값은 꺼짐입니다.
pref-wenyi-review-description = 번역문을 검토하고 여러 차례 수정할 수 있습니다. 긴 문서는 시간이 오래 걸립니다. 기본값은 꺼짐입니다.
pref-wenyi-annotation-alignment-description = 주석과 링크의 위치를 맞추는 단계를 추가합니다. 기본값은 꺼짐입니다.

pref-rename-template-fields = { $title } 제목 · { $prefix } 앞부분 · { $short } 짧은 제목 · { $author } 저자 · { $year } 연도 · { $service } 서비스 · { $type } 유형. { $count }는 처음 5개 단어입니다.

pref-configure-service = API 설정
pref-more-outputs = 추가 출력 옵션
pref-request-settings = 요청 및 처리 설정
pref-omni-service-config-hint = 선택한 서비스의 설정을 확인하고 활성화하세요.
pref-service-config-hint = 서버에 설정하지 않은 경우 API 키를 설정하고 활성화하세요.
pref-dual-input-hint = 오른쪽 목록에서 선택하거나 왼쪽 칸에 언어 코드나 사용자 지정 서비스 이름을 입력하세요.
pref-next-output-advanced = 고급 출력 설정 (기본값 권장)
pref-llmapi-title = LLM API 설정
pref-llmapi-desc = 번역 서비스 API 키를 추가하세요. 행을 두 번 클릭해 편집하고 활성화하면 위 목록에서 사용할 수 있습니다.
pref-notice-title = 참고
pref-notice-server = 🌷 번역 전 서버를 시작하고 번역 중에는 터미널을 열어 두세요. 플러그인과 서버를 함께 업데이트하세요.
pref-notice-github-label = 🌷 GitHub
pref-notice-gitee-label = 🌷 Gitee
pref-notice-docs-label = 🌷 문서
pref-notice-free = 🌷 이 플러그인은 무료 오픈 소스입니다. 프로젝트 홈페이지에서 커뮤니티 링크를 확인하세요.

pref-ocrConflict = 강제 OCR 사용 시 기존 설정을 유지한 채 고급 표와 수식 호환을 일시 중지합니다. 기본 표 텍스트 번역은 사용할 수 있습니다.

pref-openai-compatible =
    .label = OpenAI 호환
pref-load-error = PDF2zh 설정 일부를 불러올 수 없습니다. 설정 창을 닫았다가 다시 여세요. 문제가 계속되면 도움말 메뉴에서 오류 보고서를 확인하세요.

pref-hymt-local =
    .label = 텐센트 Hy-MT3 (로컬)
pref-hymt-local-note = 처음 번역할 때 Server 컴퓨터의 server/hymt-local/에 약 1.93 GB를 다운로드한 뒤 재사용합니다. API 키나 Ollama가 필요 없습니다. CSV 용어집을 지원하며 자동 용어 추출과 클라우드 전환은 사용하지 않습니다.
pref-hybrid-free-note = Bilibili, 선택한 GLM과 Hy-MT3, Bing 순서로 시도합니다. 오프라인에서는 Hy-MT3만 선택하세요.
pref-index-translate-note = 실험 기능입니다. 추출한 텍스트를 Bilibili에 전송합니다. 키가 필요 없으며 사고 모드는 꺼집니다. 권장값은 3~5 QPS입니다. QPS나 풀 크기가 5를 넘으면 두 값 모두 5와 양수 설정값 중 최솟값으로 제한됩니다. 풀 크기 0은 QPS를 따릅니다.

pref-opencode-go-note = 실험 기능입니다. Go는 코딩용입니다. 문서 번역이 허용되는지 확인하세요. Go 키가 필요하며 할당량을 사용합니다.

pref-pool-local =
    .label = 로컬 Hy-MT3 추가 (최초 약 1.9 GB 다운로드)
pref-pool-flash =
    .label = GLM-4.7-Flash 추가 (활성 Zhipu 키 자동 사용)
pref-hymt-rate-note = 기본 QPS는 10입니다. Pool Size를 0으로 설정하면 자동 조절하고 양의 정수를 입력하면 동시 작업 수의 상한을 정합니다. 여러 PDF가 모델 하나를 공유하며 가용 메모리와 장치 여유에 따라 제한됩니다. Hybrid Free는 최대 3개입니다. 3분간 사용하지 않으면 모델을 해제합니다.

pref-changelog = 변경 내역 및 Server 업데이트
pref-update-both = 플러그인을 업데이트해도 Server는 자동으로 업데이트되지 않습니다. 번역이 끝나면 둘 다 업데이트하세요.
pref-changes-446 = 4.4.6 · API 설정에서 현재 서비스를 자동 선택하고 HTTP 422 연결 진단을 전체 표시합니다. 우클릭 메뉴 정리, 문단 대역 PDF 단단 자르기, TinyTeX 설치 강화 및 /paper 드래그 앤 드롭을 지원합니다.
pref-changes-445 = 4.4.5 · 자주 쓰는 출력 옵션을 위로 옮겼습니다. 선택한 번역 서비스를 바로 설정할 수 있으며 기존 설정과 기능은 유지됩니다.
pref-changes-444 = 4.4.4 · OmniPaper에서 첨부 파일 이름, 원문 언어, 동시 요청 수 및 표 번역 설정을 공유합니다. 참고문헌을 건너뛰고 Zotero에서 재시도를 확인할 수 있습니다.
pref-changes-443 = 4.4.3 · OmniPaper에서 여러 형식의 PDF를 한 번에 생성할 수 있습니다. Zotero에서 요청 설정과 캐시를 관리하세요. Server도 업데이트해 주세요. TeX 글꼴 설치와 누락된 첨부 파일 복구를 개선했습니다.
pref-changes-442 = 4.4.2 · 무료 서비스와 다국어 조판 추가. 중국어 기본 글꼴은 명조체입니다. TeX 준비와 Windows 진단을 개선했습니다.
pref-changes-441 = 4.4.1 · pdf2zh_next에서 LaTeX 소스가 있는 arXiv 논문에 OmniPaper를 우선 사용할 수 있습니다. 기본값은 꺼짐입니다.
pref-changes-440 = 4.4.0 · OmniPaper에서 arXiv 조판과 문단별 대역을 지원합니다. Server도 업데이트하세요.
pref-changes-436 = 4.3.6 · Hybrid Free 장애 전환과 BabelDOC 워밍업 재시도를 강화하고, 표 겹침 및 원문 유지 모드 수정과 DeepSeek Flash 지원을 개선했습니다.
pref-changes-435 = 4.3.5 · Windows에서 Python 인식 문제를 수정하고 Hy-MT3 메모리 관리 및 설정 검사를 개선했습니다.
pref-changes-434 = 4.3.4 · Hy-MT3 로컬 번역을 지원하며 Hybrid Free에 Hy-MT3와 GLM-4.7-Flash를 추가할 수 있습니다.
pref-changes-433 = 4.3.3 · Hybrid Free를 추가하고 Windows에서 진행 표시줄이 반복되는 문제를 수정했습니다.
pref-upgrade-guide = 업데이트 방법
pref-all-releases = 전체 변경 내역

pref-omni-service = OmniPaper 번역 서비스

pref-omni-requests = 요청 및 캐시
pref-omni-timeout = 시간 제한(초)
pref-omni-retries = 재시도 횟수
pref-omni-rpm = RPM (0은 무제한)
pref-omni-tpm = TPM (0은 무제한)
pref-omni-stream = 스트리밍 응답
pref-omni-refresh = 캐시 보기
pref-omni-clear = 선택한 캐시 삭제
pref-quick-shortcut-label = 빠른 설정 단축키
pref-quick-shortcut-reset = 기본값 복원
pref-quick-shortcut-clear = 비활성화
pref-open-quick-config = 빠른 설정 열기
pref-quick-shortcut-note = 기본값은 2키 조합 Alt+P(macOS는 Option+P)입니다. 입력란을 클릭한 뒤 원하는 키 조합을 눌러 변경하거나 Backspace / 비활성화로 끌 수 있습니다.
pref-omni-bilingual =
    .label = 문단별 대역
pref-omni-font = 중국어 글꼴
pref-omni-sans =
    .label = 고딕체
pref-omni-serif =
    .label = 명조체 (기본값)
pref-omni-kai =
    .label = LXGW WenKai
