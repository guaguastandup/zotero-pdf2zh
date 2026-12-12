<div align="center">

![Zotero PDF2zh](../favicon@0.5x.svg)

<h2 id="title">Zotero PDF2zh</h2>

[![zotero target version](https://img.shields.io/badge/Zotero-7--11-blue?style=flat-square&logo=zotero&logoColor=CC2936)](https://www.zotero.org/download/)
[![Using Zotero Plugin Template](https://img.shields.io/badge/Using-Zotero%20Plugin%20Template-blue?style=flat-square&logo=github)](https://github.com/windingwind/zotero-plugin-template)
![Downloads release](https://img.shields.io/github/downloads/guaguastandup/zotero-pdf2zh/total?color=yellow)
[![License](https://img.shields.io/github/license/guaguastandup/zotero-pdf2zh)](https://github.com/guaguastandup/zotero-pdf2zh/blob/main/LICENSE)

Zotero에서[PDF2zh](https://github.com/Byaidu/PDFMathTranslate)와[PDF2zh_next](https://github.com/PDFMathTranslate/PDFMathTranslate-next)를 사용하여 PDF 번역 수행

버전 v4.3.0 | [이전 버전 v2.4.3](https://github.com/guaguastandup/zotero-pdf2zh/tree/archive/v2.4.3/2.4.3%20version)

**📝 사용 가능한 언어:** [English](README.en.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Italiano](README.it.md) | [Français](README.fr.md)

> **참고:** 이 번역은 AI로 생성되었으며 부정확한 정보가 포함될 수 있습니다. 가장 정확한 정보는 [원본 중국어 버전](../README.md)을 참조하십시오.

</div>

> 4.3.0은 Python 3.12의 `pdf2zh_next 2.10.2 + BabelDOC 0.8.2` 조합을 지원하며, 4.2.0은 BabelDOC 0.7.1을 사용합니다. 포함된 Start-Server와 관리 환경 업데이트 기능을 사용하세요. 시작 후 백그라운드에서 캐시를 검증하고 없거나 손상된 리소스만 다운로드합니다. 번역 API는 호출하지 않습니다. [호환성 안내(영어)](../docs/en/guide/babeldoc-0.8.2.md).

# 플러그인 사용 방법

이 가이드에서는 Zotero PDF2zh 플러그인의 설치 및 구성에 대해 설명합니다.

❓ 도움이 필요하신가요?

- FAQ로 이동: [자주 묻는 질문](#자주-묻는-질문faq)
- [GitHub Issues에서 질문하기](https://github.com/guaguastandup/zotero-pdf2zh/issues)
- [현재 QQ 그룹](../README.md#community)

# 설치 가이드

**Agent에게 복사해 보낼 메시지**

> <https://zotero-pdf2zh.github.io/en/guide/agent-install.html>에 따라 Zotero PDF2zh 설정을 도와주세요. 기존 설치를 확인하고 운영체제에 맞는 Start-Server 파일로 실행한 뒤 Zotero의 연결 주소를 확인해 주세요. 서비스는 함께 선택하고 필요한 API 키는 제가 직접 입력하겠습니다. 제가 한 페이지 번역을 시작할 때까지 기다렸다가 첫 다운로드 진행 상황과 번역된 첨부 파일을 함께 확인해 주세요.

## 1단계. 플러그인 설치 및 Server 압축 풀기

1. [Zotero 7~11](https://www.zotero.org/download/)을 설치하고 같은 릴리스에서 [플러그인](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/zotero-pdf-2-zh.xpi)과 [server.zip](https://github.com/guaguastandup/zotero-pdf2zh/releases/latest/download/server.zip)을 다운로드하세요.
2. Zotero에서「도구→플러그인」을 열고 xpi 파일을 드래그하여 설치합니다. 필요한 경우 Zotero를 다시 시작하세요.
3. 쓰기 권한이 있는 폴더에 **압축을 모두 풀고** `server.py`와 `requirements.txt`가 함께 있는 폴더를 여세요.

## 2단계. 로컬 Server 시작

운영체제에 맞는 파일을 더블 클릭하세요. 실행기가 uv, Python 3.12와 Server 의존 패키지를 준비하므로 Python이나 Conda를 미리 설치할 필요가 없습니다.

- **Windows** → `Start-Server-Windows.cmd`
- **macOS** → `Start-Server-macOS.command`
- **Linux** → `Start-Server-Linux.desktop`

Linux에서 실행 허용 메시지가 뜨면 허용하세요. 번역 중에는 터미널을 열어 두세요. 바탕 화면에서 실행하려면 원본 파일은 그대로 두고 바로 가기를 만드세요.

패키지 설치에 실패하면 다른 PyPI 미러를 사용해 다시 시도합니다. BabelDOC 글꼴과 모델은 별도로 다운로드합니다.

<details>
<summary>고급 사용자를 위한 uv 또는 Conda 수동 실행</summary>

환경을 직접 관리하는 경우 압축을 푼 폴더에서 아래 방법 중 하나를 사용하세요. 실행기를 사용했다면 다음 단계로 넘어가세요.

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

### 기본 구성

**`python server.py`로 시작할 때의 기본 옵션:**
- 가상 환경 관리: 활성화
- 환경 도구: 자동 감지 (uv/conda)
- Python 버전: 3.12
- 자동 종속성 설치: 활성화
- 자동 업데이트 확인: 활성화
- 업데이트 소스: gitee
- 포트 번호: 8890
- 미러 소스: 중국과학기술(USTC)

### 일반적인 명령줄 매개변수

| 매개변수 | 설명 | 사용법 |
|----------|-------------|---------|
| 기본 시작 | 기본 구성 | `python server.py` |
| `--port` | 포트 번호 변경 | `python server.py --port=9999` |
| `--check_update` | 자동 업데이트 확인 | `python server.py --check_update=False` |
| `--update_source` | 업데이트 소스 선택 | `python server.py --update_source="github"` |
| `--enable_mirror` | 미러 가속 | `python server.py --enable_mirror=False` |
| `--mirror_source` | 사용자 정의 미러 소스 | `python server.py --mirror_source="URL"` |
| `--enable_winexe` | Windows exe 모드 | `python server.py --enable_winexe=True --winexe_path="PATH"` |

> [!TIP]
> - update_source 선택지: `github` / `gitee` (기본값)
> - mirror_source 기본값: 중국과학기술 미러

### 주의사항

- uv 방식을 사용하는 경우 설치 후 server 폴더를 이동하거나 이름을 변경하지 마세요 (가상 환경 경로에 영향).
- conda 방식을 사용하는 경우 가상 환경은 conda의 envs 디렉토리에 저장되어 server 폴더를 안전하게 이동할 수 있습니다.
- 시작 시 업데이트 확인이 실패하면 네트워크 상황에 따라 업데이트 소스를 전환하세요: `python server.py --update_source="gitee"` 또는 `python server.py --update_source="github"`

</details>

## 3단계. 연결 확인 및 PDF 번역

Zotero → 설정 → PDF2zh에서 Server에 표시된 주소(기본값 `http://127.0.0.1:8890`)로 연결을 확인하고 원본 언어와 번역 언어를 선택하세요.

먼저 `pdf2zh_next`와 API 키가 필요 없는 `siliconflowfree`를 사용해 보세요. 키가 필요한 서비스는 LLM API 설정에서 키를 추가하고 활성화하세요. 짧은 PDF를 우클릭해 **PDF2zh → PDF 번역**을 선택한 다음 같은 항목에 첨부된 번역본을 열어 보세요.

[플러그인 설정 안내(영어)](https://zotero-pdf2zh.github.io/en/guide/settings-reference.html)

## 번역 엔진과 서비스

선택 사항인 [Wenyi](../docs/en/guide/wenyi.md) 엔진은 DeepSeek을 사용합니다. 추가 단계를 활성화하면 시간과 비용이 늘 수 있으니 먼저 몇 페이지를 시험해 보세요.

**번역 엔진 비교**

| 특징 | PDF2ZH (구버전) | PDF2ZH Next (신버전) |
|------|----------------|---------------------|
| **유지 보수 상태** | ❌ 더 이상 활발하게 유지 보수되지 않음 | ✅ 지속적으로 업데이트됨 |
| **번역 속도** | ⚡ 더 빠름 | 약간 느림 |
| **사용자 정의 폰트** | ✅ 사용자 정의 폰트 지원 | ❌ 지원하지 않음 |
| **구성 파일** | `config.json` | `config.toml` |
| **이중 레이아웃** | 기본 이중 레이아웃만 지원 | 좌우/상하의 다양한 모드 지원 |
| **용어집 기능** | ❌ 지원하지 않음 | 자동 추출 및 사용자 CSV 가져오기 |
| **표 번역** | ❌ 지원하지 않음 | ✅ 표 내용 번역 지원 |
| **OCR 호환성** | ❌ 지원하지 않음 | ✅ OCR 호환 모드 및 자동 OCR 지원 |
| **워터마크 제거** | ❌ 지원하지 않음 | BabelDOC 0.7부터는 기본적으로 워터마크를 추가하지 않습니다. |
| **지원 서비스** | 상대적으로 적음 | 더 많은 서비스 지원(무료 siliconflowfree 포함) |
| **상위 프로젝트** | [Byaidu/PDFMathTranslate](https://github.com/Byaidu/PDFMathTranslate) | [PDFMathTranslate-next](https://github.com/PDFMathTranslate/PDFMathTranslate-next) |

> [!TIP]
> 사용자 정의 폰트가 필요하거나 최고 속도가 필요한 경우를 제외하고 **PDF2ZH Next** 엔진 사용을 권장합니다.

- 서비스 제공자에 따라**qps**와**poolsize** 설정
- pdf2zh 엔진의 사용자 정의 폰트

**번역 서비스**

| 서비스 유형 | 서비스 이름 | 설명 |
|--------------|--------------|-------------|
| 무료·설정 불필요 | siliconflowfree | pdf2zh_next |
| 무료·설정 불필요 | bing/google | 공식 기계 번역 |
| OpenAI 호환 서비스 | `openailiked` | 서비스에서 제공한 키와 기본 URL을 사용하세요. |
| API 키 필요 | `silicon` | SiliconFlow |
| 고품질 | deepseek | 번역 품질 좋음, 캐시 메커니즘 있음 |
| 고품질 | aliyunDashScope | 좋은 결과, 신규 사용자 보너스 |

## 번역 옵션

Zotero에서 항목/PDF를 마우스 오른쪽 버튼으로 클릭하고 PDF2zh 번역 옵션을 선택합니다.

옵션:
- **PDF 번역**: 번역된 PDF 생성
- **PDF 자르기**: 모바일 보기를 위해 자르고 결합
- **PDF 비교**: 원본 텍스트와 번역을 나란히 표시
- **자르기 비교**: 이중 열 PDF용

## 업데이트

[릴리스 페이지](https://github.com/guaguastandup/zotero-pdf2zh/releases)에서 플러그인과 Server를 함께 업데이트하세요. 관리되는 엔진 패키지만 따로 업데이트하려면 압축을 푼 폴더에서 Server의 Python으로 실행하세요.

```shell
python update_packages.py
```

# 자주 묻는 질문(FAQ)

### 가상 환경에 대해

**Q: uv/conda 설치에 실패했습니다. 가상 환경을 건너뛸 수 있나요?**

선택한 환경에 Server와 엔진에 필요한 모든 패키지가 이미 설치되어 있는 경우에만 가능합니다. Python만으로는 실행할 수 없습니다.

```shell
python server.py --enable_venv=False
```

### 네트워크에 대해

**Q: 리소스 가져오기 시 네트워크 오류가 발생했습니다?**

실행 중인 Server에 표시된 주소를 확인하세요. 로컬 Server가 여러 개면 연결하려는 URL을 Zotero에 입력하고 연결을 확인하세요. 원격 Server 주소는 직접 입력하세요.

**Q: 번역이 특정 위치에서 멈춥니다?**

A: Server 창을 열어 두세요. 4.3.0에서는 관리 모드로 시작하면 백그라운드에서 리소스를 확인합니다. 4.2.0에서는 첫 번역 때 준비가 시작될 수 있습니다. Windows에서 다운로드가 계속 실패하면 번역 엔진과 BabelDOC 버전에 맞는 `with-assets` 패키지를 사용해 보세요. 같은 계정과 캐시 폴더를 사용하세요.

### 환경에 대해

**Q: DLL 초기화 루틴이 실패했습니다?**

A:
- 오류가 난 DLL과 Python 아키텍처를 확인하고 [환경 안내](https://zotero-pdf2zh.github.io/en/guide/faq/environment.html)를 참고하세요.

### 원격 서비스에 대해

**Q: API 구성 없이 사용할 수 있나요?**

A: siliconflowfree 또는 bing/google과 같은 무료 서비스만 API 없이 작동합니다.

**Q: 토큰 소모가 너무 많습니다?**

실제 사용량은 서비스 대시보드에서 확인하세요. 용어 추출이나 재시도로 사용량이 늘 수 있습니다.

### 플러그인 기능에 대해

**Q: 스캔된 PDF가 감지되었습니다, 번역에 실패했습니다?**

A: 플러그인은 OCR을 제공하지 않습니다. 스캔된 PDF는 다른 도구로 OCR 처리를 먼저 하세요.

### 질문에 대해

**Q: 효과적으로 문제 해결을 하려면?**

[GitHub Issues](https://github.com/guaguastandup/zotero-pdf2zh/issues)에 플러그인과 Server의 버전, 엔진, 서비스, 재현 과정 및 오류 메시지를 남겨 주세요. 로그나 스크린샷을 공유하기 전에 API 키, 토큰, 개인 경로와 문서 내용을 가리세요.

# 감사의 말씀

- @Byaidu [PDF2zh](https://github.com/Byaidu/PDFMathTranslate)
- @awwaawwa [PDF2zh_next](https://github.com/PDFMathTranslate/PDFMathTranslate-next)
- @windingwind [zotero-plugin-template](https://github.com/windingwind/zotero-plugin-template)
- [Immersive Translate](https://immersivetranslate.com) Pro 회원권 제공

# 기여자

모든 기여자분들께 감사드립니다!

<a href="https://github.com/guaguastandup/zotero-pdf2zh/graphs/contributors"> <img src="https://contrib.rocks/image?repo=guaguastandup/zotero-pdf2zh" /></a>

# 지원 방법

💐 무료 오픈소스 플러그인, 여러분의 지원이 개발의 원동력입니다!

- ☕️ [Buy me a coffee (WeChat/Alipay)](https://github.com/guaguastandup/guaguastandup)
- 🐳 [Afdian](https://afdian.com/a/guaguastandup)
- 🤖 [SiliconFlow 초대 링크](https://cloud.siliconflow.cn/i/WLYnNanQ)

# Star History

[![Star History Chart](https://api.star-history.com/svg?repos=guaguastandup/zotero-pdf2zh&type=Date)](https://www.star-history.com/#guaguastandup/zotero-pdf2zh&Date)
