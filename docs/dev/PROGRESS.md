# PROGRESS

단계별 진행 상황과 핵심 수치를 적는다. 이슈는 `ISSUES.md`, 결정은 `DECISIONS.md`, 전략 기록은 `STRATEGIES.md`(quant-researcher 작성 예정)에 있다. 공개 저장소이므로 실제 보유 종목·수량·금액은 적지 않는다.

## 1단계 진단 (2026-10-20)

참여: data-engineer, quant-researcher, evaluation-engineer, risk-engineer(모두 읽기 전용). 기준 커밋은 c8216b6(브랜치 agent-team)이다. 이 단계에서는 코드를 바꾸지 않았다.

### 테스트·린트 기준선
이후 단계에서 "기존 동작·테스트를 깨뜨리지 않는다"를 판단하는 기준이다.

| 항목 | 결과 |
|---|---|
| backend `py -3.11 -m uv run pytest` | 165개 전부 통과, 약 48초 |
| 그중 `tests/test_forecast.py` | 10개 통과, 14.1초 |
| backend `ruff check .` | 통과 |
| backend `ruff format --check .` | 90개 파일 정리됨 |
| frontend `npm test`(vitest 5.0.5) | 파일 4개, 테스트 11개 통과, 2.1초 |

`py -m uv`가 실패하면 ISSUE-032를 참고한다.

### 현재 예측 run의 edge 판정
run `20261020T135115-4514d73e`, 엔진 lightgbm, data_end 2026-10-19, `CONFIGS_TRIED`=2, 비교 6개(Holm m=6). 이 run은 HEAD 코드보다 먼저 학습됐다(ISSUE-003).

| 기간 | 방향(Brier, gbdt 대 climatology) | 방향 홀드아웃 | 범위(pinball, gbdt 대 ewma_t) | 범위 홀드아웃 | edge |
|---|---|---|---|---|---|
| 1d | DM −1.20, p_adj 1.0, 연도 0.4 | DM −0.29, p 0.62 | DM +3.83, p_adj 0.0008, 연도 0.7 | DM +0.83, p 0.20(탈락) | 없음 |
| 1w | DM −2.22, p_adj 1.0, 연도 0.3 | DM −1.45, p 0.93 | DM −1.10, p_adj 1.0, 연도 0.5 | DM −0.43, p 0.67 | 없음 |
| 1m | DM −1.00, p_adj 1.0, 연도 0.3 | DM −0.22, p 0.59 | DM +0.49, p_adj 1.0, 연도 0.6 | DM −0.71, p 0.76 | 없음 |

- 6개 비교 모두 edge가 없다. 지금 규칙대로라면 모든 신호가 '우위 없음'이다.
- 이전 run(`20261020T112557-1629e5bb`, 설정 1)도 모두 edge가 없었고, 방향 DM은 −4.9~−6.2로 더 나빴다.
- 구간: walk_forward 2016-12-31~2025-10-18, 홀드아웃 2025-10-19부터(끝은 기간별로 다름). 행 수는 보유 종목 수를 역산할 단서가 되므로 적지 않는다.
- 참고 지표(판정에는 포함되지 않음): gbdt의 자산군 내 IC는 walk_forward 구간에서 1d/1w/1m 순으로 0.012/0.021/0.039(t 2.96/2.98/3.14)이고, 홀드아웃에서는 0.032/0.060/0.079(t 2.74/2.99/2.34)다. 이 수치를 이미 봤으므로 이를 바탕으로 한 가설은 홀드아웃으로 확인할 수 없다(D-006, D-007).

### 기준선 참고 수치
verifier가 demo.db의 Yahoo 일봉 adj_close로 확인한 단순 보유 최대 낙폭이다(ISSUE-017). 세전, USD 기준이다. 세후·KRW 기준(D-014)은 2단계 백테스트에서 다시 계산한다.

| 기준선 | MDD(시점) | 2021~22년 하락 |
|---|---|---|
| SPY | −33.7%(2020-03-23) | −24.5% |
| BTC-USD | −83.4%(2018-12-15) | −76.6% |

두 기준선 모두 MDD 한도 20%를 넘는다. 그래서 D-015는 변동성을 맞춘 기준선과의 비교를 함께 요구한다.

### 데이터 가용성 요약
`demo.db` 기준이다(Yahoo 공개 시장 데이터). 실제 DB 캐시에는 유니버스 시세가 거의 없다(ISSUE-025). 결측은 시작일부터 마지막일까지 달력 기준으로 셌다(주식은 XNYS 세션, 코인은 매일, KRW=X는 평일).

| 심볼 | 시작 | 봉 수 | 결측 | 비고 |
|---|---|---|---|---|
| SPY, QQQ, IWM, DIA, 섹터 ETF(XLC·XLRE 제외), 대형주 30 | 2015-01-02 | 2,966 | 0 | ~2026-10-19 |
| XLC / XLRE | 2018-06-19 / 2015-10-08 | 2,095 / 2,773 | 0 | XLRE는 거래량 0인 날 5일 |
| BTC-USD | 2015-01-01 | 4,311 | 0 | 10-19 미완성 봉(ISSUE-002) |
| ETH, XRP-USD | 2017-11-09 | 3,268 | 0 | 10-19 미완성 봉 |
| SOL-USD | 2020-04-10 | 2,385 | 0 | 10-19 미완성 봉 |
| 기타 COINS 11종(AVAX 포함) | 2015-01-01~2020-08-20 | 2,221~4,310 | 10종은 1, AVAX만 70 | 모두 10-19 누락(ISSUE-010, Yahoo 일시 누락 때 동기화). AVAX는 그 외 2020-07-15~09-21 69일 결측 |
| FALLEN_COINS 10종 | 캐시 없음 | | | Yahoo에서는 받아짐(07:36 UTC 재요청 때 10-19까지, 1,989~3,267봉) |
| KRW=X | 2015-01-01 | 3,071 | 평일 8일 | 주말 없음, 범위 밖 종가 274봉(ISSUE-021, 023) |
| ^VIX / ^VIX3M | 2015-01-02 | 2,968 / 2,966 | 0 | VIX 10-19 OHLC 0, 휴장일 봉 2 |
| DX-Y.NYB / ^TNX | 2015-01-02 | 2,968 / 2,965 | 2 / 1 | DXY 휴장일 봉 3 |
| 업비트 KRW-BTC/ETH/XRP/SOL | 2021-10-20 | 1,827 | 0 | 5년치만 받아 둔 상태 |

### 이슈 현황
`ISSUES.md`에 33건을 등록했다. 심각도별로 치명 1, 높음 11, 중간 14, 낮음 7이다. 상태는 미해결 29건, 보류 3건, 결정됨 1건(ISSUE-016, D-014)이다. verifier가 같은 날 검증해 "조건부 통과"로 판정했다(`VERIFICATION.md`). 치명·높음 12건은 모두 재현하거나 코드로 확인했고, 완전히 반박된 이슈는 없다. 문서 수정 요청 16건은 모두 반영했다.
- 치명:
  - ISSUE-001: `final_only`가 저장 시각을 보지 않는다.
- 높음:
  - ISSUE-002: 미완성 봉이 캐시에 남아 현재 모델 학습에 쓰였다. 캐시는 다음 동기화에서 스스로 고쳐지므로 치명에서 높음으로 내렸다.
  - ISSUE-003: 학습·추론 피처 불일치
  - ISSUE-004: OOS가 보유 종목만 저장됨
  - ISSUE-005: 홀드아웃 관리
  - ISSUE-006: 같은 봉 체결 위험
  - ISSUE-007: 설정 추적
  - ISSUE-008: edge 단위와 시점
  - ISSUE-009: 전략 검정 부재
  - ISSUE-010: 코인 봉 누락과 봉 순번 shift
  - ISSUE-011: 리스크 설정 부재
  - ISSUE-012: 모의투자·킬스위치 부재

### 리드 결정
D-001~D-015(`DECISIONS.md`). 요약:
- 기준선 ②: G-Research 1위 방식을 일봉으로 이식
- MDD 20% 고정
- 채택 판정 MDD는 킬스위치를 끄고 계산
- 카운터 분리(`CONFIGS_TRIED`, `STRATEGY_CONFIGS_TRIED`)
- edge 단위: 자산군 × 기간, 백테스트는 시점 기준
- 순위 정보 비교 추가
- 홀드아웃 고정, 최종 확인은 전진 모의투자
- 다음 봉 시가 체결, 유니버스는 ETF와 코인 4종, 기간은 1w(보조 1m)
- 모의투자는 별도 테이블
- 전략용 전체 OOS를 별도 파일로 저장
- `forecasts.py:283`은 다음 app-engineer 투입 때 처리하고, 그 전까지 백테스트·신호는 엄격 로더만 사용(D-011)
- 담당자가 없던 파일의 담당 지정(D-013)
- 백테스트 주 기준은 코인 USD × 거래일 USD/KRW의 KRW 평가, 업비트 KRW는 2021-10 이후 민감도(D-014)
- 전략 채택 3단계(D-015)
  - ① walk_forward 시점 기준 검정이 관문
  - ② 홀드아웃은 한 번만 열고 참고로 보고(MDD 초과만 탈락)
  - ③ 사전 등록한 26주 전진 모의투자가 최종 관문
  - ①을 통과하면 "후보"이고 화면에는 '우위 없음'

### 2단계 계획(역할 분담)
실행 순서: 데이터 수정 → 재학습(한 번) → 신호·백테스트·기준선 → 모의투자 기록. 모든 작업은 verifier가 재현·검증해야 완료다.

- data-engineer
  - 확정 봉 판정과 미완성 봉 정리(ISSUE-001, 002)
  - 빈 응답이면 `synced_at`을 갱신하지 않고, strict 로더를 만든다(ISSUE-022)
  - 품질 검사 `quality.py`: 결측, OHLC, 시가 연속성(ISSUE-010, 021)
  - 달력 정렬 시계열(ISSUE-023)
  - `total_return_index`(ISSUE-015)
  - VIX·TNX 종가 시각 확인(ISSUE-024)
  - 실제 DB에 유니버스와 FALLEN_COINS 수집(ISSUE-025)
  - `forecast/data.py` 담당(D-013)
- quant-researcher
  - 패널을 날짜 기준 shift로 변경(ISSUE-010)
  - `config_hash` 확장(ISSUE-007)
  - 전략용 전체 OOS 별도 저장(ISSUE-004, D-010)
  - 데이터 수정 뒤 HEAD 코드로 재학습 1회, `CONFIGS_TRIED`=3(ISSUE-003)
  - `STRATEGIES.md`에 S1·S2 가설과 기각 조건, 전진 모의투자의 규칙·기준값·기간·성공/실패 기준을 사전 등록(D-015)
  - `forecast/universe.py`·`store.py`·`aggregate.py` 담당(D-013)
  - `signals.py`: 순위 기반, 신뢰도는 시점 기준 적중률(ISSUE-018, 019)
- evaluation-engineer
  - `report.py`: `compare` 일반화, 순위 정보 비교, 시점 기준 edge, `CONFIGS_TRIED`=3, `STRATEGY_CONFIGS_TRIED`, 전략 검정(ISSUE-008, 009, 031)
  - `cv.py`: 고정 홀드아웃, 열람 기록, 마지막 fold 퍼지(ISSUE-005, 029)
  - `backtest.py`: 다음 봉 시가 체결, 비용·세금, `risk.py` 규칙 import(ISSUE-006, D-003, D-008)
  - `baselines.py`: SPY·BTC 단순 보유, G-Research 방식 이식(D-001)
  - KRW 평가 구현과 업비트 민감도(ISSUE-016, D-014)
  - 채택 판정 구현(D-015), `forecast/metrics.py`·`tests/conftest.py` 담당(D-013)
  - 기준선 MDD 진단(ISSUE-017)
  - 홀드아웃 재학습 방식 결정(ISSUE-028)
- risk-engineer
  - 설정과 엄격한 bool 파싱(ISSUE-011, 013)
  - `risk.py`, `paper.py`, `execution.py`, `paper_signals`·`kill_switch_events` 테이블과 마이그레이션(ISSUE-012, D-009)
  - 테스트 설정 격리(ISSUE-014, D-012)
  - 브로커 예외 문구 처리(ISSUE-027)
- app-engineer: 이번 단계에는 투입하지 않는다(D-010). ISSUE-022의 `forecasts.py:283`은 다음 투입 때 첫 작업으로 처리하고(D-011), ISSUE-030도 그때 처리한다.
- verifier: 각 역할의 결과를 재현하고, 이 문서의 수치를 원 보고서·코드와 대조한다.

미결 질문(2단계에서 정함):
- S2(변동성 기반 비중 조절)를 방향 edge 없이 허용할지. quant-researcher는 방향 신호에만 edge를 요구하고 비중 축소는 risk 영역에 두자고 제안했다.
- 예전 LSTM 시도를 `CONFIGS_TRIED`에 넣을지(ISSUE-007).

## 2단계 구현

### wave A — 평가·백테스트 코드 (evaluation-engineer, 2026-10-21, verifier 최종 통과)
재학습 전에 평가 쪽을 바꿨다. 실데이터 전략 성과는 아직 계산하지 않았다(wave B에서 재학습 후 계산).

| 항목 | 내용 |
|---|---|
| `CONFIGS_TRIED` | 3(D-004). LSTM은 세지 않음(D-018) |
| edge 단위 | 자산군 × 기간 × {direction, range, rank} = 18개, Holm m=18(빠진 비교는 p=1로 채움, D-018) |
| 시점 기준 edge | `report.PointInTimeEdge.edge_at`: 목표 확정 walk_forward 행만 쓰는 확장 창, 연도 2개 이상 |
| 실서비스 순위 edge | `FORWARD_CONFIRMED` 비어 있음 → 항상 `forward_test_pending` |
| 홀드아웃 | 시작일 **2025-10-19** 고정, walk_forward 행은 그 `horizon_days` 전에서 끝남, 열람 기록 `docs/dev/holdout_log.jsonl`(1단계 열람 2건 소급, D-019) |
| 부분 연도 | 관측 폭 182일 미만인 해는 연도별 일관성에서 제외(ISSUE-031) |
| 백테스트 | `strategy/backtest.py` `run_backtest`: 다음 봉 시가 체결, KRW 평가, `risk.py` 주문 규칙 그대로, 비용·세금·배당 원천징수 반영(D-020) |
| 기준선 | `strategy/baselines.py`: ① SPY 0.8 + BTC 0.2 월 리밸런싱과 변형 4개, ② G-Research 방식 일봉 이식(D-021) |
| 채택 판정 | `strategy/evaluation.py` `adoption_gate`(D-015 ①의 1~6), `STRATEGY_CONFIGS_TRIED`=2 |

테스트·린트(2026-10-21, 다른 역할의 작업 중 변경 포함 작업 트리):

| 항목 | 결과 |
|---|---|
| backend pytest 전체 | 341개 전부 통과(verifier 지적 B-1·B-2·N 항목 수정 후) |
| `tests/test_forecast.py` | 21개(기존 10개 + 신규 11개). 기존 10개의 의도는 그대로다. 합성 CV에 `fixed_holdout=None`만 추가했다 |
| `tests/test_backtest.py`(신규) | 20개(S1 신호 코드와의 교차 검사 포함) |
| `ruff check` / `ruff format --check` | 통과 / 108 files already formatted |

#### 기준선 ① 예비 (실데이터, 예측과 무관)
- 실행: `py -3.11 -m uv run python -m app.strategy.baselines`
- 데이터: 엄격 로더(`load_daily`, `load_usd_krw`), 기본 DB
- 구간: 2017-01-01~2025-10-18(walk_forward 구간만, 홀드아웃은 열지 않음)
- 조건: 초기 1억원, KRW 평가, D-020 기본 비용·세금, 마지막 날 전량 매도 후 세후 금액
- 전략 수치가 아니므로 판정에 쓰지 않는다.

| 기준선 | 누적 | CAGR | Sharpe | 변동성 | MDD | 회전율(연) | 비용+세금 / 세전 이익 |
|---|---|---|---|---|---|---|---|
| ① SPY 0.8 + BTC 0.2, 월 리밸런싱 | +828% | 28.8% | 1.14 | 24.9% | 32.1% | 0.30 | 12.3% |
| ① 리밸런싱 없음 | +2,664% | 45.8% | 1.00 | 50.7% | 67.0% | 0.06 | 2.0% |
| SPY 100% | +230% | 14.5% | 0.74 | 21.6% | 30.2% | 0.06 | 21.8% |
| BTC 100% | +12,446% | 73.2% | 1.13 | 70.5% | 82.8% | 0.06 | 0.3% |

- 세 기준선 모두 MDD 20%를 넘는다(ISSUE-017). KRW 평가의 SPY MDD(30.2%)는 USD adj_close 기준(33.7%)보다 작다. 하락기에 원화가 약해졌기 때문이다.
- 비용 0.5배 민감도에서 ①은 CAGR 28.97%(+0.14%p)였다.
- 마지막 날 매도를 하지 않으면 ①의 CAGR은 30.2%다. 이 차이는 미실현 이익에 대한 세금이다.
- 코인은 2027-01-01 전에는 과세하지 않으므로, BTC 100%의 세금은 0이다.
- 업비트 민감도(2021-11-01~2025-10-18, ①): USD×환율 CAGR 17.3%, MDD 28.9% / 업비트 KRW-BTC CAGR 17.7%, MDD 28.9%.
- 킬스위치 참고: 일일 손실 3% 규칙은 ①에서 2017-01-05에 처음 발동했다. BTC 20%만으로도 자주 발동한다.

## 3단계 검증·최종 판단

### 3단계 보고: 두 기준선 대비 결과 (2026-10-21, verifier 통과)

#### 조건
- 기간: 2017-01-01~2025-10-18. walk_forward 구간만 썼고, 끝은 `HOLDOUT_START`(2025-10-19) 하루 전이다(D-020).
  - 결정은 walk_forward OOS 마지막 행까지만 낸다(1w 2025-10-01, 1m 2025-09-08).
  - 시세는 엄격 로더로 2025-10-18까지만 읽었다.
- 평가: KRW 기준, 초기 자본 1억원(데모 값), 다음 봉 시가 체결, 마지막 날 전량 매도 후 세후 금액(D-014, D-020)
- 비용(편도)
  - 미국 주식 수수료 0.25%, 슬리피지 5bp, 환전 0.10%, 매도 SEC 0.00278%
  - USD 코인 0.10%, 슬리피지 BTC·ETH 5bp, 그 밖의 코인 10bp, 환전 0.10%
  - S1 진입 허들(왕복): 주식 0.803%, 코인 0.60%
- 세금
  - 해외주식 양도차익: 연간 통산, 250만원 공제, 22%
  - 코인: 2027-01-01부터 과세
  - 배당: 원천징수 15%
- 예산과 한도
  - 예산 `budgets_from_settings` = 주식 0.80, 코인 0.20. S1과 두 기준선에 같은 값을 썼다.
  - 한도 `RiskLimits.from_settings` = MDD 0.20, 일일 손실 0.03, 1회 주문 0.05, 종목 비중 0.20.
  - 기준선 ①은 한도 없이 레버리지·공매도 금지만 적용했다(D-020, 리드 승인).
- seed: 0(부트스트랩, 무작위 점수 진단). 백테스트는 결정적이다. verifier가 독립 구현과 재실행으로 같은 수치를 확인했다.
- 예측 run과 카운터
  - run `20261021T163606-f5e2aae3`, config_hash 617b587dcee7, data_end 2026-10-20
  - `CONFIGS_TRIED`=3, `STRATEGY_CONFIGS_TRIED`=2
- 홀드아웃: `docs/dev/holdout_log.jsonl`은 3줄이다.
  - 예측 열람 3건: 1단계 소급 2건과 설정 3 재학습 1건
  - 전략 홀드아웃은 열지 않았다(관문 ① 미통과).
- 원자료: scratchpad `phase2\waveB_s1.{md,json}`, `phase2\waveB_baselines.{md,json}`. 수치는 공개 시장 데이터만으로 계산했고, 보유 정보는 쓰지 않았다.

#### 결과 비교

| 구성 | CAGR | Sharpe | MDD | 회전율(연) | 비용+세금 / 세전 이익 | 평균 노출 | 매수 수 | edge 켜진 결정일 |
|---|---|---|---|---|---|---|---|---|
| S1-1w(주 설정) | 0.00% | 0.00 | 0.0% | 0.00 | 계산 불가(이익 0) | 0.000 | 0 | 0 / 913 (0%) |
| S1-1m(보조) | 0.00% | 0.00 | 0.0% | 0.00 | 계산 불가 | 0.000 | 0 | 0 / 208 (0%) |
| 기준선 ① 월 리밸런싱 | 28.83% | 1.14 | 32.1% | 0.30 | 12.3% | 0.991 | | |
| 기준선 ② 주간(1w 비교용) | 16.89% | 0.79 | 39.1% | 11.1 | 35.9% | 0.852 | | 관문 없음 |
| 기준선 ② 월간(1m 비교용)* | 24.63% | 1.11 | 32.8% | 3.07 | 16.0% | 0.801 | | 관문 없음 |

\* 1w 목표 G-Research 모델을 월 결정일에 거래(1m 목표 모델 아님). 이미 기각된 S1-1m과의 비교에서 참고용으로만 쓴다(verifier W-7, D-021).

통계 검정(일간 3,213일, 비용·세금 차감):

| 비교 | HAC t(단측 p) | stationary bootstrap p | 보정 후 p(Holm ×2, × `STRATEGY_CONFIGS_TRIED`) |
|---|---|---|---|
| S1-1w 대 ① | −3.91 (1.000) | 0.9995 | 1.0 |
| S1-1w 대 ② | −2.48 (0.993) | 0.987 | 1.0 |
| S1-1m 대 ① | −3.91 (1.000) | 0.9995 | 1.0 |
| S1-1m 대 ② | −3.43 (0.9997) | 0.9985 | 1.0 |
| 기준선 ② 1w 대 ①(참고) | −1.96 (0.975) | 0.959 | |

- Sharpe 차이(Ledoit-Wolf)와 Deflated Sharpe(N=2): S1의 Sharpe가 0이라 두 설정 모두 p 1.0이다.
- 변동성 맞춤 기준선 ①은 S1 변동성이 0이라 k=0(전부 현금)이 되어 이번에는 비교 의미가 없다.

#### 판정
- **S1-1w, S1-1m 모두 기각.**
  - 관문 ①(D-015)에서 1(예측 edge, 비율 0.0 ≤ 0.5), 2(초과수익 대 ①·②), 3(위험 조정), 4(연도 일관성 0.22), 6(비용 비율 계산 불가)을 통과하지 못했다. 5(MDD)는 거래가 없어 통과했다.
  - 사전 등록한 반증 조건 1("결정일의 50% 이상이 '우위 없음'이면 검정할 신호가 없음")에 해당한다. 기각 기록은 quant가 STRATEGIES.md에 남겼다.
- 기준선 ①도 MDD 32.1%로 한도 20%를 넘는다(ISSUE-017). 기준선 ②도 39.1%(1w)와 32.8%(1m)로 넘는다. 이 기간에 한도를 지키는 전략이 원래 수익률로 기준선을 이기는 것은 구조적으로 어렵다.

#### 원인 분석
아래 진단은 채택할 수 없고 `STRATEGY_CONFIGS_TRIED`에 세지 않는다.

| 진단(채택 불가) | CAGR | Sharpe | MDD | 평균 노출 | 비고 |
|---|---|---|---|---|---|
| S1-1w, edge 관문 무시 | 17.66% | 0.83 | 30.2% | 0.817 | 매수 주식 45회 / 코인 66회(결정일 456/457), 대 ① 초과 p 0.994 |
| S1-1m, edge 관문 무시 | 21.84% | 0.95 | 35.0% | 0.865 | 대 ① 초과 p 0.936 |
| S1-1w, 무작위 점수(참고) | 10.73% | 0.69 | 36.8% | 0.194 | 모델 점수판(17.66%)보다 낮음 |
| S1-1m, 무작위 점수(참고) | 23.62% | 1.09 | 35.4% | 0.673 | 모델 점수판(21.84%)보다 높음 |

무작위 점수판은 참고용이고 근거로 쓰지 않는다. 1w에서는 모델이 앞서고 1m에서는 무작위가 앞선다. seed 하나뿐이고 평균 노출이 크게 달라서(1w 0.194 대 0.817, 1m 0.673 대 0.865), CAGR 차이는 대부분 노출 차이다(verifier W-6). "정보가 없다"는 결론은 아래 1번의 IC와 상위−하위 검정에만 근거한다.

1. 전략 유니버스(지수·섹터 ETF 15종, 코인 4종)에서는 순위 정보가 유의하지 않다.
   - 순위 상위 1/3 − 하위 1/3의 다음 기간 수익 차이(결정일 기준)는 1w 주식 +0.058%(t 0.94), 코인 −0.486%(t −0.74), 1m 주식 +0.143%(t 1.16), 코인 +0.188%(t 0.11)다.
   - 시점 기준 IC의 t는 마지막 결정일 1.26, 결정 가능한 전체 날짜 중 최대 1.29다. Holm m=18 × 3에서는 첫 순서도 p < 0.05/54 ≈ 0.00093(단측 z ≈ 3.1)이 필요하고, 순서가 뒤일수록 기준이 더 높다.
   - 1단계의 IC t≈3은 대형주 30종과 코인 15종 이상을 포함한 넓은 유니버스에서 나온 값이었다(ISSUE-020).
2. 관문이 없었어도 비용 허들이 진입을 거의 막았다.
   - 1w 기대수익 |q50×scale|은 전략 유니버스 주식 중앙값 27.6bp(주식 전체 34.4bp)로, 왕복 비용 80bp에 크게 못 미친다(quant 재계산).
   - 등록 때 적은 54bp는 1단계 보유 표본 값이었다.
3. 기준선 ①은 BTC 20%가 이 기간의 큰 상승(BTC 단독 CAGR 73.2%)을 그대로 받는다. 반면 S1 코인 쪽은 2017-11 전에는 비교 대상이 3종 미만이었다.

#### 다음 가설 후보(실행하지 않음, 등록하려면 quant가 STRATEGIES에 먼저 적고 카운터를 올림)
- H-a: 생존 편향 없는 시점 기준 구성종목으로 주식 횡단면을 넓힌다. 데이터 확보가 먼저다.
- H-b: 방향 대신 위험 관리. 예측 변동성으로 SPY·BTC 노출을 조절해 MDD 20%를 지킨다(S2 계열). 1d range edge는 시점 기준으로 다시 확인해야 한다.
- H-c: 회전율이 낮은 장기 규칙. 1m 순위 정보의 근거가 먼저 필요하다.
- H-d: 코인은 순위가 아니라 자산군 단위 노출 관리로만 다룬다.

#### 예측 edge 요약(설정 3 report, Holm m=18 × 3)
- 18개 비교 중 edge는 **1d stock:range 하나**뿐이다. DM +5.06, p_adj < 0.001, 연도 일관성 0.78, 홀드아웃 p 0.080이다. 이 홀드아웃은 오염된 구간이다(ISSUE-005).
- direction 6개는 모두 climatology를 이기지 못했다. rank 6개는 모두 p_adj 1.0이다.

#### 실서비스 상태
- 순위 edge는 `FORWARD_CONFIRMED`가 비어 있어 항상 False(`forward_test_pending`)다. 화면과 모의투자 신호는 '우위 없음'이다.
- 화면 edge 표시는 app-engineer가 새 report 키(`{자산군}:{지표}`)를 읽게 바꿀 때까지 모두 False다.
- 모의투자 기록(`python -m app.strategy.paper run|fill|score`)은 사용자가 일일 실행을 예약한 뒤 다음 결정일부터 쌓인다(TODO_FOR_ME). S1이 기각됐으므로 기록되는 신호는 모두 '우위 없음'이다.
- 실매매(`AM_LIVE_TRADING`)는 false 그대로다.

## S2-1d 결과 (2026-10-22, verifier 통과)

S2-1d(예측 변동성으로 SPY·BTC 노출 조절, D-024, STRATEGIES.md S2)를 사전 등록 문구 그대로 한 번 백테스트했다. **관문 ①에서 기각**이다. 반증 1·2·3·4·7에 해당하고 5·6·8은 통과했다. 홀드아웃은 열지 않았다(전략 열람 기록 0건). verifier가 다시 실행해 같은 JSON을 얻었고, 독립 재계산(시점 기준 vol, 규칙 재생, 지표, HAC t, 종목 DM)도 일치했다. 모든 수치는 공개 시장 데이터와 데모 자본(1억원)으로 계산한 백테스트 값이다.

### 조건
- 실행: `py -3.11 -m uv run python -m app.strategy.assess_s2 <out.json>`(eval, 2026-10-22 06:17 UTC). 결과를 본 뒤 규칙·기준값·기간은 바꾸지 않았다.
- 예측 run과 카운터
  - run `20261021T163606-f5e2aae3`, config_hash 617b587dcee7, data_end 2026-10-20
  - `CONFIGS_TRIED` 3, `STRATEGY_CONFIGS_TRIED` 3(S2-1d 등록으로 2 → 3)
- 기간
  - 시뮬레이션 2017-01-01 ~ 2025-10-18(`HOLDOUT_START` 전날)
  - 결정은 1d walk_forward OOS 마지막 행인 2025-10-08까지
- edge(D-026)
  - 판정: `PointInTimeEdge.lookup("vol")`. 1d QLIKE, gbdt 대 ewma_t, Holm m = 24 × 3
  - 입력: run 3 `oos_universe` 1d·1w·1m walk_forward 행, rank 비교는 전략 유니버스만
- 평가
  - KRW 평가, 다음 봉 시가 체결, D-020 비용·세금, 마지막 날 전량 매도 후 세후
  - S2 체결 허용오차 0.02(기준선은 기본값)
- 한도·예산
  - `RiskLimits.from_settings`: MDD 0.20, 일일 손실 0.03, 1회 주문 0.05, 종목 비중 0.20, 지수 ETF 0.80(D-025)
  - 예산: 주식 0.80, 코인 0.20
- seed 0(부트스트랩). 백테스트는 결정적이다.
- 원자료: eval scratchpad `phase3\waveC_s2.md`, `phase3\s2_result.json`, `phase3\b2_attrib.json`

### 관문 ①과 반증 조건

| 번호 | 조건 | 결과 | 판정 |
|---|---|---|---|
| 1 | 시점 기준 vol edge 비율 > 0.5 | 0.190. 주식 1,030 / 2,204(첫 edge 2021-07-30), 코인 0 / 3,203 | 탈락 |
| 2 | 대 ①·② 초과수익, 보정 p < 0.05 | 대 ① HAC t −3.89, 대 ② t −2.37, 둘 다 p_adj 1.0 | 탈락 |
| 3 | 변동성 맞춤 ① 대비 순 Sharpe, Deflated Sharpe p < 0.05 | 0.44 대 1.13, DSR p 0.33 | 탈락 |
| 4 | ① 대비 연도 일관성 ≥ 2/3 | 0.22(9개 연도) | 탈락 |
| 5 | MDD ≤ 20%(킬스위치 끔) | 10.7% | 통과 |
| 6 | 비용+세금 / 세전 이익 < 50% | 24.4% | 통과 |
| 7 | S2 순 Sharpe > S2-ewma(d2) | 0.440 ≤ 0.512. NaN 분기에는 도달하지 않음 | 탈락 |
| 8 | SPY·BTC-USD 행의 walk_forward 1d vol DM > 0 | SPY +4.21, BTC-USD +0.029 | 통과 |

- range 비교(진단, 마지막 결정일): 주식 t 5.06 edge, 코인 t 0.86 edge 없음.

### 성과 (KRW, 비용·세금 차감)

| 구성 | CAGR | Sharpe | 변동성 | MDD | 회전율(연) | 평균 노출 | 비용 비율 |
|---|---|---|---|---|---|---|---|
| **S2-1d** | 2.21% | 0.44 | 5.3% | 10.7% | 0.26 | 0.192 | 24.4% |
| 기준선 ① 월 리밸런싱 | 28.83% | 1.14 | 24.9% | 32.1% | 0.30 | 0.991 | 12.3% |
| 변동성 맞춤 ① (k = 0.212) | 6.05% | 1.13 | 5.3% | 7.3% | 0.08 | 0.214 | 7.0% |
| 기준선 ② (D-021 한도) | 17.43% | 0.81 | 23.1% | 39.1% | 11.16 | 0.848 | 34.7% |
| 기준선 ② limits=None(민감도) | 18.39% | 0.78 | 25.9% | 41.4% | 13.58 | 0.970 | 38.5% |

기준선 ②가 S1 보고값(16.89%)과 다른 원인은 결정 종료일이다.
- S1 때는 1w OOS 마지막 행(2025-10-01)까지 결정했고, 이번에는 S2와 같은 기간으로 맞추려고 1d OOS 마지막 행(2025-10-08)까지 결정했다. 주간 결정이 한 번 더 들어간다.
- 2025-10-01 조건으로 다시 계산하면 16.89%가 정확히 재현된다.
- D-025의 SPY 상한(0.20 → 0.80)은 영향이 없다. 기준선 ②의 최대 SPY 비중은 0.165다.

### 진단 (채택 불가, 카운터 미포함)

| 진단 | CAGR | Sharpe | MDD | 평균 노출 | 비고 |
|---|---|---|---|---|---|
| d1: 같은 규칙, edge 관문 무시 | 13.87% | 1.18 | 19.2% | 0.572 | 대 ① 초과 t −3.44 |
| d2: σ̂를 ewma_t 폭으로(관문 동일) | 3.03% | 0.51 | 8.8% | 0.216 | 반증 7의 비교 대상 |
| 고정 노출 ① (S2 평균 노출 0.192) | 5.49% | 1.13 | 6.7% | 0.194 | 타이밍 없이 같은 평균 노출 |

### 위험 지표 (참고)
- S2 연도별 최대 낙폭
  - 2017~2020년 0%(노출 0)
  - 2021년 2.3%, 2022년 7.1%, 2023년 3.9%, 2024년 6.0%, 2025년 8.1%
- 부트스트랩 P(MDD > 20%): 1.65%(stationary bootstrap, 블록 20, 2,000회, seed 0)
- 비용 0.5배 민감도: S2 CAGR 2.31%, 기준선 ① 28.97%. 결론은 같다.
- SPY 목표 미달: 목표가 0보다 큰 1,502일 중 64일이 목표보다 5%p 넘게 낮았다(5% 주문 상한·드리프트). BTC는 목표가 0보다 큰 날이 없었다.
- 킬스위치 참고 발동 1회(2024-12-31)는 연말 세금 납부 때문이었다(ISSUE-034). 이후 일일 손실 규칙에서 세금 납부액을 빼도록 고쳤다. 새 방식으로 세면 S2의 일일 손실 발동은 0회다.
- 업비트 KRW 민감도(D-014)는 생략했다. BTC 노출이 전 기간 0이라 결과가 같다.

### 원인
1. **edge가 대부분 꺼져 있었다.**
   - 코인 vol edge는 한 번도 켜지지 않았다. walk_forward 전체 BTC 단일 DM도 +0.03이다.
   - 주식 edge는 2021-07-30부터만 켜졌다.
   - 그래서 평균 노출이 0.19이고, 2017~2021년 중반은 현금이었다.
2. **원래 수익률로는 이길 수 없는 구조였다(등록 때 적어 둔 구조적 어려움).** 기준선 ①은 항상 100% 투자되어 있고, CAGR 대부분이 BTC 20%에서 나온다.
3. **edge가 켜진 구간에서도 단순 보유보다 낫지 않았다.**
   - 2021-08-02 이후만 따로 보면(verifier 계산, 단일 구간 참고치) S2 Sharpe 0.636(평균 노출 0.40)이다. 같은 구간 SPY 단순 보유는 0.667, 기준선 ①은 0.871이다.
   - 전 기간 참고값으로는 같은 평균 노출의 고정 노출 ① Sharpe가 1.13이다. BTC 상승이 들어 있어 이 주장의 근거로는 쓰지 않는다.
4. **예측 엔진의 기여가 없었다.**
   - σ̂만 ewma_t로 바꾼 d2(0.51)가 S2(0.44)보다 Sharpe가 높다.
   - 주식 1d vol의 QLIKE 우위(마지막 결정일 t 4.6)는 유의했다. 하지만 노출 규칙(k* = min(1, 0.06/(0.8·σ̂)), 확정 노출 밴드 0.25)을 거친 뒤에는 성과 차이로 이어지지 않았다.
5. **참고(근거 아님):** d1(관문 무시)은 MDD 19.2%로 한도 안이지만, 관문을 무시한 판이라 채택할 수 없다. 이를 바탕으로 한 가설은 사후 가설이다.

### 다음
- 다음 후보 C-1~C-4는 STRATEGIES.md 「다음 가설 후보 (S1·S2 이후)」에 있다. 아직 등록하지 않았고, 사용자 선택이 필요하다.
  - C-1: 새 정보원
  - C-2: 예측 없는 위험 관리 정책
  - C-3: 생존 편향 없는 횡단면
  - C-4: 전략을 더 시도하지 않음
- 실서비스와 모의투자의 S2 신호는 vol edge가 `FORWARD_CONFIRMED`에 없으므로 '우위 없음'이다(D-026). 실매매(`AM_LIVE_TRADING`)는 false 그대로다.


## 화면 개편·유명 투자자 비교·규칙 점검 (2026-10-22~23)

### 배경
사용자 피드백(2026-10-22): 홈이 통계 용어와 숫자 나열이라 "뭐가 뭔지 모르겠다", 종목별 현재 차트(이동평균 포함)와 미래 예측이 없다, 유명 투자자(캐시 우드 등) 포트폴리오와 비교하고 싶다, 언제 추매·손절할지 알려 달라, 화면은 토스처럼 흰 바탕으로. 계획은 `~/.claude/plans/cozy-noodling-volcano.md`(A~H). H(분야별 탐색)는 사용자 결정 뒤 진행.

### 결과 (브랜치 agent-team, 한 커밋)
- **A 백엔드·공용**(app-engineer): 보유 종목 일간 변동(`prev_close`, `day_change*`, 직전 캐시 봉 대비), `GET /api/portfolio/sparklines`, 종목별 `direction_reason`/`range_reason`을 `report.live_edge_at`에서 받음(옛 report 키 불일치 해소), `GET /api/forecasts/status`의 `live`, `GET /api/forecasts/held`(보유 종목 일괄), 추론 캐시 키에 마지막 확정 봉 날짜(ISSUE-040). 용어 함수는 `frontend/src/lib/forecast.ts` 한 곳.
- **B 홈**: 총 자산 → 세션 기준 변동 → 확인 배너(단가 확인·배당/분할·규칙 점검) → 보유 종목 목록(30일 미니 차트·변동·수익률·규칙 칩·1주 변동 범위 힌트) → 앞으로의 예상 자산(한 문장 + 1개월 띠, 숫자표는 접기) → 자산 추이(이력 7일 미만이면 안내) → 유명 투자자 비교 카드. 자산군 비중·김치 프리미엄은 해당할 때만. `HoldingsTable` 삭제.
- **C 종목 상세·거래**: 한 차트에 종가 선(또는 캔들) + 이동평균 5/20/60/120 + 거래량 + 내 평균단가 + 52주 고저 + 마지막 종가에서 이어지는 예측 띠(`PriceForecastChart`, 캔들은 `CandleChart`에 같은 지표). 예측 요약은 배지 + 세 줄, 검증표는 "이 예측, 믿을 만한가요?" 접기. 거래 페이지 `단가 확인` 배지와 `?check=1` 필터.
- **F 유명 투자자 비교**(data-engineer + app-engineer): 캐시 우드는 ARK ETF 보유 CSV, 버핏·버리·애크먼·드러켄밀러·달리오·테퍼는 SEC 13F(`AM_SEC_USER_AGENT`가 비어 있으면 동기화하지 않고 이유를 응답·화면에 표시). CUSIP→티커 OpenFIGI 영구 캐시. "같은 날 같은 돈을 넣었다면" 곡선(`benchmarks.py`, ARKK·BRK-B·SPY·QQQ·BTC-USD). 화면 `/compare`, 홈 카드, 종목 상세 한 줄. 한계(지연·롱 온리·ETF≠개인 계좌·조언 아님)는 화면에 상시 표기.
- **G 추매·손절 규칙 점검**(risk-engineer + app-engineer): `app/strategy/rules.py` 순수 함수(손절선·추적 손절·장기선 아래 K봉 / 분할 추매·목표 비중 미달 / 비중·주문 상한·킬스위치로 막힘), 설정 `AM_RULES_*`·`AM_RULES_CRYPTO_*`, 테이블 `rule_settings`, `GET /api/rules/check`, `GET/PUT /api/rules/settings`. 화면 `/rules`, 홈 칩·배너, 종목 상세 카드. '신호'가 아니라 "내가 정한 규칙의 점검 결과"로 표기(D-027, C-2 선택).
- **가져오기 수정**(ISSUE-036): 평균단가가 없는 토스형 화면은 `평가금액 − 평가손익`으로 원화 매입금액을 역산(`price_estimated`), 수익률(%)을 단가로 읽은 행과 20배 이상 어긋난 행은 `warning`(기본 미선택). 프론트 `isSuspiciousCost`도 같은 규칙.
- **평가 수정**(evaluation-engineer, ISSUE-037): walk-forward를 통과하지 못한 종류가 `forward_test_pending`으로 나오던 문제를 고쳐 `not_significant`로. 현재 run의 실서비스 판정은 `stock 1d range`만 전진 검증 대기, 나머지는 우위 없음.
- **검수 2회**(UX 32항목·트레이더 24항목)를 수정 라운드 1·2로 반영. 기본 테마를 라이트(토스식)로 바꾸고 헤더에 밝게/어둡게/시스템 토글(`src/lib/theme.tsx`, `<html data-theme>`, 프리페인트 스크립트).

### 핵심 수치
- 검증 결과는 `VERIFICATION.md`의 "화면 개편·유명 투자자 비교·규칙 점검 (2026-10-23)" 백엔드·프론트엔드 섹션에 있다. 두 verifier 모두 통과, 차단 0건(비차단 백엔드 5건·프론트 10건은 수정 또는 TODO로 처리).

| 항목 | 이전(S2 커밋 시점) | 이번 커밋 |
|---|---|---|
| 백엔드 pytest | 405 | 562 (규칙 68·가져오기 44·유명 투자자·벤치마크·규칙 API·일간 변동·held 포함) |
| ruff check / format | 통과 | 통과 |
| alembic | head 하나 | head `6de1dd6fc3d6` 하나, `alembic check` 추가 작업 없음 |
| 프론트 vitest | (없음) | 23 파일 129개 |
| 프론트 build / oxlint | — | 통과 / 경고 0 |
| 현재 run 실서비스 판정 | — | `stock 1d range`만 `forward_test_pending`, 나머지 11칸 `not_significant` (report와 일치) |
| 폰 너비(390px) | — | 홈·상세·비교·규칙 overflow 0, 칩 잘림 0, 헤더 140px |

### 기록
- D-027(규칙 점검 = C-2, 라벨·기본값), D-028(eval 수정), D-029(리드 결정 묶음). ISSUE-035~040. CLAUDE.md의 화면·비교·규칙·테마 단락 갱신.

### 남은 것
- 13F 투자자 6명은 사용자가 `backend/.env`의 `AM_SEC_USER_AGENT`를 채워야 보인다(TODO_FOR_ME).
- 다음 웨이브(F-2, data-engineer 조사 중): 13F 제출자 추가(소로스·아이칸·하워드 막스·클라먼·아인혼·리 루·게이츠 재단·국민연금·노르웨이 국부펀드 등, CIK는 EDGAR에서 확인, `expected_name` 안전장치) + 미국 의원 거래 공시(STOCK Act) "내 종목을 최근 거래한 의원". 트럼프 등 개인은 공시 포트폴리오가 없어 화면에 그 이유만 적는다.
- H(분야별 탐색·추천)는 사용자 결정 뒤.
- 사용자 데이터: 스크린샷으로 가져온 거래의 단가·매수일 수정은 사용자가 거래 페이지에서(실제 수치는 기록하지 않음).


## F-2 유명 투자자 확장·미국 하원 의원 거래 공시 (2026-10-23)

### 배경
사용자가 비교 화면을 보고 "워런 버핏 회사, 트럼프 등은 없나"라고 물었다. 버크셔는 이미 13F 목록에 있었지만 `AM_SEC_USER_AGENT`가 비어 동기화가 꺼져 있었고, 트럼프 등 개인은 공시 포트폴리오가 없다. data-engineer 조사 뒤 D-030으로 범위를 정했다.

### 결과 (브랜치 agent-team, 화면 개편 커밋 ded199d 다음 커밋)
- **13F 제출자 11명 추가 → 총 18명**(data-engineer): 소로스·아이칸·하워드 막스·클라먼·리 루·게이츠 재단·파브라이·테리 스미스·댄 롭·국민연금·노르웨이 국부펀드. CIK는 EDGAR 회사 검색을 브라우저로 직접 열어 확인한 값만 썼다(기억에 의존한 번호 하나는 틀렸음). 그린라이트(2024-02 이후 미제출)·르네상스(OpenFIGI 키 없이는 매핑이 느림)는 제외. `Guru.expected_name`으로 제출자 이름이 맞지 않으면 표를 받지 않고 `CIK 불일치`로 남긴다(ISSUE-041 Norges 기밀 처리 빈 표 → 직전 분기 fallback 포함). `name_ko`에 운용사를 병기해 "워런 버핏 (버크셔 해서웨이)"처럼 보인다.
- **미국 하원 의원 거래 공시**(data-engineer): 하원 서기국 연도별 색인 ZIP + PTR PDF(pypdf) → `congress_trades`·`congress_docs`·`congress_syncs`, `GET /api/congress/trades?symbols=&days=`·`GET /api/congress/status`·`POST /api/congress/sync`. TTL 24시간, 한 배치 최대 60문서, 한 트리거당 최대 `AM_CONGRESS_MAX_BATCHES`(기본 10) 배치를 연속 처리해 첫 백로그(2026년 PTR 약 435건)를 한 번에 받는다. 네트워크·파싱이 끝난 뒤 한 트랜잭션으로 쓰고, 스캔본은 `no_text`로 센다(ISSUE-042 pypdf NUL 문자). Finnhub 의원 거래 API는 유료라 제외, 상원 eFD는 접속이 막혀 2단계.
- **화면**(app-engineer): 비교 페이지에 "내 종목을 최근 거래한 미국 하원 의원" 카드(응답의 `coverage_note` 그대로: 하원만·45일 지연·금액 구간·가족 계좌 포함·투자 조언 아님, 색인 갱신일·스캔본 수·남은 문서 수·"지금 받기"), 미동기화 13F 투자자 17명은 빈 카드 대신 한 카드로 묶고 `.env` 안내, 상단 안내에 대통령·개인 계좌 미공시 문장. 종목 상세에 "최근 180일 이 종목을 거래한 하원 의원 N명" 한 줄(주식만). 홈 카드의 짧은 이름 표에 11명 추가.

### 핵심 수치
| 항목 | 화면 개편 커밋 | F-2 |
|---|---|---|
| 백엔드 pytest | 562 | 614 (gurus 테스트 +6, congress 3개 모듈 47: 파서 22·서비스 21·API 4) |
| 프론트 vitest | 23 파일 129 | 26 파일 150 |
| alembic | head `6de1dd6fc3d6` | head `3af66f72d79b`(congress_trades), 실제 DB 적용, `alembic check` 추가 작업 없음 |
| 투자자 | 7 | 18 (동기화는 `AM_SEC_USER_AGENT` 설정 뒤) |
| 하원 공시 첫 동기화 | — | 색인의 PTR 전부를 연속 배치로 받음(ISSUE-045 수정 뒤): 문서 수·스캔본 수·거래 행 수는 VERIFICATION.md F-2 백엔드 부록 참고. 실제 보유 주식에 대한 거래가 비교 페이지·종목 상세에 표시됨 |

검증 결과는 `VERIFICATION.md`의 "F-2 유명 투자자 확장·하원 의원 거래 (2026-10-23)" 백엔드·프론트엔드 섹션과 부록 1·2. 부록 1에서 PTR 파서의 라벨 연속 줄 규칙이 다음 행을 흡수하는 회귀(공개 PDF 14건 624행/133 warning)가 잡혀 커밋을 보류했고, 라벨 처리를 다시 짜고 `REPARSE_BEFORE` 재파싱 경로를 넣은 뒤 부록 2(2026-10-26)에서 757행/0 warning으로 통과했다(ISSUE-045). 저장된 문서 458건은 서버를 다시 켠 뒤 첫 동기화 때 다시 읽힌다.

### 남은 것
- `AM_SEC_USER_AGENT`(사용자) → 13F 17명 동기화. 그 뒤 `expected_name`·Norges fallback이 실제 데이터로 맞는지 확인.
- 상원 eFD(2단계), 르네상스(OpenFIGI 키 뒤), 의원 정당 정보(하원 공시에 없음, 다른 공개 소스 필요).
- 폰 앱(PWA → Capacitor)은 사용자 결정으로 추후.

## 종목 상세 차트 툴팁: 일자별 고가·저가·전일 대비 (2026-10-26)

사용자 요청: "선이나 가격 예측 그래프에서 각 일자마다 그 위치의 값이 아니라 그날의 최대·최소와 전일 대비 얼마가 올랐거나 떨어졌는지 보여야 하지 않나." 같은 대화에서 장기 시뮬레이션의 "원금 손실 확률"이 입력을 바꿔도 거의 같은 이유를 물었고, 모델은 그대로 두기로 했다(D-031).

- **선 보기**(recharts 툴팁, app-engineer): 과거 날은 날짜 / 종가 / 전일 대비(부호·▲▼·손익색, 홈·헤더와 같은 `PnL`) / 고가 / 저가 / 시가 / 켜진 이동평균 / 거래량. 예측 날은 예상 중간값 / 범위 / "마지막 종가 대비 +x% (−a%~+b%)"를 부호만으로(손익색·▲▼ 없음, 정직성 규칙).
- **캔들 보기**(lightweight-charts, `BarReadout` 오버레이): 크로스헤어가 가리키는 봉의 날짜·시가·고가·저가·종가·전일 대비·거래량·이동평균을 차트 왼쪽 위에 표시, 벗어나면 마지막 봉. 캔버스 z-index 아래에 깔리던 문제는 리드의 브라우저 확인으로 잡아 `z-10`으로 해결(ISSUE-046).
- 데이터: `ChartBar`에 high/low, `buildRows(bars, ma, horizons, prevClose)`로 표시 구간 첫 봉의 전일 대비도 채움. 백엔드·스키마 변경 없음.
- 수치: 프론트 vitest 26 파일 150 → 28 파일 167, build·oxlint 통과. 검증은 `VERIFICATION.md` "종목 상세 차트 툴팁" 섹션(verifier 통과, 브라우저는 리드가 라이트·다크 확인).
- 남은 것(비차단, verifier 기록): 보합일 거래량 막대 색 규칙(기존), 업비트 코인 거래량의 `만/억` 표기, `timeKey` 숫자 분기의 UTC 처리(현재 미사용 경로).

## 가져오기 페이지 직접 입력 (2026-10-26)

사용자 요청: "스크린샷 가져오기에 그냥 입력도 있으면 좋겠다. 종목 및 수량 값 입력해서 보려고." 결정은 D-032.

- **백엔드**(app-engineer): `POST /api/imports/manual`(`ManualIn{rows[{asset_type, symbol, quantity, avg_price?, currency}]}` → 기존 `PreviewOut`). 입력을 `ExtractedHolding`으로 만들어 스크린샷과 같은 `_row` 파이프라인(티커 확인·보유분 차감 `diff`·20배 단가 의심)을 탄다. 단가를 비우면 현재가(주식 USD 시세, KRW 코인은 `KRW-XXX` 업비트, USD 코인은 `XXX-USD`)로 채우고 `price_estimated=True`에 "수익률이 0%에서 시작" 안내를 붙인다. 시세를 못 받은 행만 실패(`invalid` 또는 `unknown`). `PreviewRowOut.origin`(`screenshot`|`manual`) 추가, 추출기 API 키 없이도 동작.
- **화면**: `/import`에 "1. 스크린샷 선택"과 "또는 직접 입력" 카드를 나란히. 자산 종류 → 티커(코인은 4종 select) → 수량 → 평균단가(선택, "비우면 현재가") → 통화(코인만) → "목록에 추가"로 같은 확인 표에 쌓고 같은 버튼으로 기록. 같은 심볼은 마지막 입력으로 교체, 스크린샷 재인식 때 직접 입력 행은 유지. 네비 라벨 `가져오기`.
- **수치**: 백엔드 pytest 614 → 629(+15, `tests/test_imports_manual.py`), 프론트 vitest 28 파일 167 → 29 파일 173(+6, `pages/Import.test.tsx`). 리드가 브라우저에서 확인(티커·수량만 넣으면 현재가로 채워진 행이 표에 올라오고 안내가 보임, 기록은 하지 않음). 검증은 `VERIFICATION.md` "가져오기 직접 입력" 섹션.
- **남은 것**: 직접 입력 행의 거래 메모가 `스크린샷 가져오기`로 기록됨(ISSUE-047, `IMPORT_NOTE` 공유·`BulkDelete` 문구와 함께 바꿔야 해서 보류). 데모 `FakeProvider`의 `KRW-*` 시세가 USD×환율과 독립이라 데모 모드에서만 KRW 코인 행에 20배 경고가 뜸(data-engineer 판단). 재인식 시 직접 입력 행 유지 테스트 1건 권장.

## 포트폴리오 코치 (2026-10-26~27)

사용자 요청: "앱이 펀드매니저처럼 내 자산을 관리하고 자산을 예측하고 앞으로 어떻게 투자해야 하는지 알려 줬으면. 계속 잃기만 해서 미칠 것 같다." 리드의 답과 사용자 동의: 예측 엔진은 검증상 우위가 없어 "무엇이 오를지"를 말하는 코치는 만들지 않고, 사용자가 정한 **투자 정책** 기준의 점검(비중·한도·과거 창의 흔들림과 낙폭·리밸런싱 금액·습관·월간 리뷰)을 만든다. 결정은 D-033, 계획은 `~/.claude/plans/cozy-noodling-volcano.md`의 "I. 포트폴리오 코치". 코치는 전략이 아니므로 `STRATEGY_CONFIGS_TRIED`는 그대로다.

- **WP1 risk-engineer** `app/strategy/coach.py`(순수 함수: `Policy`·`CashRecord`·`HoldingView`·`TradeView`, `weights`·`concentration`·`exposure`, `krw_return_frame`·`risk_window`·`correlation_table`·`beta`·`twr_index`, `construct_targets`·`cap_class_weights`·`rebalance_plan`, `violations`, `required_annual_return_pct`, 패턴 5종, `period_review`) + `tests/test_coach.py`(검증·닫힘·목표 구성·허용 오차·패턴).
- **WP2·WP3 app-engineer** 테이블 `policy_settings`(단일 행 JSON, revision `8ed46201b220`), `schemas/coach.py`, `services/coach.py`, `api/coach.py`(`GET/PUT /coach/policy`, `GET /coach/diagnosis|rebalance|patterns|review?month=`), `deps.get_coach_service`(`RuleService(forecasts=None)`), 킬스위치 리셋 `POST /rules/kill-switch/reset`, `AM_COACH_MAX_CRYPTO_WEIGHT_PCT`·`AM_COACH_MAX_TOTAL_RISK_PCT`, 프론트 `/coach` 페이지·홈 `CoachCard`·`lib/coach.ts`(문구 단일 출처)·`CorrelationHeatmap`·`FormField`(규칙 페이지와 공용)·훅, `tests/test_coach_api.py`.
- **WP4 evaluation-engineer** `tests/test_coach_math.py` 손계산 대조(만든 사람과 평가하는 사람 분리). 실제 오류 2건을 찾아 risk-engineer가 고쳤다: ① 0이 아닌 상수 벤치마크에 `beta`가 임의 값을 돌려줌 → 분산을 `1e-12 × mean(x²)` 상대 허용치로 걸러 `None`. ② 낙폭 고점이 창 시작점이면 `drawdown_peak`가 저점 날짜와 같게 나옴 → `drawdown_peak=None` + `peak_at_window_start=True`(화면은 "창 시작부터").
- **계획과 다르게 한 점**(app-engineer 보고): 자산군 합 100·코인 목표 ≤ 상한·목표일 검사는 서비스가 한국어 메시지로 먼저 걸고 나머지는 엔진 `ValueError`; GET은 목표일이 지나도 막지 않고 warning으로 알림. 보유 종목이 자기 벤치마크(BTC)면 베타 행 생략, 시세 못 받은 종목·평평한 벤치마크는 `reason`을 채운 행으로 남김. 실제 추이 킬스위치 점검은 `twr_index`가 이미 입금을 뺀 지수라 flows를 다시 넣지 않음. 월간 리뷰 내 곡선은 `benchmarks.compare(...).mine` 재사용, 첫 거래 전 달은 422가 아니라 전부 0. `overtrading`은 달 목록, `rule_lag`는 별도 배열(`currency`). 리밸런싱 `approx_qty`는 코인 4자리·주식 2자리. 손익 색·▲▼는 이미 일어난 사실(월간 리뷰의 손익·배당·벤치마크 초과, 매도 시 실현손익 참고값)에만. 킬스위치가 이미 꺼져 있으면 리셋 이벤트를 쓰지 않고 200.
- **수치**: 백엔드 pytest 629 → 883(코치 테스트 3파일: `test_coach.py` 146·`test_coach_math.py` 63·`test_coach_api.py` 45), 프론트 vitest 173 → 220(33파일), ruff·oxlint·build 통과, `gen:api` 재생성 반영.
- **리드 브라우저 확인(2026-10-27, 실제 DB, Chrome)**: 실제 DB에 `alembic upgrade head`(3af66f72d79b → 8ed46201b220) 적용 뒤 `.\scripts\dev-backend.ps1`로 재시작. `/coach`는 정책 없음 상태에서 기본값 안내 → 정책 폼 → 진단(StatTile 6개, 위반 목록, 상관 히트맵 6×6 숫자 병기·범례, 베타 문장, 실제 추이 낙폭) → 체크리스트 2개 → 리밸런싱 표(상한 배지·줄이기 금액·약 N주·남는 매도 대금·메모) → 습관 점검 → 월간 리뷰(변화 분해·벤치마크 대비) → 바닥 고지까지 렌더링. 다크 토큰 적용 확인(히트맵 셀 포함). 홈 `CoachCard`는 규칙 배너 바로 아래에 "정책을 아직 정하지 않았어요 →". 390px는 창 크기 조절이 먹지 않아 같은 페이지를 390px iframe으로 확인: 가로 넘침 없음, 리밸런싱 표만 래퍼 안에서 가로 스크롤. 콘솔 오류 없음. 발견한 문구 문제(비차단): 허용 낙폭 위반 detail이 창 이름을 "3y"로 그대로 적음("3년"이어야 함), 습관 점검 머리글의 창 시작일이 "25.10.27부터 10.27까지"로 연도 표기가 섞임, 월간 리뷰의 "지금 정책 위반 N건"이 낙폭 위반을 빼고 세어 진단의 건수와 다름(라벨에 기준을 적거나 같은 기준으로).
- **검증(verifier, 2026-10-27)**: 부분 통과 → 수정 라운드 → 재검증. 재현(백엔드 875·프론트 210)·마이그레이션·정책 검증(422 6케이스)·독립 재계산(데모 DB 14종목 1년/3년 변동성·swing·낙폭·상관 14×14·베타 13종목·비중·HHI 모두 차이 0, 허용 1e-6/1e-9)·리밸런싱 계약 123/123·패턴·리뷰(실현손익 장부 재계산 일치)·킬스위치 리셋·금지어·위생·무효화·화면 정직성 통과. 차단 1건 N-COACH-1 = ISSUE-048(단가 오류 거래 → 실제 추이 낙폭 수십만 %), 비차단 8건(N-COACH-2~9). 응답 시간(데모, 캐시 뒤): diagnosis 0.9초(첫 11초), rebalance 0.01초, patterns 0.2초, review 0.2초.
- **수정 라운드(2026-10-27)**: risk-engineer — `twr_index` fail-closed(음수 평가액·`V_d − f_d ≤ 0`이면 날짜 포함 ValueError, `V_{d−1}==0`은 수익률 0 유지), 위반 detail 창 이름 "3년"(`window_label_ko`), 목표 없는 종목 0% note, `LagFlag.since_window_start`; `tests/test_coach.py` 142 → 146. app-engineer — `_suspicious_trades`(거래 통화 단가 vs 거래일 확정 종가 20배, 분할 복원) → `actual=None`·`actual_error`, 리뷰 `suspicious_trades`·caveats[0]·`flags_counted`, 리밸런싱 실현손익 부호만(`signedKrw`), `coachSummary` 보유 없음 우선, 리뷰 라벨 "비중·자산군 위반", `windowSpanPhrase`·`lagPhrase`("N봉 이상 (조회 범위 처음부터)"); `tests/test_coach_api.py` 41 → 45, 프론트 210 → 220. 리드 재실행: 백엔드 pytest 883, ruff·format 통과, 프론트 vitest 33파일 220, oxlint·build 통과. 남은 비차단: N-COACH-8(코치 헤더 칩·체크리스트가 예측 추론이 든 `/rules/check`를 기다림, 데모 25초), 시작 시점 유입 가정 공식 대안(ISSUE-048 참고).
- **재검증(verifier, 2026-10-27)**: 통과. 데모 DB `risk.actual=null`·`actual_error` "단가 확인이 필요한 거래 5건(…)"으로 수십만 % 낙폭 소멸, 창 1y/3y usable 유지·재계산 117항목 차이 0, 엔진 `twr_index`가 같은 입력을 ValueError로 거부, 리뷰 `suspicious_trades=5`·`flags_counted`, `PnL`은 월간 리뷰 실현손익·배당(+단가 확인 없는 달의 시장 손익·벤치마크 초과)에만, N-COACH-2~7·9 코드·테스트·응답에서 닫힘. 백엔드 883·프론트 220·gen:api 해시 동일. 새 비차단 N-COACH-10: 20배 경계값과 분할 비율 복원의 직접 테스트 권고. 리드는 실제 DB 브라우저에서 창 라벨·리뷰 라벨·부호만 실현손익·날짜 표기를 확인했다(단가 확인 거래 없음).
- **남은 것(비차단)**: 선택 WP였던 `RuleService.check_all`의 현금 `Book` 반영은 규칙 페이지 기대값이 바뀌어 별도 WP로 보류. 홈 `CoachCard`가 진단 쿼리를 홈에서 발화해 첫 방문 때 3년 봉을 읽음(요약 전용 엔드포인트는 보류). 진단의 `total_risk_pct_equity`가 `rules.check_all()`로 400일 봉을 한 번 더 읽음(캐시 뒤에는 가벼움). 종목·코인 상한에 100을 넣으면 pydantic(≤100)은 통과하고 엔진(열린 구간)의 영어 메시지로 422. LLM 설명문은 2차 결정(TODO_FOR_ME).

## 학습 코치 — 투자 공부 (2026-11-02~)

사용자 요청: "나에게 필요한 능력이 뭔지 판단하고 어떤 걸 봐야 하는지까지, 투자 공부를 쉽게. 이 앱이 사람들이 투자 공부를 할 수 있게도 만들고 싶다." 계획은 `~/.claude/plans/cozy-noodling-volcano.md`의 "J. 학습 코치", 결정은 D-034(신호·규칙 점검·정책 점검이 아닌 "내 기록의 증거 + 공부 자료", 점수 없음, 금지어 확장, 강의 정적·진행 상태 DB).

- **WP1 risk-engineer** (완료): `strategy/skills.py` — 포지션 재생(`replay_trades`: 장부의 `qty_before` 위에 수수료 포함 원화 원가만 누적, USD 거래에 `fx_krw`가 없으면 ValueError), 습관 9개 증거 함수, `rank_skills`·`first_topics`, `TradeView` 확장(`fee`·`fx_krw`·`origin`·`note` 기본값, 기존 호출 불변). 착수 중 결정(D-034 §8): 매수 크기 분모에 이번 매수의 수수료 포함, 비용은 수수료 기록이 절반 미만이면 과매매 달로만 판정, `rule_breaking`·`oversizing`의 `some` 바닥은 표본 ≥ 5일 때만, 손실 매도 뒤 재매수 비율은 플래그를 손실 매도와 짝지어 분모 창 안에서만 세어 100%를 넘지 않게, 단가 확인 거래는 비용 계산에서 빼고 `excluded_suspicious`로 보고. `tests/test_skills.py` 46건.
- **WP1 data-engineer** (완료): `UpcomingEvent`·`get_upcoming_events`(yfinance `Ticker.calendar` 파싱, Fake 결정적, Upbit·코인은 빈 목록), `calendar.upcoming_closures`(오프라인), `services/events.py`(24시간 TTL, 병렬 조회, 네트워크 뒤 쓰기, 실패 종목은 마지막 값 유지 + `stale_symbols`, `error_ttl` 1시간 동안 재시도 안 함 — 시도 시각은 칼럼 없이 `event_syncs.error`의 ISO 접두사). `tests/test_events.py` 41건.
- **WP1 quant-researcher(콘텐츠)** (완료): `app/learn/model.py`(import 시 검증: 섹션 3~5, 본문 700~1,800자, 참고 ≥ 2·https·출판사·확인월, 셀프 체크 3문항, `principle`에 `%` 금지, 세율·수수료 숫자는 연도 각주, 금지어), `catalog.py`(강의 단위 fail-closed, `LESSON_LOAD_ERRORS`, ISSUE-050), 강의 14편(기초 11·중급 3, 본문 1,435~1,777자, 참고 46건·고유 URL 38개 모두 200), `tests/test_learn_content.py` 189건, `scripts/check_lesson_links.py`.
- **WP2·WP3 app-engineer** (완료): 마이그레이션 `26d32d8e1b7a`(`upcoming_events`·`event_syncs`·`lesson_progress`, `alembic check` 통과), `services/coach.py`의 `_habits` 분리·`trade_views`·`suspicious_ids`, `services/learn.py`(`skills`·`week`·`build_watch`·`lessons`·`lesson`·`set_progress`, 거래 0건 단락), `schemas/learn.py`·`api/learn.py`(`load_errors`·`caveats` 포함), `gen:api`, 프론트 `/learn`·`/learn/:lessonId`·홈 `LearnCard`·`Quiz`·`ReferenceList`·`LessonBody`·`SkillChip`·`lib/learn.ts`, 장부·배당/분할·규칙·정책·킬스위치 mutation의 `['learn']` 무효화. `tests/test_learn_api.py` 23건, 프론트 테스트 파일 5개 추가.
- **WP4 evaluation-engineer** (완료): `tests/test_skills_math.py` 79건(재생·분할 케이스·중간값·비율·재매수 짝짓기 경계를 독립 손계산으로 대조).
- **WP5 콘텐츠 검토** (완료): 파일럿 2편 뒤 14편 전체를 투자 교육자(must-fix 4·should 37·nit 42)·베테랑 트레이더(must-fix 5·should 30·nit 31) 페르소나가 읽기 전용으로 검토했고 quant-researcher가 반영했다. must-fix 9건(메모 비율 20% 경계 예시, 예측 기준선을 "동전 던지기"로 쓴 것, 종목 상세 띠에 없는 '운 나쁜 경우' 줄, 실전 기록의 범위 기준선, 규칙 점검이 현금·1회 주문 상한을 보지 않는 점, 비용 '기록 부족' 조건)은 리드가 현재 파일에서 반영을 확인했다. 화면 라벨 통일과 규칙 페이지의 현금 `Book`은 비차단으로 TODO_FOR_ME 결정 항목에 남겼다.
- **WP6 verifier**: 1차(2026-11-05) 7/8 통과, N-LEARN-1~5 전부 반영. 2차(2026-11-06~09): 백엔드 pytest 1,261 passed(단계 시작 전 883), 프론트 vitest 257 passed·38 files(시작 전 220), oxlint·`npm run build` 0 오류, `gen:api` 재실행 diff 없음(리드도 11-09 재확인), 참고 링크 46/46 200, 강의 한 편을 고장 낸 시뮬레이션(별도 포트)에서 그 편만 404·목록 `load_errors`·나머지 전부 200, 데모 DB·빈 DB에서 `/api/learn/*`와 기존 엔드포인트 전부 200. 발견 사항과 데모 재계산 대조는 VERIFICATION.md "학습 코치 2차 검증" 절. 2차 판정은 통과(브라우저 제외)이고 새 발견은 경미 1건 N-LEARN-6(`stop-loss-and-rules`의 각주 [1] 뒤 절이 SEC 원문에 없는 내용)이며, 콘텐츠 담당이 각주 범위 밖 문장으로 분리해 고쳤다(2026-11-10, 전체 pytest 1,261 passed 재확인).
- **WP7 리드** (완료): CLAUDE.md(학습 코치 문단·페이지 목록·무효화 문장·매매 신호 절·명령어), README 한 줄, DECISIONS D-034(§8 착수 중 결정), ISSUES-049(날짜 의존 gurus 테스트)·050(강의 검증 실패 범위), TODO_FOR_ME, 메모리. 실제 DB는 2026-11-05 `26d32d8e1b7a`로 올렸다(백업은 세션 스크래치에 보관). **브라우저 확인은 부분 실시**: Chrome 확장이 11-05·06·09에는 연결되지 않았고 11-10에 데스크톱 너비로 `/learn`·강의 페이지(다크 포함)·홈 공부 카드를 확인했다(금지어·손익 색·▲▼·콘솔 오류 0건). 390px와 셀프 체크 제출 흐름은 미실시. 대신 실제 서버(8001·5173, 정상 모드)에 API 수준 스모크만 했다(`/learn` 200, 강의 14편 로드 오류 0, skills·week 200·심각도 정렬·`n == 0` 줄 없음, 없는 강의 404·PUT 404). 화면 확인(390px·데스크톱, 라이트·다크, 퀴즈 흐름)은 TODO_FOR_ME에 사용자 항목으로 넘겼다.

## 배포 1단계 — 내 PC + Cloudflare Tunnel, 읽기 전용 데모 (2026-11-10~11)

사용자 결정: "1단계만 먼저, Cloudflare Tunnel, 일단 데모". 계획은 `~/.claude/plans/cozy-noodling-volcano.md`의 "K. 배포·상용화 준비"(K-1), 결정은 D-035(7번에 착수 중 결정). 사용자 안내서는 `docs/DEPLOY.md`, 사용자 단계는 TODO_FOR_ME "배포 1단계에서 직접 할 일".

상태: **구현·검증 완료, 터널 공개는 사용자 단계로 남김.** 2026-11-11 14:40 리드가 터널 없이 데모 컨테이너를 이 PC에서 띄워 사용자에게 보여 줬다(`127.0.0.1:8010`, 실제 시세로 데모 거래 16건 seed, 쓰기 403).

- **WP1 risk-engineer** (완료): `app/security/`(`passwords` scrypt 해시, `sessions` HMAC 서명 쿠키, `ratelimit` 주소별 토큰 버킷·로그인 시도 창, `policy` 시작 규칙, `demo` 쓰기 허용 목록·종목 가드, `middleware` 5종과 `build_stack`, `hash_password` CLI), `api/auth.py`·`schemas/auth.py`, `config.py` 배포 필드와 검증기, `main.py` 배선(production에서 `/docs` 끔). 쓰기 라우트 23개 분류(허용 3 = 시뮬레이션·로그인·로그아웃, 차단 20), 티커를 받는 GET 13개에 종목 가드. 계약보다 더 닫은 것 13가지는 D-035 7번. 테스트 `test_security` 71·`test_auth` 31·`test_demo_mode` 40건. 검사를 하나씩 끈 변이 30개 중 29개를 테스트가 잡음(남은 1개는 동작이 같은 경우).
- **WP1 data-engineer** (완료): `Dockerfile`(node 빌드 → uv 의존성 → 실행, Python 3.11, 비루트 10001, 헬스체크, `AM_ENV=production`을 이미지에 넣어 compose 없이 실행하면 시작 거부), `.dockerignore`(허용 목록 방식), `deploy/docker-compose.yml`(`demo` + `tunnel`(quick)/`tunnel-named`(named) profile, 호스트 `127.0.0.1:8010`만, read_only·cap_drop ALL·no-new-privileges·named volume 하나·tmpfs `/tmp`), `deploy/.env.example`·`deploy/README.md`, `backend/scripts/entrypoint.sh`(마이그레이션 → 데모 장부가 비면 실제 시세로 seed → uvicorn 워커 1개, seed 실패는 기본 중단·재시도), `backend/scripts/backup_db.py`·`scripts/backup-db.ps1`(SQLite 온라인 백업, 무결성 검사 뒤 저장, 최근 N개 유지), `torch`를 `lstm` 의존성 그룹으로 분리. 테스트 `test_backup_db` 23건.
- **WP2 app-engineer** (완료): torch 지연 import(없으면 `/api/predictions*` 501 `lstm_not_installed`, 뉴스 `sentiment_enabled=false`), 정적 서빙 `api/frontend.py`(`router.default`를 감싸 `/api` 밖 GET·HEAD만, `/assets/:symbol` 페이지와 `dist/assets/` 파일 구분, 경로 탈출 차단, `index.html` 없으면 시작 거부), 프론트 로그인 화면·세션 게이트·데모 띠·데모에서 쓰기 버튼 12개 화면 비활성·401 처리와 4xx 재시도 없음(`createQueryClient`)·429의 `Retry-After`, CSP에 맞춰 테마 스크립트를 `public/theme-init.js`로 분리, CI(`main`·`agent-team` push + PR, Docker 빌드·데모 컨테이너 스모크 잡), conftest의 배포 환경변수 고정(ISSUE-052), 날짜 의존 테스트 수정(ISSUE-051·054). 테스트 `test_static_serving` 43·`test_import_without_torch` 10건, 프론트 테스트 파일 7개 추가.
- **WP3 verifier** (완료, VERIFICATION.md "배포 1단계 검증 1차·2차"): 중대 0, 보통 2, 정보 12. **커밋을 막는 것 없음.**
  - 재현: 백엔드 pytest **1,479 passed**(단계 시작 전 1,261), `ruff check`·`ruff format --check` 통과, 프론트 vitest **309 passed·45 files**(시작 전 257·38), oxlint·`npm run build` 통과, `gen:api` 재실행 diff 없음.
  - 실제 uvicorn 전수: 로그인 인스턴스에서 쿠키 없는 요청은 공개 4개를 뺀 63개 라우트 전부 401, 변조·만료 토큰 14종 거부, 다른 사이트 Origin 쓰기 403, 6번째 실패부터 429 + `Retry-After: 900`, 응답·로그에 비밀값 없음. 데모 인스턴스에서 쓰기 20개 403(DB 변화 없음), 우회 38가지 실패, 장부 밖 종목 348요청 403(공급자 호출 0). 시작 거부 12회 모두 값 출력 없이 거부.
  - 이미지·컨테이너: 914MB, 무캐시 빌드 28초, 이미지 안에 `.env`·DB·모델·테스트·`.git` 없음, torch·transformers·lightgbm·pytest·ruff 없음. 터널 없이 compose로 띄워 13~17초에 healthy, 실제 시세 seed 16건(합성 시세와 같은 값 0건), 재시작 시 seed 건너뜀, 마운트는 named volume 하나, 포트는 127.0.0.1뿐, 121번째 요청까지 통과 후 429, 네트워크 없는 첫 시작은 종료 코드 1(합성 시세 없음). 정적 서빙 경로 탈출 74가지에서 폴더 밖 바이트 0, 도중 끊긴 연결 뒤에도 정상.
  - 보통 2건: **N-DEPLOY-6** 지금 8001 실제 앱은 로그인이 없고 데모 컨테이너에서 `host.docker.internal`로 닿는다(실측) → 터널을 열기 전 사용자가 로그인을 켠다(DEPLOY.md, TODO_FOR_ME 첫 항목). **N-DEPLOY-10** 날짜 의존 테스트 4묶음 → 급한 2건(2026-12-01, 2027-11경) 수정·재확인(+0/+20/+60/+400일 모두 1,479 passed), 나머지(2028-09 이후, 2030-12 이후)는 ISSUE-054와 TODO 팀 후속.
  - 미실시: 터널을 거쳐야 보이는 것(Cloudflare가 넣는 방문자 주소와 방문자별 요청 제한, https에서의 쿠키, cloudflared의 read_only 동작), 브라우저로 보는 것(verifier 쪽 확장 미연결), GitHub Actions 실제 실행(푸시 전).
- **WP4 리드** (완료): `docs/DEPLOY.md`(무엇이 공개되나 → 내 PC에서만 → quick 터널 → named 터널 → 운영 → 공개 데모를 돌리는 PC에서 지킬 것 → 백업 → 로그인 → 한계), CLAUDE.md(명령·배포·접근 제어 문단·공개 저장소 주의), README 배포 절, DECISIONS D-035 7번, ISSUES 051~055, TODO_FOR_ME 배포 절, verifier 지적에 따른 `deploy/README.md` 점검 명령 보완. Docker Desktop은 리드가 켰다(이미지 빌드 검증을 위해, D-035 7번). 브라우저 확인: app-engineer가 데모 컨테이너를 Chrome으로 열어 홈·종목 상세(선·캔들)·거래·코치·가져오기·공부·장부 밖 종목·로그인 리다이렉트에서 CSP 위반 없음을 확인. 리드의 확인은 확장이 끊겨 HTTP 수준(화면 주소 10개 200, 쓰기 403, 종목 가드 403, 보안 헤더)까지만 했고, 화면은 사용자가 직접 보도록 열어 두었다. 폰 너비 헤더와 실제 쿠키 로그인 흐름의 눈 확인은 TODO_FOR_ME에 남겼다.

- **GitHub Actions 첫 실행**(커밋 `68a38f6`, `agent-team` 푸시에서 CI가 처음 돎): backend 잡 통과(리눅스에서 린트·마이그레이션 일치·전체 pytest·OpenAPI 최신 여부), frontend 잡 통과, docker 잡은 이미지 점검 단계의 셸 종료 코드 문제로 실패(ISSUE-056, 이미지에는 문제 없음) → 수정 커밋 `8192c65`에서 backend·frontend·docker 세 잡 모두 통과(2026-11-11).

세션이 여러 번 재시작되어(11-10 저녁, 11-11 10:16·10:40·11:06·13:50) 팀원이 그때마다 멈췄고 `SendMessage`로 다시 이어 갔다. 서브에이전트는 스크래치에 보고 파일을 쓰지 못해 리드가 체크포인트를 옮겨 적었다.

## 종목별 기업 재무 지표 (2026-11-11~12)

사용자 요청: "각 주식마다 영업이익, PER, PBR 같은 것". 결정은 D-036(7번에 착수 중 결정), 데이터 문제는 ISSUE-058.

상태: **구현·검증 완료.** 실제 앱(8001·5173)에 반영했다(리드가 백업 뒤 실제 DB에 `5fa037bd0839` 적용).

- **WP1 data-engineer** (완료): `provider.Fundamentals`·`StatementRow`와 `get_fundamentals`(yfinance·Fake·Upbit·Routing), `assets.has_fundamentals`, `services/fundamentals.py`(종목당 한 행 캐시, TTL 24시간, 실패 1시간 뒤 재시도, 마지막 값 유지, 모듈 락으로 동시 요청 중복 조회 방지). 흔한 예시 종목을 한 번씩 조회해 Yahoo 필드의 단위·기간을 주가·손익계산서로 다시 계산해 확정했다(ISSUE-058). 두 번의 후속 수정으로 "손익계산서 우선"이 됐다: 영업이익률(분기 표와 1~6%p 어긋남 → 리드 관찰), EPS·PER·PSR(Yahoo EPS가 주가를 따라 바뀜 → verifier N-FUND-1·2). `tests/test_fundamentals.py` 271건.
- **WP1 app-engineer** (완료): 테이블 `fundamentals`(마이그레이션 `5fa037bd0839`), `schemas/fundamentals.py`·`api/fundamentals.py`(`GET /api/fundamentals/held`·`/{symbol}`, 실패는 200 + `stale` + `error`, note 코드 9개), `gen:api`, 종목 상세 "기업 재무" 카드(가치·수익성·성장·안정성·배당 + 연간/분기 손익 표 + 사업 설명 접기 + 출처·기준일·고지), 홈 "보유 주식 재무 한눈에"(기본 접힘), `lib/fundamentals.ts`(문구·표기 단일 출처, 금지어 검사). `tests/test_fundamentals_api.py` 65건, 프론트 테스트 파일 4개 추가.
- **risk-engineer** (완료): 새 읽기 라우트 검토(종목 가드 적용, `/held`는 장부 주식만, 반복 조회 0), `tests/test_demo_mode.py` 검토 목록 갱신과 `test_fundamentals_stay_inside_the_demo_ledger`. 동시 요청 중복 조회 우려 → data-engineer가 락으로 해결.
- **WP2 verifier** (완료, VERIFICATION.md "기업 재무 지표 검증"): 중대 0. **커밋을 막는 것 없음.**
  - 재현: 백엔드 pytest **1,816 passed**(단계 시작 전 1,479), `ruff check`·`ruff format --check` 통과, 프론트 vitest **362 passed·49 files**(시작 전 309·45), oxlint·`npm run build` 통과, `gen:api` 재실행 해시 동일, 마이그레이션 왕복과 `alembic check` 통과.
  - 실제 데이터 독립 대조(AAPL·MSFT·KO·JPM·TSM·SPY·BTC-USD, 종목당 조회 1회): 9개 지표를 원본 표에서 손으로 다시 계산해 일치. 배당수익률 퍼센트 스케일, 은행은 영업이익률·부채비율만 None, 통화가 다른 종목은 6개 필드 None, ETF는 `supported=false`, 코인은 yfinance 접근 0회.
  - 서비스: TTL·실패 보류·마지막 값 유지·옛 payload 9종·스레드 10개 동시 호출에서 종목당 조회 1회. 락이나 재판정을 뺀 변이에서는 팀 테스트가 실패했다(테스트가 실제로 검증함).
  - API 81개 확인, note 9개 조건 27/27, 데모에서 장부 밖 종목은 403 + 공급자 호출 0. 화면 문자열 63개에 금지어 없음, 손익 색·▲▼ 없음, 큰 금액 표기 47개 값이 손계산과 일치.
  - 발견: N-FUND-1(보통, EPS·PER이 재무제표와 대조되지 않음)·2·3은 수정 뒤 해소 확인. N-FUND-7(주석의 종목 이름)은 리드가 대조해 닫았고 그 과정에서 ISSUE-059(예전 기록의 티커 목록)를 찾아 가렸다. **열린 것: N-FUND-4**(손익계산서 EPS가 Yahoo 값과 크게 달라도 경고만 남기고 채택 — 분할이 소급 조정되지 않은 표나 결산월을 바꾼 회사에서 틀릴 수 있음, 합성 표로만 재현). N-FUND-5·6·9·10·11과 N-FUND-8(통화가 다른 종목의 PER은 Yahoo 값 그대로)은 미룸. 전부 TODO_FOR_ME "팀 후속"에 있다.
  - 미실시: 브라우저 확인(390px·다크·실제 데이터 화면) — verifier에게 도구가 없고 app-engineer는 스크래치 인스턴스에서 데스크톱 너비만 봤다.
- **WP3 리드** (완료): D-036 7번, ISSUE-058·059, CLAUDE.md 재무 지표 문단, TODO_FOR_ME. 실제 DB: 백업(`%USERPROFILE%\asset-manager-backups`) → `alembic upgrade head` → 계산 규칙이 바뀔 때마다 캐시 테이블 `fundamentals`의 행만 지워 다시 받게 함(거래는 그대로). 실제 앱에서 다시 받아 영업이익률이 분기 표와 같고 PER × EPS가 주가와 같음을 확인했다. 브라우저로 화면을 직접 보지는 못했다(확장 연결 불안정) — 사용자가 실제 앱에서 보고 있다.

이번 단계에서도 세션이 여러 번 끊겼고(11-11 밤 PC 재부팅 포함), 팀원의 명령이 승인 대기로 몇 시간씩 멈춘 구간이 있었다. 진행 메모는 리드의 세션 스크래치에 두고 `SendMessage`로 이어 갔다.

### N-FUND-4 후속 (2026-11-13)

- **data-engineer**: `yfinance_provider.py`에 EPS 대조(`_EPS_MAX_FACTOR = 1.5`, `_eps_plausible`)와 연간 열 12개월 조건(직전 연간 열과 350~380일). 테스트 21건 추가, 옛 가정("계산값이 언제나 이김") 두 건을 고쳐 씀. 저장본 14건을 오프라인으로 다시 넣어 결과 불변.
- **verifier** (VERIFICATION.md "N-FUND-4 수정 재확인"): 백엔드 pytest **1,837 passed**, ruff 통과, 프론트 362 passed·lint·build 통과. 합성 재현(분할 미소급·단위 차이·부호 반대·9개월 연간 열) 모두 None, 저장본 5건 출력이 전날과 같음. 변이: 가드 끔 8 failed·배수 3.0 2 failed·간격 검사 제거 2 failed. 막는 것 없음. 후속 N-FUND-12(Yahoo EPS가 정확히 0인 경우의 테스트 공백)는 data-engineer가 바로 테스트 3건(이익·손실 대 0.0, 손실 대 -0.0)으로 채웠고 0 규칙을 지운 사본에서 ZeroDivisionError로 실패함을 확인. N-FUND-13(비운 이유가 화면에 없음)은 TODO_FOR_ME.
- **리드**: 실제 DB 백업 → 캐시 테이블 `fundamentals`만 비움(거래 그대로) → 백엔드 재시작. 보유 주식을 다시 받았고 새 가드로 비워진 종목은 없음(서버 로그 경고 0건). 커밋은 사용자 확인 뒤.

## 가시성 개편 1차 — 앱 모양·탭 4개·짧은 홈 (2026-11-17~23)

사용자 지적: "쓰기 어렵고 가시성이 없다", "탭이 많고 너무 길다", "앱용으로 보여 달라", "보유 종목에 내 실제 금액도". 결정은 D-037, 문제는 ISSUE-062~067, 검증은 VERIFICATION.md "가시성 개편 1차 검증".

상태: **구현 완료, 1차 검증의 지적 4건 수정 완료. 수정분의 독립 재검증과 2차(규칙·코치·공부·거래·가져오기·종목 상세 화면)는 남음. 미커밋.**

- **app-engineer(틀)**: 목적지 네 개(홈·점검·공부·전체), 1024px 미만은 앱 모양(상단바 + 아래 탭바), `/menu`·`/portfolio` 화면, `lib/nav.ts`가 탭·뒤로 가기의 단일 출처, 개발 서버 전용 `/phone-preview.html`.
- **app-engineer(홈)**: 홈을 세 덩어리로(총 자산 카드 → "지금 확인할 것" → 보유 종목). 보유 종목 줄에 현재가·내 단가·매입금액·평가금액·손익 금액과 %를 이름과 함께. 주의색 `--warn`은 확인이 필요한 것에만, 규칙 칩은 손절선만 "손절 검토"(주의색)·추세 조건만 걸린 것은 회색. 폰 너비의 보유 종목 줄은 높이가 모두 같다(104px).
- **verifier 1차**(조건부 통과): 변이 68개 중 62개 검출. 고칠 것 4건 — 날짜에 기대던 뉴스 테스트(ISSUE-062), "손절 검토" 수를 두 군데서 다르게 셈, 640~1023px에서 비중 숫자가 말줄임으로 잘림, 폰에서 규칙·코치 표가 카드 밖으로 4px 나감(ISSUE-063). 넷 다 수정했다.
- **재발 방지 도구**: ① 화면 자동 점검 `npm run check:screens`(`frontend/scripts/screen-check.mjs`: 옆으로 밀림·잘린 숫자·카드 밖 요소·줄 높이 불균일을 세고 하나라도 있으면 실패) ② 날짜를 앞으로 옮겨 전체 테스트를 도는 점검 `py -3.11 -m uv run python -m tests.shifted_clock`(+1·+45·+400일, 약 4분 30초)과 CI 잡 `backend-later-dates`. `ForecastService`·`ProjectionService`에 시계 주입(ISSUE-054의 남은 부분, ISSUE-067).
- **업비트 시세**: 코인 네 종의 현재가를 한 번의 요청으로 받고, 진행 중인 요청을 공유하고, 요청 간격을 두고, 429는 3회까지만 다시 시도한다(`tests/test_upbit_provider.py` 46건).
- **핵심 수치(2026-11-23~24, 리드 재현)**: 백엔드 pytest **1,913 passed**, ruff 통과. 프론트 vitest **578 passed·57 files**, `tsc` 통과. 홈 화면 자동 점검(360·390·430·770px): 옆으로 밀림 0·잘린 숫자 0·카드 밖 0·줄 높이 불균일 0.
- **미실시**: 수정분에 대한 verifier 재확인, 2차 화면들(코치·공부의 칩 색, 규칙·코치 표가 카드 안에서 옆으로 스크롤됨, 긴 화면).

## 친구 체험방 — 사람마다 빈 방 하나 (2026-11-17~23)

사용자 요청: "내 것으로 보이면 별로니 그냥 올리게". 결정은 D-038. 사용자 단계는 TODO_FOR_ME "친구 체험방에서 직접 할 일".

상태: **구현 완료, 이 PC(127.0.0.1)에서 방만 띄운 확인까지. 링크를 여는 단계(터널)와 비밀번호 입력은 사용자가 하며 팀은 실행하지 않았다. 새 화면이 들어간 이미지 다시 만들기와 독립 검증은 남음(Docker Desktop이 꺼져 있었음). 미커밋.**

- **risk-engineer**: 설정 `AM_GUEST_ROOM`과 시작 규칙(로그인 없이는 시작 거부, 데모·실매매와 함께 켤 수 없음), 방에서 막는 두 가지(예측 모델 학습·예전 LSTM 학습 → 403 `guest_room_not_allowed`), `deploy/docker-compose.rooms.yml`(방 두 개, 호스트는 `127.0.0.1:8011`·`8012`만, 방과 터널은 다른 프로필), `scripts/share-room.ps1`(`-Room 1|2`, `-SetPassword`, `-Status`, `-Stop`, `-Down`, `-Reset`, `-Build`, 자체 점검 `-SelfTest` 30/30), `deploy/README.md`·`docs/DEPLOY.md`.
- **app-engineer**: 세션 응답의 `guest_room`, 로그인·전체 화면의 체험방 안내, 가져오기 화면의 사진 처리 문구를 방에 맞게, 방에서 학습 버튼 숨김, `gen:api`.
- **알려진 한계**(D-038 8번): 링크와 비밀번호를 가진 사람은 그 방을 전부 다룬다. 친구가 넣은 내용은 이 PC의 Docker 볼륨에 암호화 없이 남는다. 믿는 사람 한두 명에게만 연다.

## 사기 전 확인 · 어느 종목이 흔들림을 만드나 (2026-11-24~)

사용자 요청: "계속 잃고 있다" → 리드가 낸 아이디어 중 1·2번을 선택. 결정은 D-039.

상태: **구현 완료, 독립 검증 중. 미커밋.** 세션이 두 번 다시 시작되어(11-24 14:00·15:00) 팀원을 `SendMessage`로 이어 갔다.

- **risk-engineer**: `strategy/coach.py`에 `pretrade_check`·`risk_contributions`·`what_if_weights`와 `risk_window`의 공통 계산 `_window_basis`. 평가 담당의 지적에 따라 두 번 고쳤다: ① 모든 열이 평평한 창에서 변동성이 NaN이 되던 것을 `usable=false`로(기존 결함) ② 사기 전부터 기준 밖이던 항목 때문에 1원짜리 매수도 "정책 밖"이 되던 것을 `status_before`·`effect`·`status_from_buy`·`already_outside`로 나눔, 무한대 출력 거부, 대소문자만 다른 티커 거부, "상한보다 X원 많음" 문구가 두 뜻으로 읽히던 것 정리. `tests/test_coach.py` 243건.
- **evaluation-engineer**: `tests/test_coach_math.py`에 손계산 대조 185건 추가(63 → 248). 틀린 숫자 0건. 찾은 것: 무한대 출력(수정됨), 기존 기준 밖 항목이 결과 전체를 덮음(수정됨), 흔들림 몫이 음수·100% 초과 가능(화면이 처리), 대소문자 티커(수정됨).
- **app-engineer**: `GET /api/coach/pretrade`·`/what-if`, 진단 창마다 `contributions`, 화면 `/pretrade`(점검 셋째 탭)·코치의 "어느 종목이 흔들림을 만드나"·"비중을 바꿔 보면", 종목 화면의 진입 링크, `gen:api`, 화면 점검 도구에 `/pretrade`(결과가 채워진 화면 포함) 추가. 실제 화면을 보고 스스로 고친 것: 640px에서 비중 입력칸이 종목 이름을 덮던 것, 처음 연 비중 폼의 합이 99.97%로 보이던 것.
- **리드**: 백엔드가 자동으로 다시 뜨지 않아 새 주소가 404였던 것을 찾아 다시 띄움(실수 기록). 실제 데이터로 응답 확인(잘못된 금액·없는 티커·100% 초과 비중 422, NaN 없음, 흔들림 몫 합 100). 390·770px에서 `/pretrade`(채운 결과)·`/coach`를 직접 열어 봄: 요약 줄이 전체 최악을 말해 이번 매수 탓으로 읽히던 것, 같은 뜻의 금액이 두 번 다른 숫자로 나오던 것, 긴 안내문을 고치게 했고 고친 뒤 다시 확인.
- **핵심 수치(app-engineer 최종, 리드 미재현)**: 백엔드 pytest **2,265 passed**, ruff 통과. 프론트 vitest **681 passed·61 files**, tsc·oxlint·build 통과. 화면 점검(`/pretrade`·채운 `/pretrade`·`/coach`·`/rules`·`/assets/:symbol` × 390·640·770) 15개 모두 0건.
- **남은 것**: verifier 독립 검증, 날짜를 옮긴 전체 테스트, 1024px·다크 테마 눈 확인. `/pretrade`는 390px에서 약 2,500px로 아직 길다.

## 계획 M-A — S3·S4·S5 채점 (2026-11-27, evaluation-engineer, verifier 미확인)

- 순서: `STRATEGY_CONFIGS_TRIED` 3 → 6(`evaluation.py`)을 먼저 올린 뒤 실행했다. 등록 절 해시(`assess_s3_5.registration_hash`, S3~S5 공통 ~ 변경 이력 전) `9a6ded43894eb22e`는 실행 전후 같다. 실행 두 번(두 번째는 아래 민감도를 더하려고), 판정 수치는 두 번 모두 같았다. 홀드아웃은 열지 않았다.
- 코드: 판정 `evaluation.timing_gate`(①-1은 `not_applicable`, 단일 지수 단순 보유를 Holm 묶음에, 포장마다 변동성 맞춤 비교 + DSR N = 6, 활동 연도만 센 연도 일관성, 2층 `era_verdict`), 2층 `evaluation.era_path`(종가만, D 결정 → D+1 종가 전환, 바뀐 비율 × 0.1%), 채점 스크립트 `app/strategy/assess_s3_5.py`(결과는 저장소 밖에만 씀). 테스트 `tests/test_assess_s3_5.py` 24건.
- **막힘(1층 단일 지수 포장)**: `KRW=X`가 2008-07-31 → 2008-08-26 사이 26일 비어 있어 엄격한 환율 로더(5일 한도)가 2003-12 ~ 2025-10 창 전체를 거부한다. 엔진은 날마다 환율이 있어야 해서 이 구간을 처리하지 못한다. 환율을 만들어 넣지 않았고 창을 줄이지도 않았다. 그래서 1층 SPY·QQQ·BTC 단일 지수 포장 비교와 그 하락 폭 진단은 아직 없다.
- **그래도 판정은 정해진다**: 아래 실패는 단일 지수 포장과 무관하다(Holm 묶음이 커지면 보정 p는 오르기만 한다). 세 규칙 모두 **기각**이다.

기준선 ①(2017-01-01 ~ 2025-10-18, KRW, 비용·세금 차감): CAGR 28.83%, Sharpe 1.142, MDD 32.06%.

| 규칙 | ① 포장 CAGR / Sharpe / MDD | 대 ① 일평균 초과(bp), p | 변동성 맞춤 ① Sharpe, DSR p | 활동 연도 + | 2층 | 기각 사유 |
|---|---|---|---|---|---|---|
| S3 | 16.74% / 1.076 / 29.08% | −3.22, 0.9995 | 1.124, 0.030 | 1/9 | `^GSPC` 3/9 탈락 | 2(①·②), 3, 4, 5, 7 |
| S4 | 27.57% / 1.159 / 32.06% | −0.37, 0.882 | 1.134, 0.019 | 0/2 | `^GSPC` 6/9 통과 | 2(①·②), 4, 5 |
| S5 | 23.52% / 1.042 / 32.06% | −1.29, 0.992 | 1.133, 0.042 | 2/7 | `^IXIC` 1/2 탈락, `^GSPC` 활동 0 | 2(①·②), 3, 4, 5, 7 |

- 대 ②(G-Research 이식, 결정 종료 2025-10-01) 보정 p: S3 1.0, S4 0.696, S5 1.0. 비용·세금 비율은 셋 다 50% 미만(0.04 / 0.12 / 0.13).
- 하락 폭(진단, 판정 아님): ① 포장 MDD는 S3만 32.06% → 29.08%로 줄었고 S4·S5는 기준선 ①과 같다(최대 낙폭이 2020-03이고 그때 두 규칙은 전부 보유). 2층 시기 표에서 S3은 1929(−38.8% 대 −71.6%)·2000(−1.1% 대 −28.4%)·2008(−5.5% 대 −21.4%)에 낙폭이 작았고 2020은 보유 기간이라 같았다. S5는 `^GSPC`에서 한 번도 발동하지 않았고(1928년 시작이라 1929 고점 전 504봉이 없음) `^IXIC` 2000 구간에서 −38.5% 대 −39.1%였다.
- 발견(등록 문구와 엔진의 차이): 1회 주문 상한 5%로 잘린 매수를 엔진은 다음 결정 행까지 다시 내지 않는다. 등록은 "약 16세션에 걸쳐 채워진다"고 적었지만 월말 결정 행으로는 S3 ① 포장의 평균 노출이 0.285에 그쳤다. 모든 봉에 결정을 내는 민감도(노출 0.566)에서도 세 규칙의 ① 포장 실패 항목은 같았다(S3 MDD 34.0%, S4 32.9%, S5 31.9%).

## 계획 L 2차·M-B 마무리 — 문구·오류 종류·평균단가 (2026-11-30 ~ 12-03)

상태: **구현 완료, 커밋 46b3afa(사용자 요청 2026-12-03). verifier 5회차(46b3afa 기준) 통과** — ISSUE-081~085와 홈 평균단가 모두 통과, 새 문제 ISSUE-086~089(모두 낮음)는 미해결. 결과는 VERIFICATION.md "verifier 5회차".

- **verifier 4회차**(2026-11-30, VERIFICATION.md): 077·079·080 통과, 081 일부 실패, 새 문제 082~085.
- **ISSUE-082**(risk·evaluation): 허용폭 경계의 목표 비중 문장을 판정과 같게 읽히도록(`drift_pt_ko`·`band_pt_ko`), 독립 오라클로 문장 58,357줄 불일치 0.
- **ISSUE-083·084**(data·app): 서버 오류를 종류별로 나눔 — 사용자가 고칠 것(한국어 한 문장을 화면에 그대로), 서버·외부 장애(아는 종목은 502 `PriceUnavailableError`, 화면은 "지금 정보를 가져오지 못했어요"), 진짜 없는 것(종목 문맥에서만 티커 안내), 배우기 불러오기 실패와 기록 없음을 다른 문장으로. 시험 `test_error_messages.py`(AST로 서비스 거절 문장 검사).
- **ISSUE-085**(risk·app): 음수는 유니코드 "−", "-0" 없음, 화면 자동 점검에 ASCII 하이픈+숫자 세기 추가.
- **ISSUE-081 나머지**(quant·app): 강의·용어 9곳과 코치·메뉴 문장, 기준을 고르지 않은 상태의 화면 시험(`src/testing/ownStandardWords.ts`).
- **홈 보유 종목에 평균단가·현재가**(사용자 지적 2026-12-02, app): 폰 네 줄(84px), 640px부터 "평균단가 · 현재가" 열, 값은 서버 `avg_cost`/`avg_cost_krw`(종목 화면과 같음), 목록 아래 용어 카드 한 줄.
- **핵심 수치(리드 재현, 2026-12-03)**: 백엔드 pytest **3,468 passed**, ruff check·format 통과, 날짜를 옮긴 전체 테스트(+1·+45·+400일) 각 3,468 passed. 프론트 vitest **872 passed·71 files**, tsc·oxlint·build 통과. 실제 앱 화면 점검(홈·코치·배우기·규칙·전체 × 390·770) 0건.

## 계획 N — Know Money · "숫자 하나는 한 곳에" 화면 구조 (2026-12-03~, 커밋 전)
상태: 0~3단계 구현 끝, 4단계(verifier 7회차 + 사회초년생 페르소나 검수) 진행 중. 커밋은 사용자가 "커밋 및 푸시"라고 한 뒤에만.
- **0단계**: 8564b3f 커밋·푸시(오류 문장 한국어, 대역 문구, 이동평균 순서 검사, 커밋 전 관문 `scripts/precommit.ps1`, `docs/dev/BRIEFING.md`).
- **이름·색**(app-brand): 작업 이름 Know Money(노머니, 2026-12-03 사용자 결정), 안경 쓴 동전 로고·`Wordmark`, 브랜드 문구 한곳(`lib/nav.ts` 등), 바탕 "민트 숨결"(2026-12-04 사용자 선택: 라이트 #edf5f1, 다크 #0d1613·카드 #15211d), `lib/brand.test.ts`가 대비 4.5와 보랏빛 금지 검사. 상표 확인은 TODO_FOR_ME.
- **홈·종목**(app-ia): 홈 총 자산 카드에 자산 추이 차트·S&P500 한 줄·"사진으로 가져오기" 주 버튼, "지금 확인할 것"을 앱의 유일한 목록으로(배우기 일정 이동), 보유 줄 평균단가→현재가 비교(사용자가 살리라고 한 두 가지), 가져오기 뒤 `/welcome` 대신 홈. 종목 화면 "내 보유" 한 블록, RuleCard 중복 숫자 제거, 예측 맨 아래.
- **분석**(app-analysis): `/portfolio` = "내 돈 자세히" 4탭(성과·구성·흔들림·앞으로), 같은 돈 비교 곡선을 `/compare`에서 옮김.
- **내 기준**(app-standard): `/my-standard` 한 화면(성향 → 세부 조정(규칙·정책 폼) → 비중 맞추기 → 비중 바꿔 보기, 3년 가장 깊은 하락 한 줄), `/review` 이번 달 돌아보기, `/coach`·`/rules`·`/welcome` 넘김과 파일 삭제, 강의 15편·용어·이번 주 항목의 `route`·화면 이름 문장 갱신.
- **수정**: ISSUE-091·095(화면 점검: 외부 데이터 표시 `data-external-text`, 속성·경로·이름 세기, 같은 숫자 두 번 칸), 092(깨진 저장 행 → 기본값 + 복구 화면), 093(커밋 전 관문 구멍 + `.gitignore`), 094(오류 문장 시험 빈틈·진단 영어 원문), 096(입력 거절 문장).
- **팀원 게이트(각자 보고)**: app-standard 끝 시점 백엔드 pytest 3,801 passed, 프론트 vitest 880 passed·70 files, tsc·oxlint·build 0, 화면 점검 0건. 리드 전체 재현은 verifier 7회차·커밋 전 관문에서.
- **4단계 검수(2026-12-04)**: verifier 7회차(관문 통과, 새 이슈 102~108) + 사회초년생 페르소나(이슈 097~101) → 수정: 사기 전 확인 판정(손절선 아래 = 기준 넘음, 손절 합산 확인 못 함, `room_withheld`), 보유 없는 자산군 목표 빼기(D-042, 비중 맞추기·진단·사기 전 확인 같은 기준), 홈 확인 목록 펼침·목적지 이름 링크, 내 기준 "지금 쓰는 숫자", 강의 16편·용어 옛 화면 이름, 새 용어 카드 "지금까지 손익", 차트 시리즈 색, 고아 코드, 커밋 전 관문(스테이지 내용·바뀐 바이너리·UTF-16·비밀 모양·`.sql`·ISSUES.md 절 구조 검사). 남은 것: ISSUE-109(기본 기준 현금 목표 0).
- **핵심 수치(리드 재현, 2026-12-10 `.\scripts\precommit.ps1 -Screens`)**: 모든 단계 통과 — 백엔드 pytest **3,956 passed**, 날짜 옮김 +1·+45·+400일 각 3,956 passed, ruff check·format 통과, 프론트 tsc 0·vitest **899 passed**·oxlint 0·build·gen:api 변화 없음, 실제 장부 화면 점검 75회 0건, 보유 티커·비밀 0곳, ISSUES.md 구조 위반 0. 커밋 9d86177.
- **verifier 8회차와 후속 수정(2026-12-10)**: 8회차 부분 통과(새 이슈 111~119), 리드가 따로 찾은 109(심각도 올림)·110·120·121·122·124, 손계산이 찾은 123. 고친 것: 한 종목 최대 비중을 어디서나 저장한 기준으로(`services/limits.py`), 현금 목표 0은 "정하지 않음"(`coach.class_basis`, 비중 맞추기가 적은 현금을 쓰지 않음), "더 넣을 수 있는 돈"은 먼저 닿는 한도까지, 손절 합산·처음 사는 자산군의 효과 판정, 배우기도 같은 기준, 옛 이름 금지 목록 한 곳(`oldScreenWords.json`), 관문의 ISSUES.md 구조 검사 보강, 정보 글자 13px 고정, Yahoo 매출 행 변경 대응. 이 묶음의 verifier 확인은 9회차에서.
- **핵심 수치(리드 재현, 2026-12-10 17시 관문 `-Screens`)**: 모든 단계 통과 — 백엔드 pytest **4,131 passed**, 날짜 옮김 세 번 각 4,131 passed, 프론트 tsc 0·vitest **912 passed**·oxlint·build·gen:api 변화 없음, 실제 장부 화면 점검 75회 0건, 보유 티커·비밀 0곳. 남은 것: ISSUE-125(문구 낮음), verifier 9회차.
- **verifier 9회차 후속(2026-12-11~14, 커밋 전)**: 비중 맞추기가 최대 비중을 한도까지 줄이고 줄마다 안내(`note_ko`)를 붙임, 규칙 점검 보류는 한도에 닿았을 때만(126·127·137), 사기 전 확인 지나침·확인 못 함 세기·`cash_under`, 손절선 이름 "최근 고점 기준", 현금을 적은 사람에게 분모 밝히기(129~132), 기업 재무 EPS를 순이익 ÷ 평균 주식 수로 계산하고 검산이 어긋나면 비움(134), 뉴스는 저장된 것을 바로 주고 배경에서 받음(135, 첫 방문 13초 → 5초, 두 번째 19초 → 0.01초), 화면 점검에 옛 이름·작은 글자 검사. 한 번 따른 비중 맞추기가 다시 할 일을 내지 않게(136, 현금 목표가 있는 경로와 이유 문장까지 138). 안내 문장이 어떤 장부에서도 사실이게(139: "다음에 이어서"는 다음 목록이 실제로 살 때만, 자산군이 밖에 남는 이유를 코드별로, 적은 자산군 0%는 범위 밖이면 전부 줄이고 줄에 이유, 성향은 적은 현금 목표를 먼저 빼고 주식:코인 비율로 나눔), 현금을 안 적었으면 "현금 적는 칸 열기" 버튼. 손계산(eval-097, 독립) 987 passed·xfail 0, 무작위 장부 6 × 2 × 2,500에서 거짓 문장·두 번째 목록·한도 초과 0(현금 목표가 있는데 현금을 안 적은 장부만 알려진 예외).
- **verifier 10회차(2026-12-21)**: 통과 — pytest 4,427 passed, 날짜 옮김 세 번 각 4,427, 프론트 vitest 954·tsc·oxlint·build, gen:api 변화 없음, 화면 점검 0, 손계산 8장부·무작위 11,000장부·같은 장부 API 262장부 문제 0. 남긴 낮은 것: ISSUE-140(허용 오차 0의 찌꺼기 문장), 141(규칙 점검 추가 매수 금액 줄이기가 API에 닿지 않음, 문서를 실제에 맞춤), 142(현금 목표 100% 성향). 다음 묶음에서 고친다.
- **핵심 수치(리드 재현, 2026-12-21 18시 관문 `-Screens`)**: 모든 단계 통과 — 백엔드 pytest **4,427 passed**, 날짜 옮김 +1·+45·+400일 각 4,427 passed, ruff check·format 통과, 프론트 tsc 0·vitest **954 passed**·oxlint 0·build·gen:api 변화 없음, 실제 장부 화면 점검 75회 0건, 보유 티커·비밀 0곳, ISSUES.md 구조 위반 0.
