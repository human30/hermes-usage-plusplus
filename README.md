# Hermes Usage+

Hermes용 사용량·계정 한도 플러그인. 코어 수정 없이 웹 Dashboard의 Usage/Analytics 상단과 별도 **Usage+** 페이지에 표시합니다. Desktop에는 별도 Usage+ 페이지를 제공합니다.

## 기능

Desktop과 웹 Dashboard의 Usage+ 화면은 영어로 표시합니다. 날짜는 기기의 현지 시간대를 따릅니다.

- **7D**, **30D**, **90D**로 사용량 집계 기간을 선택합니다. 상단에는 API 호출 수, 입력·출력 토큰, 공식 단가 기준 환산액이 표시됩니다. 기간을 바꿔도 **Quotas**는 현재 계정의 한도를 표시합니다.
- 모델이 7개 이상이면 **Model or provider**로 모델명, 변형명 또는 제공자를 검색할 수 있습니다. 필터는 모델 목록에만 적용됩니다. **More metrics**를 누르면 결제 방식, 추정 비용, 단가 기준과 속도 표본 등 세부 지표가 표시됩니다.
- **Pricing**을 펼치면 출처별 단가 수와 갱신 시각을 확인할 수 있습니다. 갱신 실패와 누락 단가는 접어 둔 상태에서도 표시됩니다.

- **Model usage**는 제공자와 결제 방식이 달라도 모델당 한 행으로 표시합니다. 여러 제공자를 쓴 모델은 **Show N providers**를 눌러 호출 수, 토큰, 금액, 속도를 비교할 수 있습니다.
- 같은 프로필의 한 세션에서 같은 모델을 여러 제공자로 호출해도 모델의 세션 수는 한 번만 늘어납니다. 각 제공자의 세션 수에는 각각 포함됩니다.
- 같은 이름으로 묶이는 모델도 기록된 모델 ID와 경로별 단가를 먼저 적용한 뒤 API 환산액을 합칩니다. 일부 단가가 없으면 확인된 금액만 부분 합계로 표시합니다. 실제 청구액과 추정 비용은 각 항목의 모든 금액이 확인된 경우에만 합산합니다.
- 관측된 캐시 적중률: `cache_read / (uncached_input + cache_read + cache_write)`
- 설치 후 측정되는 처리속도: `sum(output_tokens) / sum(API request seconds)`. 측정 기록이 없는 모델은 **No data**으로 표시하며, 다른 경로에서 측정했거나 여러 경로가 섞여 제공자를 특정할 수 없는 속도는 참고값으로 구분합니다.
- 실제 청구액, Hermes 기록의 추정 비용, 최신 공식 단가의 **API 환산 참고액**을 분리
- **Quotas**에서 제공자별 한도와 잔여량, 초기화까지 남은 시간을 한 줄씩 확인합니다. 막대는 남은 비율을 나타냅니다. **Details**를 펼치면 정확한 현지 초기화 시각, 사용률, 범위, 출처와 수집 시각을 볼 수 있습니다.
- 남은 시간은 화면에서 계산하며 마지막 1분은 초 단위로 표시합니다. 초기화 시각이 되면 계정 정보만 다시 조회합니다. 기한이 지난 값은 **Updating**, 잔여량이나 시각이 없으면 **Unknown**, 별도 초기화 일정이 없는 잔액은 **—**로 표시합니다. 한도 주기로 초기화 시각을 추정하지 않습니다.
- 조회 불가·미지원·실패 계정은 숨기고, 표시할 계정이 없으면 해당 영역도 숨김. 한 제공자에 계정이 여럿이면 실패한 계정도 **Unavailable**로 표시
- 경유 제공자/결제 방식 미확인 또는 단가 누락 시, 식별된 모델 원제공자의 공식 API 단가로 참고 환산
- 가격 출처 열·링크·버전 문구를 화면에서 제거하고, 검증용 출처·단가 metadata는 backend에 보존
- 공식 가격 자동 수집과 source별 정상 확인 시각, 갱신 오류, 가격 적용 범위
- 측정 기준·주의 문구는 표와 카드 사이에 끼우지 않고 화면 최하단 **Usage notes** 섹션에 모아 표시. 데이터 조회 상태(불러오는 중·오류·오래된 데이터)만 상단에 남김

## Install from Git — 권장 설치 방법

Hermes Agent 1.0.7의 기본 화면에서는 **Hermes Market → Plugins**로 이동한 뒤 **+ (Install from Git)**를 눌러 아래 주소를 붙여 넣으세요. 이전 버전에서는 **Capabilities → Plugins → Install from Git**을 사용하세요.

```text
https://github.com/human30/hermes-usage-plusplus.git
```

이 저장소는 **Agent + Desktop 통합 패키지**입니다. 별도 빌드나 파일 복사가 필요하지 않습니다. Windows Hermes Desktop v0.22.2에서 화면과 실제 backend 조회를 확인했습니다.

1. 설치 대화상자가 저장소를 검사할 때까지 기다립니다.
2. **Agent와 Desktop을 모두 선택**하고, Agent를 설치할 연결·프로필이 맞는지 확인합니다.
3. 설치 후 활성화 옵션을 선택하고 설치를 승인합니다. Node 패키지는 개발용 미리보기와 테스트에서만 사용합니다. 플러그인 설치 중 Node 의존성을 설치할지 묻는다면 건너뛰어도 됩니다.
4. **Hermes Market → Plugins → Installed**에서 `usage`를 검색합니다. 이전 버전에서는 **Capabilities → Plugins → Filters → Installed**를 여세요.
5. **Usage+ 카드의 제목**을 눌러 상세 화면을 엽니다. **Desktop** 스위치를 켜세요. Agent 스위치가 보이면 해당 프로필의 Agent도 켭니다. Agent 이름만 표시되는 버전에서는 아래 CLI로 설치 상태를 확인할 수 있습니다.
6. 왼쪽 사이드바의 **Usage+**를 엽니다. 7일·30일·90일 선택과 새로고침을 사용할 수 있습니다.

> Desktop의 활성화 선택은 현재 앱이나 브라우저에 저장됩니다. 통합 패키지 설치와 Agent 활성화가 끝나도 Desktop 스위치가 꺼져 있을 수 있습니다. 다른 브라우저나 기기에서 사이드바 메뉴가 보이지 않으면 **Usage+ → Desktop**을 확인하세요.

### Safari와 원격 연결

Safari에서 Hermes Webapp을 열면 Desktop과 같은 메뉴를 사용할 수 있습니다. 기존 웹 Dashboard에서는 **Usage+** 탭을 여세요. Safari 웹 앱에 저장한 주소가 원격 서버를 가리킨다면 해당 서버가 실행 중이고 그곳의 Agent에 플러그인이 설치되어 있어야 합니다. 로컬 Agent에 설치한 플러그인은 원격 서버에 자동으로 복사되지 않습니다.

### 저장소 접근 확인

터미널에서 다음 명령으로 저장소 접근 여부를 확인할 수 있습니다.

```powershell
git ls-remote https://github.com/human30/hermes-usage-plusplus.git HEAD
```

명령이 commit SHA를 반환하면 저장소에 접근할 수 있습니다. 원격 backend를 사용한다면 Desktop 기기와 Agent 서버가 각각 GitHub에 연결될 수 있어야 합니다. 서비스별 계정 한도 조회에 필요한 Hermes의 기존 서비스 인증은 저장소 다운로드 인증과 별개이며, 토큰을 저장소 URL이나 채팅에 붙여 넣지 마세요.

### 다른 PC / Mac에서 원격 Windows backend에 연결하는 경우

- **Agent**는 데이터가 있는 gateway 서버·프로필에 설치합니다.
- **Desktop**은 지금 화면을 여는 각 기기에 설치합니다.
- Windows 서버에 Agent가 이미 설치되어 있다면 다른 기기의 Install from Git에서는 **Desktop만 선택**할 수 있습니다. 기존 Agent를 강제로 덮어쓸 필요가 없습니다.
- 다른 기기에서도 상세 화면의 Desktop 스위치를 켜야 합니다. 화면 파일만 설치하고 Agent backend가 없거나 꺼져 있으면 조회할 수 없습니다.
- 가격 갱신 예약 작업은 **Agent 서버에서 별도로 설정**합니다. Git 설치만으로 Windows 예약 작업을 자동 등록하지 않습니다.

### CLI로 Agent 설치

Hermes가 설치된 서버의 터미널에서 실행합니다. 이 명령만으로 다른 기기의 Desktop UI까지 설치되지는 않습니다.

```powershell
hermes plugins install https://github.com/human30/hermes-usage-plusplus.git --enable
hermes plugins doctor usage-plus
```

설치되어 있지만 Agent가 비활성 상태라면 `hermes plugins enable usage-plus`를 실행하세요. `doctor`는 플러그인을 불러오고 훅을 등록할 수 있는지 검사합니다.

웹 Dashboard는 새로고침하면 Usage/Analytics 상단과 Usage+ 탭에서 사용할 수 있습니다. Desktop 메뉴가 안 보이면 Plugins 화면에서 **Rescan**이 제공될 때 다시 검색한 뒤 Usage+ 상세 화면을 확인하세요. 플러그인 활성화는 앱/gateway 전체 재시작 없이 가능합니다.

## Google AI Ultra 월간 할당량

Hermes의 Google AI Ultra에 로그인하면 **Quotas → Google AI Ultra → Monthly (Hermes)**에서 월간 잔여율과 초기화까지 남은 시간을 확인할 수 있습니다. **Details**에는 정확한 현지 초기화 시각과 Google이 제공한 모델별 사용 비중이 표시됩니다. 비중은 이미 사용한 양을 모델별로 나눈 값입니다.

Hermes에서 활성 로그인을 확인한 뒤 Google 제공자의 한도 조회 기능을 사용합니다. 이 기능을 지원하는 Hermes와 Google 플러그인이 필요합니다. Antigravity CLI 설치, Google 모델 선택, 이전 대화 기록은 필요하지 않습니다. 화면을 열거나 **Refresh**를 누르거나 월간 한도가 초기화될 때 조회합니다. 다른 제공자의 5분 주기 갱신 중에는 마지막 월간 조회 결과를 유지합니다.

### Muse Code 한도와 OpenGateway 잔액

두 항목은 각 Hermes 플러그인이 읽은 값을 표시합니다. 플러그인이 없거나 이전 버전이면 항목이 나타나지 않습니다. 조회에 모델 호출 비용은 들지 않습니다.

- **Muse Code**: [hermes-muse-code](https://github.com/human30/hermes-muse-code)가 읽은 5시간·주간 한도의 잔여율과 초기화 시각을 표시합니다. 값은 Hermes에서 Muse가 답할 때 Meta가 함께 보내며, 같은 계정으로 로그인한 Muse Code CLI(1.4.13 이상)가 있으면 `muse usage`로도 조회합니다. 15분이 지난 값은 막대로 그리지 않고 측정 시각과 함께 글로 표시합니다.
- **OpenGateway**: [hermes-opengateway](https://github.com/human30/hermes-opengateway)가 읽은 달러 잔액과 API 키의 지출 한도를 표시합니다. Hermes 1.1.0 이상이 필요합니다. 그 플러그인의 `full_balance_usd`를 정해 두면 잔액 옆에 막대가 함께 나타납니다.

## Google Antigravity 할당량

Agent가 실행되는 기기에서 Google Antigravity CLI에 로그인한 상태로 `agy usage --json`을 실행할 수 있으면 Usage+가 해당 계정의 할당량을 조회합니다. Hermes에서 아직 모델을 사용하지 않은 경우에도 **Refresh**을 누르면 **Google Antigravity** 항목이 나타납니다. Gemini와 Claude·GPT의 5시간 한도와 주간 한도는 각각 표시합니다. 초기화 시각을 받지 못한 항목은 **Unknown**으로 남깁니다.

- 로그인 상태는 `~/.gemini/antigravity-cli/antigravity-oauth-token` 파일의 존재로 감지합니다. CLI가 인증과 Google 조회를 처리합니다. Usage+는 이 조회를 위해 토큰을 복사하거나 모델에 프롬프트를 보내지 않습니다.
- 실행 파일은 `~/.local/bin/agy`(Windows에서는 `agy.exe`) 또는 macOS와 Linux의 `/opt/homebrew/bin`, `/usr/local/bin`, `/usr/bin`에서 찾습니다. 자동 조회 결과는 5분간 재사용하며 수동 새로고침에서는 다시 조회합니다.
- `~/.local/state/agy-pool/state.json`이 있는 기기는 기존 풀 정보를 우선합니다. 풀과 별도 CLI의 로그인 계정을 섞지 않습니다. 원격 서버에 연결했다면 원격 Agent의 계정 정보가 표시됩니다.
- 이 항목은 Antigravity의 모델별 사용 한도를 다룹니다. Google AI Studio의 프로젝트별 API 한도나 Google 계정 저장 공간을 포함하지 않습니다. [Google의 모델 할당량 안내](https://antigravity.google/docs/cli/commands/usage/)에서 기준을 확인할 수 있습니다.

## 공식 가격표 초기화 및 수동 갱신

Agent가 설치된 기기에서 플러그인 디렉터리로 이동해 실행합니다. macOS와 Linux에서는 환경에 따라 `python3`을 사용하세요.

```sh
python pricing_maintenance.py --home ~/.hermes --json
```

다른 프로필은 해당 홈 경로를 지정하세요. 이 명령은 공개 단가를 가져와 가격표와 적용 범위 보고서를 저장합니다. 가격을 확인하지 못한 모델과 실패한 출처는 보고서에서 확인할 수 있습니다. 화면의 **Refresh**는 사용량과 계정 정보를 즉시 다시 조회합니다. 가격표 갱신은 수동 명령이나 별도로 설치한 예약 작업이 담당합니다.

## 공식 가격 자동 갱신 (Linux / systemd)

플러그인 디렉터리에서:

```sh
./scripts/install-schedule.sh            # 기본 06:15, 현재 사용자, --python/--at/--no-enable 지원
systemctl --user start usage-plus-prices.service
systemctl --user list-timers usage-plus-prices.timer
journalctl --user -u usage-plus-prices.service -n 20
```

`OnCalendar` 매일 1회 + `Persistent=true`(꺼져 있던 동안 놓친 실행 보정) + `RandomizedDelaySec=300`. 실행 사용자 권한만 쓰고 PC를 깨우지 않으며 LLM 호출은 없습니다. 서비스는 `pricing_maintenance.py --all-homes`로 **기본 home과 모든 profile 중 플러그인이 설치된 곳**(`plugins/usage-plus` 폴더가 있는 곳)을 갱신·검증하고, 각 home에 `cache/usage-plus/coverage.json`(0600)을 남깁니다. 사용 모델 중 단가를 찾지 못한 모델이 하나라도 있으면 종료 코드 1로 실패하므로 `systemctl --user status`/journal에 즉시 드러납니다. 특정 프로필을 점검하려면 위의 수동 명령에 `--home`을 지정하세요. `--no-enable`은 유닛 파일만 설치하고 현재 타이머의 활성 상태는 변경하지 않습니다. 단위 파일은 `scripts/systemd/` 템플릿에서 렌더링되며, 이 플러그인 소유가 아닌 unit은 덮어쓰지 않습니다.

## 공식 가격 자동 갱신 (Windows)

플러그인 디렉터리에서:

```powershell
.\scripts\install-schedule.ps1
Start-ScheduledTask -TaskName Hermes_UsagePlus_Prices
Get-ScheduledTaskInfo -TaskName Hermes_UsagePlus_Prices
```

기본 실행: 매일 **06:15, PC의 로컬 시간**, 사용자 로그인 시. 놓친 실행은 StartWhenAvailable로 처리합니다. 로그인된 사용자 권한으로만 실행하며 PC를 깨우지 않습니다. LLM 호출·추론 비용은 없습니다. 다른 프로필은 별도 `-TaskName`을 지정하세요. 가격 출처를 하나도 갱신하지 못하면 작업이 종료 코드 1로 실패하며, 마지막 정상 가격은 유지됩니다. 실행 결과와 출처별 오류는 실패한 경우에도 `cache\usage-plus\last-scheduled-refresh.json`에 남습니다. Hermes Python 설치 경로가 바뀌면 설치 스크립트를 다시 실행하세요.

가격 소스:
- [Nous 공식 models API](https://inference-api.nousresearch.com/v1/models)
- [OpenRouter 공식 models API](https://openrouter.ai/api/v1/models)
- [OpenAI 공식 pricing](https://developers.openai.com/api/docs/pricing)
- [Anthropic 공식 pricing](https://platform.claude.com/docs/en/about-claude/pricing)
- [Z.ai 공식 pricing](https://docs.z.ai/guides/overview/pricing) — `glm-5.3-flash`
- [StepFun 공식 pricing](https://platform.stepfun.ai/docs/en/guides/pricing/details) — Step 5, Step 5 Preview, 3.7 Flash, 3.5 Flash/2603, 1o Turbo Vision
- [Meta 공식 pricing](https://dev.meta.ai/docs/pricing-rate-limits) — Muse Spark 1.1/1.2/1.3 Standard, 1.2/1.3 Contributor, Muse Wonder 1.0, Ember 1.0/1.1
- [DeepSeek 공식 pricing](https://api-docs.deepseek.com/quick_start/pricing/) — Flash/Pro의 PEAK 참고 단가
- [OpenCode Console 공식 pricing](https://opencode.ai/v2/docs/console/models/) — OpenCode 경로 우선; Go는 Console API 참고액이며 구독 청구액 아님
- [Hive 공식 pricing](https://thehive.ai/pricing) — Hive 경로의 게시된 활성 단가; 취소선 정가와 구분. 리브랜딩으로 `deploy.com/pricing`(공식 301)으로 이동했으며, 매 갱신마다 원 도메인의 리다이렉트를 재확인합니다
- [River 공식 pricing endpoint](https://console.river.ai/api/public/pricing) — River 경로의 게시 단가(공식 pricing 페이지가 그대로 렌더링하는 표); `deepseek-ai/…`, `zai-org/…` 등 계약 ID 그대로
- [Google Gemini 공식 pricing](https://ai.google.dev/gemini-api/docs/pricing) — Gemini 4 Argon·Carbon, Helium, 3.8/3.6 Flash, 3.5/3.1 Flash-Lite, 3.1 Pro Preview, 3 Flash Preview, 2.5 Pro/Flash/Flash-Lite의 Standard 텍스트 단가
- [Upstage Solar Mini 4](https://console.upstage.ai/docs/models/solar-mini-4)와 [4.5](https://console.upstage.ai/docs/models/solar-mini-4-5) — 고정 버전과 새 버전으로 연결되는 별칭을 구분

정해진 parser로만 읽습니다. 문서 형식이 바뀌거나 실패하면 source별 마지막 정상 가격과 원래 확인 시각을 유지합니다. 가격이 없으면 **Unknown**입니다. 정확한 지원 범위와 단가 조건은 [README-pricing.md](README-pricing.md)를 참고하세요.

## 범위와 한계

- 7/30/90일은 **그 기간에 시작한 세션의 생애 누적값**입니다. 그 기간 중의 모든 소비량 또는 일별 청구 명세가 아닙니다. Hermes 외부 호출은 사용량 집계에 포함되지 않습니다.
- 공식 가격은 현재의 기본 구간 참고 단가입니다. 과거 가격, long-context·Fast·Batch·지역 요율·도구 비용을 재구성하지 않습니다. cache TTL도 source의 명시된 기본 조건만 적용합니다.
- 유료 경로는 해당 제공자의 공식 단가를 우선하며, 무료·가격 미공개 경로는 모델 원제공자의 공식 API 단가로 환산합니다. `900k` 같은 GPT context variant, Fast variant, Gemini effort variant는 정확히 게시된 별도 단가가 없으면 표준 모델 참고가를 사용합니다. 원래 모델명과 실제 청구액(무료 0 포함)은 변경하지 않습니다.
- 미확인 모델은 환산 합계에서 제외하며 부분 합계로 표시합니다. 구독의 API 환산액은 실제 청구액이나 환급 가능한 금액이 아닙니다.
- 속도는 첫 토큰 대기까지 포함하며 순수 decode 속도가 아닙니다. 속도는 provider/model 전체 표본 기준이며 billing mode별 측정이 아닙니다. 제공자별 상세 행에서 각 제공자의 측정값을 확인할 수 있습니다.
- 과거 캐시 0은 미보고일 수 있어 0%로 단정하지 않습니다. 과거 속도를 소급 생성하지 않습니다.
- DeepSeek 원제공자 환산은 **PEAK 단가 기준 참고액**입니다. 사용 시간대·중국 공휴일을 소급 적용한 실제 청구액이 아닙니다. 날짜 없는 V4.1-Flash는 현재 공식 표의 같은 generation 참고 단가를 사용하며, 다른 날짜·generation 모델로 임의 치환하지 않습니다.
- 계정 adapter: Nous, OpenAI Codex, Anthropic, OpenRouter, OpenCode Go, Muse Code, OpenGateway, Google AI Ultra, Google Antigravity. 실제 가용성은 인증과 서비스 응답에 따라 다릅니다. 현재 선택된 credential 기준이며, OpenAI Codex만 예외로 pool에 있는 ChatGPT 계정을 모두 표시합니다. 어느 쪽도 계정끼리 한도를 합산하지 않습니다.
- **OpenAI Codex 다중 계정**: pool에 서로 다른 계정이 둘 이상이면 계정마다 한 항목씩 credential 라벨과 함께 표시합니다. 같은 계정·사용자로 여러 번 로그인했다면 한 번만 표시합니다. **Active**는 새 대화가 사용할 계정이며, 선택 방식이 `random`이거나 Hermes가 1.0.5보다 오래되어 미리 알 수 없으면 표시하지 않습니다. 로그인이 만료되었거나 조회에 실패한 계정은 **Unavailable**로 남고 다른 계정에는 영향을 주지 않습니다. 여러 계정을 조회할 때는 저장된 access token을 읽기만 하며 갱신·선택·순서 변경을 하지 않습니다. 만료된 로그인은 Hermes가 그 계정을 다시 사용하거나 다시 로그인하면 표시됩니다. 라벨이 이메일이나 계정 ID이면 `Account 1`처럼 번호로 표시합니다. Hermes 1.0.4 이상에서 지원하며, 계정이 하나이거나 필요한 기능이 없는 버전이면 기존처럼 한 항목만 표시합니다.
- Antigravity (`agy-gw`)는 로컬 pool 상태만 읽습니다. `gemini-5h`/`3p-5h`와 `gemini-weekly`/`3p-weekly` 등 명시된 버킷의 잔여량·reset을 각각 표시합니다. 모델별 쿼터를 5시간·주간 값으로 복제하지 않으며, 기간 정보가 없으면 **모델 쿼터 (기간 미확인)**로 표시합니다. 로컬 cache에 없는 기간별 한도를 얻기 위한 추가 네트워크 조회는 하지 않습니다.
- Infron, Hive 등 검증된 balance adapter가 없는 서비스의 계정 한도는 표시하지 않습니다. 사용량 행 자체는 보존합니다. 공식 단가로 API 참고액만 계산하며 실제 청구액은 바꾸지 않습니다. 가격표·모델 대응·필수 cache 단가가 확인되지 않으면 환산 합계에서 제외합니다.

## 안전 구조

API handler는 async이며 SQL·계정 HTTP 요청은 별도 일회성 Python 프로세스에서 실행합니다. 같은 프로필에서 동시에 들어온 동일 조회는 한 작업으로 처리하며 동시에 실행하는 작업은 2개로 제한합니다. 초기 화면에서 기간을 연속으로 바꾸면 추가 조회 2건까지 최대 6초간 대기합니다. 실행을 시작한 작업은 30초를 넘기면 종료합니다. 정상 응답은 조회를 시작한 시각부터 사용량 55초, 계정 자동 조회 290초간 재사용하며 다시 조회하다 실패하면 마지막 정상값과 경고를 표시합니다. 화면의 자동 갱신 주기(60초·300초)보다 짧게 두어 매번 새 값을 읽습니다. 웹 Dashboard는 탭이 가려진 동안 자동 갱신을 멈추고 다시 보이면 한 번 갱신합니다. UI에는 React error boundary가 있습니다.

페이지를 열면 마지막으로 성공한 조회 결과를 먼저 보여 주고, 새 값이 도착하면 부분별로 바꿉니다. 저장된 값을 보여 주는 동안에는 `Showing saved data from <저장 시각>`이 표시되고 숫자가 흐려집니다. 새 조회가 실패하면 저장된 값이 오래되었다는 경고가 남습니다. 결과는 프로필별 `cache/usage-plus/last/`에 기간(7·30·90일)과 계정별로 파일 하나씩만 두며, 화면에 필요한 숫자와 이름만 소유자 전용 권한으로 저장합니다(Windows에서는 폴더의 기존 권한을 따릅니다). 로그인에 묶인 Google AI Ultra 한도는 저장하지 않습니다. 손상되었거나 형식이 다르거나 7일이 지난 파일은 무시합니다. 이 폴더는 언제든 지워도 되며 다음 조회 때 다시 만들어집니다.

원본 `state.db`는 읽기 전용이며 메시지 본문을 검색하지 않습니다. 별도 `cache/usage-plus/metrics.db`에는 session/request 식별자, 모델/provider, 시간·token 숫자만 기록합니다. prompt/response/URL/key는 저장하지 않습니다. 기록을 프로필별로 모아 쓰고 DB당 최근 표본을 최대 50,000개까지 보관합니다.

공개 저장소에는 소스·문서·합성 테스트 데이터만 포함합니다. 사용자의 인증 파일, 대화 DB, 실제 사용량·잔액 응답, 가격 캐시, 로그, 백업은 포함하지 않습니다. 실행 시 사용자 데이터는 각 설치 환경에서 처리하며, 공식 가격 문서 조회와 Hermes 계정 어댑터 및 Antigravity CLI의 서비스 조회 외에 개발자 서버로 전송하는 기능은 없습니다. `.gitignore`는 일반적인 인증 파일·키·로컬 데이터 경로를 제외하지만, 이미 추적된 파일이나 과거 커밋의 민감정보를 자동으로 제거하지는 않습니다.

이것은 OS 보안 sandbox가 아닙니다. 메모리·CPU 고갈에 대한 하드 제한은 없으므로 장애 가능성 0을 보장하지 않습니다. 프로필의 전역 `plugins.isolation` 설정은 변경하지 않습니다.

## 검증

GitHub 저장소를 대상으로 Hermes의 실제 `probePluginRepo`에서 **Agent + Desktop** 탐지를 확인했습니다. 별도 임시 디렉터리에 `installDesktopPluginFromGit`으로 Desktop을 설치하고 원본 UI 파일·통합 패키지 marker를 확인했으며, 격리된 `HERMES_HOME`에서 CLI Agent 신규 설치와 `hermes plugins doctor`도 통과했습니다. 이 설치 검증은 기존 운영 설정을 덮어쓰지 않습니다. macOS용 Hermes Agent 1.0.7에서도 임시 프로필에 두 구성 요소를 Git으로 설치하고, 앱 내장 Python과 실제 Dashboard에서 기간 변경, 새로고침, 제공자별 합계를 확인했습니다. 사용자 환경마다 저장소 접근과 서비스별 인증이 필요합니다.

```powershell
python -m unittest discover -s ./tests -p 'test_*.py' -v
bun install --frozen-lockfile
bun run test
bun run lint
bun run build
hermes plugins doctor usage-plus
```

가격 우선순위: **해당 provider의 공식 카탈로그 단가 → (없으면) 모델 소유자의 공식 API 단가**. 어느 쪽으로도 단가를 확인하지 못한 모델은 화면에서 `미확인`으로 남고, 일일 감사가 그 목록을 실패로 보고합니다. Gemini는 추론 단계별 경로명(`-low`, `-high`, `-xhigh` …)이 같은 모델·같은 단가이므로 제공자별 한 행으로 합쳐 표시하고 원래 이름은 `변형 통합:` 줄에 남깁니다. 같은 이유로 **하나의 제공자 안에서 대소문자만 다른 표기**(`deepseek-ai/DeepSeek-V4.1-Flash-1017` ↔ `deepseek-ai/deepseek-v4.1-flash-1017`)와 **여러 billing mode**(`chat_completions`, `subscription_included` …)도 한 행으로 합치며, 표시 이름은 접미사 없는 원래 모델명을 우선합니다.

Python 테스트는 Hermes 환경 또는 FastAPI와 HTTPX를 설치한 별도 Python 환경에서 실행할 수 있습니다. 계정 연동과 `hermes plugins doctor`는 Hermes를 설치한 환경에서 확인하세요. Windows 예약 작업 테스트는 Windows에서, systemd 설치 테스트는 POSIX에서 실행합니다.

UI 테스트와 미리보기는 이 저장소의 의존성을 사용합니다. CI는 Node.js 24와 Bun을 사용합니다. 빌드 후 `bun run preview --host 127.0.0.1`로 여는 화면은 합성 데이터로 동작합니다. 필요하면 `HERMES_CORE_DIR`로 UI 테스트에 사용할 Hermes 소스 경로를 지정할 수 있습니다.

Hermes의 `plugins validate`는 현재 계정 어댑터, 자식 프로세스 환경, 보조 단가 조회에 사용하는 내부 모듈을 경고로 표시합니다. Hermes를 업그레이드할 때는 `doctor`와 함께 사용량·계정 조회 및 가격표 갱신을 확인하세요.

## 비활성화 / 롤백

```powershell
hermes plugins disable usage-plus
Disable-ScheduledTask -TaskName Hermes_UsagePlus_Prices
```

```sh
systemctl --user disable --now usage-plus-prices.timer
```

Desktop UI도 Plugins에서 끄세요. 이후 plugin 폴더를 옮겨 보관할 수 있습니다. 원본 대화 DB와 기존 플러그인 설정을 제거하지 않습니다. `cache/usage-plus`는 별도 선택적 로컬 데이터이며 저장소에 포함하지 않습니다.
