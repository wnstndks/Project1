# ISSUES

팀이 찾은 문제를 모두 기록한다. 형식은 CLAUDE.md 「작업 기록」을 따른다.

범례
- 심각도
  - 치명: 지금 결과가 틀렸다. 다른 작업보다 먼저 고친다.
  - 높음: 전략 백테스트를 믿으려면 그 전에 반드시 고쳐야 한다.
  - 중간: 2단계 안에 고친다.
  - 낮음: 정확도나 편의에 관한 문제다.
- 원인에 "가설"이라고 적힌 것은 아직 확인하지 않았다는 뜻이다.
- 근거의 `file:line`은 커밋 c8216b6 기준이다.
- 1단계(진단, 2026-10-20)에서 등록한 항목은 verifier가 같은 날 검증했다. 판정은 조건부 통과이고 상세는 `VERIFICATION.md`에 있다. 각 항목의 '검증' 줄은 verifier가 갱신한다.
- 출처 표기: data=data-engineer, quant=quant-researcher, eval=evaluation-engineer, risk=risk-engineer. 원 보고서의 항목 번호를 함께 적는다.

## 상태 요약

| 번호 | 제목 | 심각도 | 담당 | 상태 |
|---|---|---|---|---|
| 001 | `final_only`가 봉을 언제 저장했는지 보지 않아 미완성 봉이 확정 봉으로 통과 | 치명 | data-engineer | 미해결 |
| 002 | 다시 받을 때 사라진 미완성 봉이 캐시에 남아 현재 모델 학습에 쓰임 | 높음 | data-engineer, quant-researcher | 미해결 |
| 003 | 서비스가 쓰는 run이 HEAD 코드보다 먼저 학습됨(학습·추론 피처 불일치) | 높음 | quant-researcher | 미해결 |
| 004 | OOS가 보유 종목만 저장되어 백테스트 대상이 실제 보유에 종속됨 | 높음 | quant-researcher | 미해결 |
| 005 | 홀드아웃 구간이 움직이고 열람 기록이 없으며 이미 두 번 열람됨 | 높음 | evaluation-engineer | 미해결 |
| 006 | OOS의 `fr`(종가→종가)을 손익에 쓰면 같은 봉 종가 체결이 됨 | 높음 | evaluation-engineer | 미해결 |
| 007 | `config_hash`가 하이퍼파라미터를 빼고 계산되고 `CONFIGS_TRIED`가 수동으로만 바뀜 | 높음 | quant-researcher, evaluation-engineer | 미해결 |
| 008 | edge가 전 자산 통합·전체 기간 기준이라 종목·시점 단위로 쓸 수 없음 | 높음 | evaluation-engineer | 미해결 |
| 009 | 전략 성과 검정이 없고 `report.compare`가 예측 열 이름에 묶여 있음 | 높음 | evaluation-engineer | 미해결 |
| 010 | Yahoo의 일시적 코인 봉 누락이 캐시 결측으로 남고, 패널은 봉 순번으로 shift함 | 높음 | data-engineer, quant-researcher | 미해결 |
| 011 | 실매매 플래그와 리스크 한도 설정이 없음 | 높음 | risk-engineer | 미해결 |
| 012 | 킬스위치·모의투자 기록·주문 관문이 없고 장부가 오염될 위험이 있음 | 높음 | risk-engineer | 미해결 |
| 013 | 불리언 파싱이 너무 관대해 실매매가 우발적으로 켜질 수 있음 | 중간 | risk-engineer | 미해결 |
| 014 | 테스트가 실제 `backend/.env` 값을 읽음 | 중간 | risk-engineer | 미해결 |
| 015 | `adj_close`가 배당을 세전으로 재투자해 원천징수 15%가 빠짐 | 중간 | data-engineer, evaluation-engineer | 미해결 |
| 016 | 코인을 USD 시세로 백테스트하면 업비트 KRW 손익과 달라짐 | 중간 | evaluation-engineer, data-engineer | 결정됨(D-014), 2단계 구현 |
| 017 | 기준선 ①(SPY·BTC 단순 보유) 자체가 MDD 20% 한도를 넘음 | 중간 | evaluation-engineer, risk-engineer | 미해결 |
| 018 | 보정하지 않은 p_up이 자산군마다 다른 방향으로 치우침 | 중간 | quant-researcher | 미해결 |
| 019 | 1d 신호는 비용과 회전율 때문에 불리함 | 중간 | quant-researcher | 미해결 |
| 020 | `LARGE_CAPS` 생존 편향 | 중간 | quant-researcher, evaluation-engineer | 미해결 |
| 021 | 공급자 경계에서 OHLC를 검증하지 않음 | 중간 | data-engineer | 미해결 |
| 022 | 실패나 결측을 조용히 다른 값으로 대체하는 경로 | 중간 | data-engineer, app-engineer | 미해결 |
| 023 | 환율 공백과 자산 간 달력 정렬 | 중간 | data-engineer | 미해결 |
| 024 | `^VIX`·`^VIX3M`·`^TNX` 종가가 장 마감 뒤 값일 수 있음(가설) | 중간 | data-engineer, quant-researcher | 미해결 |
| 025 | 실제 DB 시세 캐시가 사실상 비어 있음 | 중간 | data-engineer | 미해결 |
| 026 | `.gitignore`가 `.claude` 전체를 무시해 역할 정의가 커밋되지 않음 | 중간 | 사용자 | 보류 |
| 027 | `str(exc)`를 응답에 그대로 내보내는 패턴(향후 키 유출 경로, 가설) | 낮음 | risk-engineer, data-engineer | 미해결 |
| 028 | 홀드아웃 fold는 1년 내내 재학습하지 않음 | 낮음 | evaluation-engineer | 미해결 |
| 029 | 표본 기간 마지막 fold의 라벨이 홀드아웃 구간 가격을 사용 | 낮음 | evaluation-engineer | 미해결 |
| 030 | "backtest"라는 이름이 예측 OOS와 전략 백테스트에 겹침 | 낮음 | app-engineer | 보류 |
| 031 | 연도별 일관성이 부분 연도를 한 해로 셈 | 낮음 | evaluation-engineer | 미해결 |
| 032 | 셸에 `VIRTUAL_ENV`가 잡혀 있으면 `py -m uv`가 실패함 | 낮음 | 사용자 | 보류 |
| 033 | 문서·규칙 불일치(자리표시자, 추출기 기본값, 기록 폴더) | 낮음 | 리드, 사용자 | 미해결 |
| 034 | 백테스트 킬스위치 참고 집계가 연말 세금 납부를 일일 손실로 셈 | 낮음 | risk-engineer, evaluation-engineer | 해결됨 |
| 035 | 유명 투자자 데이터 출처의 품질 문제(ARK 펀드 갱신 중단, SEC User-Agent, 13F 중복 행) | 중간 | data-engineer, 사용자 | 부분 해결(SEC User-Agent는 사용자) |
| 036 | 스크린샷 가져오기가 수익률을 평균단가로 읽어도 미리보기가 `ok`로 통과시킴 | 높음 | data-engineer | 해결됨 |
| 037 | 범위 예측 `range_reason`이 검증 결과와 무관하게 `forward_test_pending`이라 화면이 "과거 검증 통과"로 과장 | 높음 | app-engineer(, evaluation-engineer) | 해결됨 |
| 038 | 홈 모델 상태 문장이 범위 기준선 우위를 "시장 평균보다 나았다"로 표현 | 중간 | app-engineer | 해결됨 |
| 039 | 1d 예측 `target_date`가 지난 날짜인데 "다음 거래일"로 표시 | 낮음 | app-engineer | 해결됨 |
| 040 | 추론 캐시 키가 세션 마감을 모르고 보유 주식의 마지막 봉 기준 예측이 하루 동안 만들어지지 않음 | 중간 | app-engineer | 해결됨(② 캐시 키) |
| 041 | Norges Bank 13F의 Q1·Q3 표가 기밀 처리로 비어 있어 최신 분기 스냅샷이 반년 동안 오류·stale | 중간 | data-engineer | 해결됨(직전 분기 fallback) |
| 042 | pypdf가 하원 PTR 양식의 small-caps 라벨 소문자를 NUL로 뽑아 행 구분이 깨짐 | 중간 | data-engineer | 해결됨(파서가 NUL 제거) |
| 043 | 백엔드가 `schema.d.ts`를 재생성한 뒤 하원 거래 테스트 픽스처가 `syncing`을 빠뜨려 `npm run build`(tsc)가 실패 | 중간 | app-engineer | 해결됨 |
| 044 | 하원 거래 카드의 "(하루 60건씩)" 문구가 백엔드 배치 동작·설정값과 다름 | 낮음 | app-engineer | 해결됨 |
| 045 | 하원 PTR 파서가 페이지 경계로 갈라진 금액 상한 행을 버리고, `D:` 둘째 줄을 가짜 unparsed로 세고, 점 표기 티커(`BRK.B`)를 정규화하지 않음 | 중간 | data-engineer | 해결됨 |
합계 45건: 치명 1, 높음 13, 중간 21, 낮음 10. 상태는 미해결 29, 해결·부분 해결 12, 보류 3, 결정됨 1(2026-10-23 갱신).

---

### [ISSUE-001] `final_only`가 봉을 언제 저장했는지 보지 않아 미완성 봉이 확정 봉으로 통과
- 현상: 코인 봉을 D일 마감 전에 캐시한 뒤 D+1 00:00 UTC가 지나서 다시 동기화하지 않고 읽으면, 그 미완성 봉이 확정 봉으로 반환된다. 합성 공급자로 재현했다(진짜 종가 2,146,985).
  - 10-19 23:55Z에 저장하고 10-20 00:05Z에 읽음(15분 TTL 안): 1,932,286(미완성) 반환
  - 10-19 06:00Z에 저장하고 10-20 00:40Z에 `max_age`=20h로 읽음: 1,932,286(미완성) 반환
  - 같은 조건에서 `max_age`=12h로 읽으면 다시 받아서 정상값이 나옴
- 원인: `get_history`는 `bar_is_final(symbol, date, now)`로 봉 날짜만 확인하고, 그 행을 봉 마감 후에 저장했는지는 보지 않는다. `price_bars`에는 저장 시각도 확정 여부 표시도 없다. `max_age` 경로와 15분 TTL 경로가 모두 동기화를 건너뛴다. `symbol_syncs.synced_at`은 현지(KST) naive 시각이다.
- 근거: `backend/app/services/market_data.py:100-106`(fresh 판정), `market_data.py:116-119`(final_only 판정). 재현 스크립트 `scratchpad\repro_partial.py`(data A1). 이 경로를 타는 호출처는 `backend/app/forecast/data.py:66`(참조 종목, `REFERENCE_MAX_AGE`=20h)과 `backend/app/services/forecasts.py:165`(track record, 12h).
- 해결: 2단계 wave A(data, 2026-10-21, D-016). 봉은 `bar_is_final(symbol, 날짜, synced_at)`일 때만 확정으로 돌려준다. `final_only` 읽기에서 지난 동기화 때 미완성이던 봉이 지금 마감됐으면 TTL·`max_age`와 무관하게 다시 받는다. `synced_at`은 naive UTC로 쓰고, 미래 시각이면 믿지 않는다. 스키마 변경 없음. `repro_partial.py` 5개 경우 모두 확정 종가 2,146,985.45 반환. 테스트 `test_market_data.py::test_bar_cached_in_progress_is_refetched_once_it_closes` 등 7개.
- 검증: verifier 확인(2026-10-20). `repro_partial.py`를 실행해 5개 경우 중 두 경우(15분 TTL 안, `max_age`=20h)에서 미완성 종가 1,932,286.90이 반환됐다(진짜 2,146,985.45). `market_data.py:99-106,116-119` 코드와 `synced_at`이 현지 naive 시각인 것도 확인했다.

### [ISSUE-002] 다시 받을 때 사라진 미완성 봉이 캐시에 남아 현재 모델 학습에 쓰임
- 현상: demo.db의 BTC/ETH/XRP/SOL 2026-10-19 봉이 다음 날 시가와 이어지지 않는다. 24시간 시장이라 D 종가와 D+1 시가는 거의 같아야 한다(정상 예: 10-18 종가 82,017.60, 10-19 시가 82,012.34).

  | 코인 | 10-19 종가(캐시) | 10-20 시가 |
  |---|---|---|
  | BTC | 82,800.32 | 81,844.43 (10-19 저가 81,942보다 낮음) |
  | ETH | 2,419.45 | 2,405.06 |
  | SOL | 105.20 | 104.93 |
  | XRP | 1.3078 | 1.3028 |

  Yahoo가 나중에 돌려준 BTC 10-19 확정 종가는 81,853.54다. 캐시 값 82,800.32보다 1.16% 낮고 10-20 시가와 이어진다. 따라서 캐시 봉은 미완성이었다.

  영향받은 것: 현재 모델 run `20261020T135115-4514d73e`(data_end 2026-10-19, 04:51 UTC 학습)에서 이 네 코인의 10-19 피처 행과, 기간별 타깃 한 행씩(1d는 10-18 행, 1w는 10-12 행, 1m은 09-19 행). 전체 패널 중 극히 일부다. 이 run으로 그 시점에 화면에 보여 준 예측도 영향을 받았다. `forecast_log`의 기준가(base_price)도 미완성 봉 값으로 저장됐지만, 채점은 캐시 adj_close를 다시 읽으므로 채점에는 영향이 없다. 실제 DB 캐시의 마지막 봉 하나도 그날 마감 전에 저장된 진행 중 봉이었다.
- 원인: Yahoo가 진단 시점(2026-10-20 07:00 UTC)에 10-19 코인 봉을 일시적으로 주지 않았다(07:36 UTC에 다시 받자 복구, ISSUE-010). 갱신은 upsert만 하고 응답에 없는 날짜를 지우지 않으므로, 그 사이 예전에 저장된 진행 중 봉이 남았다. 날짜가 지나자 ISSUE-001 때문에 "확정"으로 쓰였다. 미완성 봉이었다는 근거는 BTC 확정 종가 81,853.54와 캐시값 82,800.32의 차이(1.16%)다.

  이 상태는 영구적이지 않다. 다음 stale 동기화에서 마지막 봉 10일 전부터 다시 받아 upsert하므로 덮인다. 겹치는 구간에서 마지막 봉 하나만 다르면 `_rescaled`는 발동하지 않는다. 다만 그 사이에 학습이나 추론이 돌면 미완성 봉이 쓰인다. 현재 run `20261020T135115`는 이미 미완성 봉으로 학습됐다. 영구히 남는 영향은 이 run과 그 시점에 화면에 보여 준 예측이다.
- 근거: `backend/app/services/market_data.py:177-189`(stale 재동기화), `market_data.py:272`(`_upsert`), `backend/app/services/forecasts.py:154-180`(채점 경로), demo.db 조회(data A2, A9), verifier의 `gap.py` 재실행(07:36 UTC, VERIFICATION.md 반박·수정 1).
- 해결: 2단계 wave A(data, 2026-10-21, D-016). 다시 받은 결과에 없는 봉 중 저장 당시 미완성이던 것은 지운다(`_prune`). 저장 당시 확정이던 봉은 남긴다. 연속성 검사는 `app/data/quality.py`(코인 시가-전일 종가 0.5% 초과 `open_gaps`). 재학습은 quant 담당으로 남음.
- 검증: 부분 확인(2026-10-20). demo.db 수치는 그대로 확인했다. 07:36 UTC에 Yahoo가 10-19 봉을 다시 주며, BTC 확정 종가 81,853.54는 캐시 82,800.32와 +1.16% 다르다. 미완성 봉이었다는 근거가 된다. 다만 원인 중 'Yahoo가 10-19를 주지 않는다'는 일시적이었고, 다음 stale 동기화(OVERLAP 10일)의 upsert로 캐시는 스스로 고쳐진다. `forecast_log.base_price`는 track record 채점에 쓰이지 않는다(`forecasts.py:141` 저장, `:154-183` 채점은 캐시 adj_close를 다시 읽음). 심각도 재검토와 문서 수정 요청은 VERIFICATION.md 참고.

### [ISSUE-003] 서비스가 쓰는 run이 HEAD 코드보다 먼저 학습됨(학습·추론 피처 불일치)
- 현상: `current.json`은 13:51에 학습한 run `20261020T135115-4514d73e`를 가리킨다. 그 뒤 15:31 커밋 c8216b6에서 네 가지가 바뀌었다.
  - `FALLEN_COINS` 10종 추가
  - 주식 행의 `dxy` 지연을 0일에서 1일로 변경
  - `MIN_RANK_ASSETS` 추가
  - conformal을 보정 전(raw) 분위수 기준으로 수정

  두 run 모두 meta의 FALLEN_COINS가 0종이다. 그래서 추론 때 다음 두 가지가 학습 때와 다르다.
  - 서비스가 dxy를 1일 늦춰 만든 피처를, dxy를 당일로 학습한 모델에 넣고 있다.
  - 추론 때 `load_inputs`가 `reference_symbols()`로 FALLEN_COINS 10종까지 불러오므로, `latest_ranks`의 코인 순위 피처 비교군이 학습 때 15종에서 최대 25종으로 바뀐다(verifier V-1).

  저장된 conformal 오프셋, edge 판정, OOS도 HEAD 코드로 만든 것이 아니다. 디스크의 run OOS에는 HEAD 코드가 쓰는 `*_raw` 열이 없다. FALLEN_COINS 10종은 두 DB 어느 캐시에도 없다. Yahoo에서는 모두 받아진다(각 1,988~3,266봉, LUNC는 2022년 붕괴 포함). XMR(고점 대비 −16%)과 ZEC(−32%)는 지금 기준으로 "몰락한 코인"으로 보기 어렵다.
- 원인: 모델을 다시 학습하지 않은 채 패널과 유니버스 코드만 바뀌었다.
- 근거: `git show c8216b6 -- backend/app/forecast/{panel,universe,walkforward}.py`, `backend/artifacts/global/runs/*/meta.json`(quant A1), run의 `oos_{h}.csv.gz` 열 목록(`*_raw` 없음), `backend/app/forecast/data.py:85-99`, `backend/app/forecast/panel.py:233-259`(verifier V-1), `backend/app/forecast/universe.py:29-32,47`, `backend/app/forecast/panel.py:33`, 다운로드 확인 `scratchpad\fallen.py`(data A8).
- 해결: 2026-10-21 HEAD 코드로 재학습했다. run `20261021T163606-f5e2aae3`(설정 3, 해시 617b587dcee7, data_end 2026-10-20)이고 current.json이 이 run을 가리킨다(quant). XMR·ZEC는 FALLEN_COINS에서 뺐다(`universe.py`). `latest_ranks(..., peers=)`를 추가했고, meta["universe"]가 학습 때 순위 비교군을 기록한다. 남은 일은 두 가지다. ① 서비스(`services/forecasts.py:114`)가 `latest_ranks(panel, rows, peers=run.meta["universe"])`를 넘기는 것(app-engineer, D-011과 같은 시점) ② 데이터 수정이 끝난 뒤 리드 지시로 재학습(설정 3)하는 것.
- 검증: verifier 확인(2026-10-20). 두 run 모두 meta의 universe에 FALLEN_COINS가 0종이고 `config_hash`가 같다. 디스크 run의 oos에 HEAD가 쓰는 `*_q10_raw`/`*_q90_raw` 열이 없다. c8216b6 diff로 dxy 지연, MIN_RANK_ASSETS, raw conformal 변경을 확인했다. 추론 시 순위 피처 비교군에 FALLEN_COINS가 들어가는 불일치도 추가로 있다(VERIFICATION.md V-1).

### [ISSUE-004] OOS가 보유 종목만 저장되어 백테스트 대상이 실제 보유에 종속됨
- 현상: `oos_{h}.csv.gz`에는 사용자의 보유 종목만 들어 있다. report 점수는 유니버스 전체 표본 외 결과로 계산된다. SPY나 BTC-USD를 보유하지 않으면 기준선과 비교할 자료조차 없다.
- 원인: `train.py`가 화면 표시용으로 `backtests[h] = oos[oos["symbol"].isin(held)]`만 저장한다.
- 근거: `backend/app/forecast/train.py:99`, `backend/app/forecast/store.py:56-57`(quant A2, eval E-5).
- 해결: 완료(2026-10-21, quant). run `20261021T163606-f5e2aae3`(설정 3, 해시 617b587dcee7, data_end 2026-10-20)에 `oos_universe_{1d,1w,1m}`가 생겼다(68종, 보유 전용 종목 0). `train.py`가 `oos_universe_{h}.csv.gz`를 함께 저장한다. 내용은 참조 유니버스 전체이고 보유 전용 종목은 뺀다. 열은 oos_{h}와 같고 `universe_group`(strategy/large_cap/training_only)이 추가된다. 읽기는 `store.Run.universe_oos(h)`이다. `oos_{h}`는 그대로 둔다.
- 검증: verifier 확인(2026-10-20). `oos_1d/1w/1m` 세 파일의 종목 수가 meta의 held 수와 같고, report 점수는 유니버스 전체 OOS로 계산된다. `train.py:99`, `store.py:56-57`.

### [ISSUE-005] 홀드아웃 구간이 움직이고 열람 기록이 없으며 이미 두 번 열람됨
- 현상: 홀드아웃 시작일이 `dates.max() - 365일`이라 데이터가 늘 때마다 앞으로 밀린다. 그래서 새 홀드아웃의 대부분은 이미 본 구간이다. 학습할 때마다 홀드아웃을 채점하지만 몇 번 봤는지 기록하지 않는다. artifacts에 `data_end`=2026-10-19인 run이 두 개(11:25, 13:51) 있고 둘 다 report에 홀드아웃 점수가 있다. 그 사이 설정이 바뀌었다(ISSUE-007). quant의 순위 가설(H1)도 홀드아웃 IC를 본 뒤에 착안했다.
- 원인: 횟수 관리를 수동 상수 `CONFIGS_TRIED`(Bonferroni)에만 맡기고 있다.
- 근거: `backend/app/forecast/cv.py:35-36,49-52`, `backend/app/forecast/report.py:21-25`, `backend/app/forecast/train.py:78`, `backend/artifacts/global/runs/`의 run 두 개(eval E-1, quant A4).
- 해결: eval 2단계 wave A 구현(2026-10-21, verifier 검증 전). `cv.HOLDOUT_START = "2025-10-19"`로 고정하고 `PurgedWalkForward.fixed_holdout`의 기본값으로 썼다(D-019). 열람 기록은 `docs/dev/holdout_log.jsonl`(추가 전용)에 남긴다. `cv.open_holdout`은 같은 열람의 반복을 거부한다(전략은 설정 해시당 한 번, 예측은 (해시, data_end)당 한 번). 카운터를 올리지 않은 새 해시도 거부한다. 1단계의 두 열람은 소급 기록했다. 전략 홀드아웃은 `evaluation.open_strategy_holdout`이 돌려주는 `HoldoutAccess`가 있어야 날짜 범위(`holdout_window`)를 받을 수 있다. quant가 반영한 내용: `train(..., holdout_log=...)`가 walk_forward 전에 `open_holdout("forecast", ...)`를 부르고, 거부되면 학습 전에 멈춘다. `main()`은 `cv.HOLDOUT_LOG`를 넘기고 테스트는 None을 넘긴다. 남은 경로: `services/forecasts.py:426`의 앱 내 재학습은 holdout_log를 넘기지 않아 기록 없이 돈다(app-engineer 다음 투입 때 처리, D-011과 함께). wave B의 전략 홀드아웃은 `open_strategy_holdout`으로 한 번만 열고, 그 기록이 로그에 남아야 한다. 테스트는 `tests/test_forecast.py`의 `test_holdout_*`, `test_committed_holdout_log_*`.
- 검증: verifier 확인(2026-10-20). `cv.py:35-36`의 `dates.max() - 365일`을 확인했다. 두 run 모두 data_end 2026-10-19이고 report에 holdout 점수가 있다.

### [ISSUE-006] OOS의 `fr`(종가→종가)을 손익에 쓰면 같은 봉 종가 체결이 됨
- 현상: `fr_h = log p(t+h) − log p(t)`이고 p는 adj_close다. 이를 손익으로 쓰면 신호가 나온 봉 D의 종가에 체결한 것과 같아 CLAUDE.md 규칙 위반이다. 그런데 피처는 D 종가가 나와야 계산된다. OOS에는 시가(open)가 없다.
- 원인: 예측 라벨로 설계된 값이다(예측 용도로는 의도된 동작).
- 근거: `backend/app/forecast/panel.py:139-149`, `backend/app/forecast/walkforward.py:74-77`(eval E-6, quant A6).
- 해결: eval 2단계 wave A 구현(2026-10-21, verifier 검증 전). `app/strategy/backtest.py`의 `run_backtest`는 결정일 D의 다음 봉 시가에 체결한다(주식 다음 XNYS 세션, 코인 D+1 00:00 UTC). `fr`은 쓰지 않고, 분할 수정 open/close와 배당 이벤트를 쓴다(D-008, D-020). 테스트는 `tests/test_backtest.py`의 `test_fill_is_the_next_open_never_the_signal_bar`(체결일·체결가 확인)와 `test_position_on_bar_t_depends_only_on_signals_before_t`(cut 이후 결정을 바꿔도 cut일까지의 포지션·평가액이 같음)다.
- 검증: verifier 확인(2026-10-20). `panel.py:145`(`log_p.shift(-h) - log_p`)와 `walkforward.py:76`을 확인했고, oos 열에 open이 없다. 지금은 백테스트 코드가 없어 잠재 위험이다.

### [ISSUE-007] `config_hash`가 하이퍼파라미터를 빼고 계산되고 `CONFIGS_TRIED`가 수동으로만 바뀜
- 현상: 두 run의 `config_hash`가 `06aea83d5b7d`로 같다. 그런데 그 사이 하이퍼파라미터가 바뀌었다(조기 종료, `min_child_samples` 500, 학습률 0.02. models.joblib 5.97MB → 2.28MB). 첫 run의 report.json에는 `configs_tried` 키가 없다. 지금 값 `CONFIGS_TRIED`=2는 디스크의 run 두 개와 맞는다(`_prune`이 3개를 유지하므로 실행은 2번). 하지만 그 뒤 c8216b6에서 유니버스·피처·보정을 바꿨으므로 다음 학습은 세 번째 설정이다. 예전 LSTM(`app/ml`)을 같은 데이터에서 시도한 횟수에 넣을지도 정해지지 않았다.
- 원인: 해시가 피처 이름, 엔진, cv 설정만 포함한다. 하이퍼파라미터는 `models.py`에 하드코딩되어 있고, 유니버스와 CONTEXT 지연도 해시에 들어가지 않는다.
- 근거: `backend/app/forecast/train.py:46-48`, `backend/app/forecast/models.py:117,119`(LightGBM 학습률·min_child_samples), `models.py:92-93,151-162`(시간순 조기 종료), `backend/app/forecast/report.py:24-25`(eval E-2, quant A3).
- 해결: quant 부분 완료(2026-10-21). `train.run_config`가 해시 대상을 모은다. 대상은 panel 버전·상수, 피처, 모델 파라미터·분위수·조기 종료, 기준선 파라미터, cv, CONTEXT 종류·지연, 설계된 참조 유니버스다. 보유와 `CONFIGS_TRIED`는 해시에 넣지 않는다. meta에는 `config`, `config_hash`, `configs_tried`를 저장한다. 테스트는 `tests/test_panel.py`. 남은 담당: evaluation-engineer(`CONFIGS_TRIED`=3, 해시가 바뀌었는데 카운터가 그대로이면 막는 검사, 전략용 `STRATEGY_CONFIGS_TRIED` 신설, D-004). LSTM 포함 여부는 evaluation-engineer가 2단계에서 정해 DECISIONS.md에 기록한다. eval 부분(eval 2단계 wave A 구현(2026-10-21, verifier 검증 전)): `report.CONFIGS_TRIED`=3, LSTM은 세지 않음(D-018). 카운터 검사는 `cv.open_holdout`이 한다. 기록에 없는 새 해시인데 configs_tried가 기존 최댓값보다 크지 않으면 거부한다(D-019). train.py에서 호출하는 일은 quant에 요청했다. `STRATEGY_CONFIGS_TRIED`=2는 `app/strategy/evaluation.py`에 있다.
- 검증: verifier 확인(2026-10-20). `config_hash` 06aea83d5b7d가 같다. 첫 run report에 `configs_tried` 키가 없다. models.joblib 5,968,546 → 2,284,098 bytes. `_prune`은 현재 run 외 2개를 남긴다(`store.py:65-68`). 근거 줄 번호 수정 요청은 VERIFICATION.md 참고.

### [ISSUE-008] edge가 전 자산 통합·전체 기간 기준이라 종목·시점 단위로 쓸 수 없음
- 현상: edge는 기간(3) × 지표(2) 단위로 주식과 코인을 합쳐 판정한다. CLAUDE.md는 "edge가 없는 종목"이라고 하지만 종목별 edge는 없다. 판정에는 2016~2026 전체 표본 외 결과와 홀드아웃을 쓴다. 그래서 이 판정으로 2018년 신호를 켜고 끄면 미래 정보를 쓰는 셈이다. 현재 run은 6개 비교 모두 edge가 없다(PROGRESS.md 1단계 표). 이대로라면 모든 신호가 '우위 없음'이다.
- 원인: 설계상 단위가 풀링이고 판정이 한 번만 계산된다.
- 근거: `backend/app/forecast/report.py:90-121`, `backend/app/forecast/train.py:31-35`, `backend/app/services/forecasts.py:254`(eval E-3, quant A5).
- 해결: eval 2단계 wave A 구현(2026-10-21, verifier 검증 전). `report.compare_all`이 자산군 × 기간 × 지표(direction·range·rank) 18개를 한 Holm 묶음(m=18, 빠진 비교는 p=1로 채움)으로 판정한다. 시점 기준 edge는 `report.PointInTimeEdge.edge_at(as_of, asset_class, horizon)`이다. as_of까지 목표가 확정된 walk_forward 행만 쓰는 확장 창이다. 확정 여부는 실제 목표 종료 봉(`target_end_dates`)으로 판단한다(verifier B-1 수정, 휴장일 누수 제거). 이 창은 홀드아웃 행은 쓰지 않는다. 실서비스 순위 edge는 `FORWARD_CONFIRMED`가 비어 있어 항상 False(`forward_test_pending`)다(D-018). report 키가 `"{자산군}:{지표}"`로 바뀌어서 `services/forecasts.py`(app-engineer)가 읽는 `direction`/`range` 키는 다음 재학습 run부터 없다. 그래서 화면 edge는 app-engineer가 투입될 때까지 False다(안전한 쪽). 기준은 낮추지 않았다. 테스트는 `test_rank_comparison_*`, `test_point_in_time_edge_*`, `test_live_rank_edge_*`. 남은 일: quant(train.py에서 `compare_all` 사용, signals.py가 `report.EdgeStatus`를 import), app-engineer(화면에서 자산군별 키 읽기).
- 검증: verifier 확인(2026-10-20). `report.py:109-121`, `forecasts.py:254-255`. report.json의 6개 비교가 모두 edge False다.

### [ISSUE-009] 전략 성과 검정이 없고 `report.compare`가 예측 열 이름에 묶여 있음
- 현상: `compare`가 `{model}_q10`, `{model}_p_up` 같은 열을 직접 읽어서 수익률 시계열을 넣을 수 없다. 기준선 대비 초과수익 검정, Sharpe 차이 검정, Deflated Sharpe, 순위 정보(IC) 비교가 없다. Brier나 pinball 손실이 좋아진다고 비용 차감 후 수익이 나는 것은 아니다. 참고로 gbdt의 자산군 내 IC t는 walk_forward 구간에서 약 3이지만 edge 판정에는 들어가지 않는다.
- 원인: 예측 평가 전용으로 만들어졌다.
- 근거: `backend/app/forecast/report.py:78-106`, `backend/app/forecast/metrics.py:39-48,87-102`(eval E-4, quant B·C S1).
- 해결: eval 2단계 wave A 구현(2026-10-21, verifier 검증 전).
  - `report.compare_losses(기준선 손실, 모델 손실, lags, 홀드아웃 쌍)`이 일반 함수다. 기존 `compare(oos, model, baseline, metric, lags)`는 그대로 쓸 수 있고, 기존 테스트 10개도 그대로 통과한다(합성 데이터 CV에 `fixed_holdout=None`만 추가).
  - `metrics`에 추가한 함수: `mean_test`(HAC t), `stationary_bootstrap_p`(Politis-Romano, 평균 블록 20일), `sharpe_difference`(Ledoit-Wolf 2008 HAC 델타 방법), `deflated_sharpe`(Bailey-López de Prado 2014), `wilson_lower`, `year_share`(부분 연도 제외).
  - 전략 검정과 D-015 ① 판정은 `app/strategy/evaluation.py`의 `excess_return_test`, `sharpe_test`, `adoption_gate`이고, `STRATEGY_CONFIGS_TRIED`=2다.
  - 순위 비교(자산군 내 IC 대 0, HAC t, Holm m=18, 연도 일관성, 홀드아웃)를 추가했다(D-018).
- 검증: verifier 확인(2026-10-20). `report.py:78-106`이 `{model}_p_up`/`{model}_q*` 열을 직접 읽는다. 전략 검정 함수는 없다.

### [ISSUE-010] Yahoo의 일시적 코인 봉 누락이 캐시 결측으로 남고, 패널은 봉 순번으로 shift함
- 현상: 2026-10-20 07:00 UTC 무렵 yfinance 1.7.0에 BTC/BNB/ADA를 10-16~10-20으로 요청하자 10-19 하루만 빠졌다. 그때 FALLEN_COINS 10종도 10-18까지만 왔다. 07:36 UTC에 verifier가 다시 요청했을 때는 BTC/BNB/ADA 모두 10-19를 반환했고, FALLEN_COINS도 10-19까지 왔다(봉 수 1,989~3,267). 그런데 그 사이에 동기화된 demo.db 캐시에는 10-20은 있고 10-19가 없는 코인이 AVAX를 포함해 11종 남아 있다(BNB, ADA, DOGE, TRX, LTC, LINK, AVAX, DOT, BCH, XLM, ETC). 과거 결측도 있다: AVAX-USD는 2020-07-15~09-21에 69일이 비어 있다(10-19를 합치면 70일). 패널의 타깃과 수익률은 날짜가 아니라 봉 순번으로 `shift`한다. 그래서 중간에 날짜가 빠지면 "1일" 수익률이 실제로는 2일 수익률이 된다.
- 원인: Yahoo 일시 누락이다(07:36 UTC 재요청 때 복구, 이유는 미확인). 일시적인 누락이라도 그 순간 받은 캐시에는 구멍이 남는다. 봉 순번 shift는 코드로 확인했다. 그래서 캐시의 결측이 패널에서는 기간이 어긋난 수익률이 된다. 따라서 달력 기준 결측 검사와 날짜 기준 shift는 여전히 필요하다.
- 근거: `scratchpad\gap.py`, `scratchpad\quality.py`(data A3), verifier의 `gap.py`·`fallen.py` 재실행(07:36 UTC, VERIFICATION.md 반박·수정 1, 3), `backend/app/forecast/panel.py:78-79,145`(`_log_ret`, `asset_targets`).
- 해결: data 쪽 2단계 wave A(2026-10-21). 달력 기준 결측 검사(`calendar.expected_dates`, `python -m app.data.quality`), 캐시 중간 결측 재요청(`MarketDataService.refill_gaps`), 엄격 로더는 결측이 있으면 예외. 추가 관찰: 10-21 01:46 UTC에도 Yahoo가 코인 23종 모두 10-20 봉만 빼고 10-21(진행 중) 봉을 줬다. 10-20 07:00 UTC의 10-19 누락과 같은 형태라 '자정 뒤 몇 시간 동안 전날 봉이 빠진다'는 가설로 본다(미확인). 다음 갱신의 겹침 구간에서 채워진다. AVAX 2020-07-15~09-21 69일은 재요청에도 Yahoo에 없다. 날짜 기준 shift는 quant 담당.
- 검증: 부분 확인(2026-10-20). 봉 순번 shift(`panel.py:78-79,145`)와 AVAX 2020년 공백(2020-07-15~09-21, 69일)을 확인했다. 07:36 UTC에 다시 요청하니 BTC/BNB/ADA와 FALLEN_COINS 10종 모두 10-19를 반환했다. Yahoo 누락은 일시적이었다. 10-19가 없는 코인은 10종이 아니라 AVAX를 포함한 11종이다.

### [ISSUE-011] 실매매 플래그와 리스크 한도 설정이 없음
- 현상: `Settings`에 `live_trading`, MDD 한도, 1회 주문 상한, 일일 손실 한도, 종목 비중 상한이 하나도 없다. `.env.example`에도 없다. `backend/app/strategy/` 디렉터리도 없다.
- 원인: 전략 단계를 아직 시작하지 않았다.
- 근거: `backend/app/config.py:11-41`, `backend/.env.example`(risk A1).
- 해결: 2단계 wave A 구현(risk-engineer, verifier 확인 전). `config.py`에 `live_trading`(기본 false), `risk_max_drawdown`(0.20, 0 < x ≤ 0.20), `risk_daily_loss_limit`(0.03), `risk_max_order_fraction`(0.05), `risk_max_order_krw`(선택, 빈 값은 미설정), `risk_max_position_weight`(0.20), `strategy_budget_stock`/`strategy_budget_crypto`(0.80/0.20, 합 ≤ 1), `paper_initial_capital_krw`(10,000,000)를 추가했다. `.env.example`에는 `AM_LIVE_TRADING=false`와 주석 처리한 기본값을 적었다. 레버리지·공매도 금지는 `risk.check_order`·`cap_weights`·`target_weights`의 고정 규칙이다. 테스트: `tests/test_risk.py`(기본값, 범위 밖 MDD 거부), `test_paper.py`(예산 합 > 1 거부), `test_execution.py::test_no_file_turns_live_trading_on`(저장소의 .py/.toml/.json/.md 등에서 실매매를 켜는 패턴 0건).
- 검증: verifier 확인(2026-10-20). `config.py:11-41`에 해당 필드가 없다. `.env.example`의 키는 2개뿐이다. `backend/app/strategy/`가 없다. 저장소 전체(.venv, node_modules 제외)에 `live_trading=true` 패턴은 0건이다.

### [ISSUE-012] 킬스위치·모의투자 기록·주문 관문이 없고 장부가 오염될 위험이 있음
- 현상: 주문 실행 코드, 킬스위치, 모의투자 테이블이 모두 없다. 지금 실제 주문이 나갈 경로는 없다. 보유 현황은 `transactions`에서 계산하므로 모의 체결을 `transactions`에 쓰면 실제 보유와 화면·예측·시뮬레이션이 모두 바뀐다. `app/db/models.py`와 마이그레이션은 어느 역할의 담당 파일 목록에도 없었다.
- 원인: 아직 구현하지 않았다. 역할을 정의할 때 DB 계층이 빠졌다.
- 근거: `backend/app/db/models.py`, `backend/alembic/env.py:7`, `backend/app/services/forecasts.py:44`(`held_symbols`가 `transactions`를 읽음), `.claude/agents/*.md`(risk A4, A5, A6).
- 해결: 2단계 wave A 구현(risk-engineer, verifier 확인 전).
  - `strategy/risk.py`: 백테스트와 공유하는 순수 함수(`cap_weights`, `target_weights`, `check_order`, `plan_rebalance`, `rebalance_orders`, `apply_decision`, `max_drawdown`, `adopt_strategy`, `kill_switch_triggers`, `portfolio_breach`). `backtest.py`가 그대로 import한다(D-003).
  - `strategy/execution.py`: 유일한 주문 관문 `execute`(킬스위치 → `check_order` → `live_trading is True`일 때만 `live_factory()`를 지연 호출, 지금은 NotImplementedError). `KillSwitch`는 `kill_switch_events`에 추가만 하고 최신 행이 상태다. 상태를 못 읽으면 발동으로 본다(fail-closed). 해제는 `actor="user"`만 가능하다.
  - `strategy/paper.py`: `python -m app.strategy.paper run|fill|score`. 추론(엄격 로더 `load_daily`만 사용, `services/forecasts.py` 경로 미사용) → `signals.decide`(S1-1w) → `risk.target_weights` → `execute`(paper) → `paper_signals` 기록. 매일 가상 계좌를 평가해 마지막 해제 이후 MDD·일일 손실 초과, 음수 현금·수량(leverage), 평가 불가(stale_data)면 킬스위치를 켜고, 켜진 동안의 신호는 `halted`로 기록하고 주문하지 않는다. 체결은 다음 봉 시가 ± 슬리피지와 전날 환율, 비용은 `backtest.CostModel`과 같다. 채점은 목표일 종가 총수익(배당 15% 원천징수)과 같은 기간 SPY/BTC. `transactions`에는 쓰지 않는다.
  - 테이블·마이그레이션: `models.py` 끝의 `KillSwitchEvent`, `PaperSignal`(유일 키 strategy_id·symbol·as_of), revision `e67d73f03bf8`. 실서비스 순위 edge는 D-006에 따라 꺼져 있어(`paper.no_live_edge`) 지금 기록은 모두 '우위 없음'이다.
  - 테스트: `tests/test_paper.py`(35건: 체결·장부·채점 순수 함수, FakeProvider로 run→fill→score 전 과정, 킬스위치 MDD·일일 손실·해제 후 재감시·stale_data·leverage·상태 읽기 실패, 승인 뒤 체결 전 발동이면 대기 주문 취소(해제해도 되살리지 않음), transactions 0행, 실매매 팩토리 호출 0회), `test_execution.py`(12건), `test_risk.py`(52건).
- 검증: verifier 확인(2026-10-20). `.claude/agents/*.md`의 담당 파일에 `app/db/`가 없다. `forecasts.py:44-49` `held_symbols`가 transactions를 읽는다. `alembic/env.py:7`.

### [ISSUE-013] 불리언 파싱이 너무 관대해 실매매가 우발적으로 켜질 수 있음
- 현상: `live_trading: bool`로 선언하면 pydantic이 `"1"`, `"yes"`, `"on"`, `"y"`, `"t"`를 모두 True로 받아들인다.
- 원인: pydantic의 기본 bool 변환 규칙이다.
- 근거: `TypeAdapter(bool).validate_python(s)` for `['yes','on','1','y','t']` → 모두 True(risk A2).
- 해결: 2단계 wave A 구현(risk-engineer, verifier 확인 전). `config.py`의 `_strict_bool`(`mode="before"`)이 bool 값과 `"true"`/`"false"`(대소문자 무시, 공백 제거)만 받고, `"1"`, `"yes"`, `"on"`, `"y"`, `"t"`, `"tru"`, 빈 문자열 등은 ValidationError로 시작을 실패시킨다. `execute`는 `settings.live_trading is True`(동일성 비교)일 때만 실매매 경로를 연다. 테스트: `test_risk.py::test_live_trading_rejects_anything_but_the_exact_words`.
- 검증: verifier 확인(2026-10-20). `TypeAdapter(bool)`이 'yes','on','1','y','t','TRUE'를 모두 True로 받는다.

### [ISSUE-014] 테스트가 실제 `backend/.env` 값을 읽음
- 현상: `get_settings()`는 `lru_cache`에 `env_file=backend/.env` 설정이고, conftest에 설정을 격리하는 장치가 없다. 사용자가 `.env`에서 실매매를 켜면 테스트도 그 값을 본다.
- 원인: 지금까지는 테스트가 설정값에 크게 의존하지 않았다.
- 근거: `backend/app/config.py:14-16,44-46`, `backend/tests/conftest.py`(risk A3).
- 해결: 2단계 wave A 구현(risk-engineer, verifier 확인 전). `test_risk.py`·`test_execution.py`·`test_paper.py`의 설정 픽스처가 모든 `AM_*` 환경 변수를 지우고 `get_settings.cache_clear()` 후 `Settings(_env_file=None)`을 만든다. conftest는 바꾸지 않았다(D-012). 다른 테스트 파일은 여전히 `get_settings()`를 거칠 수 있지만, 실매매 경로를 타는 코드는 이 세 파일만 시험한다.
- 검증: verifier 확인(2026-10-20). `config.py:14-16,43-45`. `tests/`에서 `get_settings`, `_env_file`, `AM_` 참조는 0건이다.

### [ISSUE-015] `adj_close`가 배당을 세전으로 재투자해 원천징수 15%가 빠짐
- 현상: 패널, 타깃, 예측 track record가 `adj_close`를 쓴다(Yahoo `auto_adjust=False`). 배당 종목의 `adj_close/close` 최솟값은 0.61~0.99다(XOM 0.61, SPY 0.824). SPY 단순 보유 기준선을 `adj_close`로 계산하면 실제보다 유리하다. 대략 SPY 배당수익률 약 1.3% × 15% ≈ 연 0.2%p 차이다. 분할로 생긴 가격 점프는 2015년 이후 없다.
- 원인: 한국 거주자는 미국 배당에서 15%를 원천징수당하는데 `adj_close`는 세전 기준이다.
- 근거: demo.db 조회(data A7), `backend/app/forecast/panel.py:88,139`.
- 해결: data 쪽 2단계 wave A(2026-10-21). `app/data/series.total_return_index(close, dividends, withholding)`, `DailyBars.total_return(withholding)`. 실제 캐시 ETF 15종+주식 4종에서 w=0 결과와 adj_close의 최대 상대 차이 1.4e-6. w=15%면 연 0.09~0.69%p 낮다(SPY 0.28%p). 백테스트 적용은 eval 담당. eval 부분(eval 2단계 wave A 구현(2026-10-21, verifier 검증 전)): `run_backtest`는 adj_close를 쓰지 않는다. 배당락일에 (전날 종가 기준 보유 수량 × 주당 배당 × (1 − 15%))를 현금으로 받고 환전 비용을 낸다. 전략과 기준선이 같은 함수를 쓴다(`test_dividends_are_paid_net_of_withholding_on_the_ex_date`).
- 검증: verifier 확인(2026-10-20). adj_close/close 최솟값은 XOM 0.6116, SPY 0.8240, AMZN 1.0이다. 주식 종가의 일간 |log 수익률| 최대는 0.43(NFLX)로, 분할 크기의 점프가 없다. 연 0.2%p는 추정치(산식만 확인).

### [ISSUE-016] 코인을 USD 시세로 백테스트하면 업비트 KRW 손익과 달라짐
- 현상: OOS는 BTC-USD 등 달러 시세 기준이다. 하지만 CLAUDE.md상 업비트·빗썸 코인은 KRW로 거래·평가한다. 그래서 김치 프리미엄 변동과 USD/KRW 변동이 손익에 들어가지 않는다. 업비트 KRW 시계열은 지금 2021-10-20부터 5년치만 받아 둔 상태다.
- 원인: 예측 패널이 Yahoo `*-USD`로 만들어졌다.
- 근거: `backend/app/forecast/universe.py:24-27`, CLAUDE.md 「거래 통화」(quant A7). 의견이 갈린다. quant는 체결 통화(업비트 KRW) 기준 손익을, eval은 USD 시세를 주로 쓰고 KRW로 환산하며 업비트는 민감도로 볼 것을, risk는 수익률 곡선을 KRW 하나로 통일할 것을 제안했다(eval C, risk A10).
- 해결: 결정됨(D-014), 2단계 구현 — 담당: evaluation-engineer(백테스트), data-engineer(업비트 KRW 시계열). 주 기준은 코인 USD 시세 × 거래일 USD/KRW로 계산한 KRW 평가다. 업비트 KRW 시세와 업비트 수수료로 계산한 결과는 2021-10 이후 구간에서 민감도로 함께 보고한다. eval 부분(eval 2단계 wave A 구현(2026-10-21, verifier 검증 전)): `run_backtest`는 KRW로 평가하고, 업비트 KRW 시세·수수료 민감도는 `load_inputs(..., upbit=True)`로 같은 엔진에 넣는다. 예비 기준선 ①(2021-11~2025-10-18): USD×환율 CAGR 17.3%, 업비트 KRW 17.7%.
- 검증: 사실 확인(2026-10-20). `universe.py:24-27`이 모두 `*-USD`다. 보류 결정은 검증 대상이 아니다.

### [ISSUE-017] 기준선 ①(SPY·BTC 단순 보유) 자체가 MDD 20% 한도를 넘음
- 현상: adj_close 기준 고점 대비 최대 하락폭은 다음과 같다.

  | 기준선 | 하락폭(시점) |
  |---|---|
  | SPY | −33.7%(2020-03-23), −24.5%(2021~22년) |
  | BTC | −83.4%(2018-12-15), −76.6%(2021~22년) |

  둘 다 MDD 20% 한도를 넘는다. 따라서 한도를 지키는 전략은 원래 수익률에서 단순 보유에 지는 것이 정상일 수 있다.
- 원인: MDD 20% 한도는 전략에만 걸리고 기준선에는 걸리지 않는다(규칙상 의도된 차이).
- 근거: demo.db adj_close로 계산(VERIFICATION.md 반박·수정 4), CLAUDE.md 「리스크 한도」(eval 추가 관찰, quant A8). 세후·원화 기준 수치는 2단계 백테스트에서 다시 계산한다.
- 해결: eval 2단계 wave A 구현(2026-10-21, verifier 검증 전). `baselines.baseline_1_suite`가 기준선 ①(SPY 0.8 + BTC 0.2, 월 리밸런싱)과 진단용 변형(리밸런싱 없음, SPY 100%, BTC 100%, 변동성 맞춤 k = min(1, σ전략/σ기준선))을 같은 `run_backtest`로 계산한다(D-021). 순 Sharpe 차이와 Deflated Sharpe는 `evaluation.sharpe_test`다. 예비 실데이터 결과(2017-01-01~2025-10-18, KRW, 비용·세금 차감, 마지막 날 전량 매도): 기준선 ① MDD 32.1%, SPY 30.2%, BTC 82.8%로 셋 다 20%를 넘는다(PROGRESS.md 「기준선 ① 예비」). risk-engineer 부분(`adopt_strategy`)은 `adoption_gate`가 그대로 호출한다.
- 검증: verifier 확인, 가설 → 사실(2026-10-20). demo.db Yahoo 일봉 adj_close 기준 SPY MDD −33.7%(2020-03-23), 2021~22년 −24.5%. BTC −83.4%(2018-12-15), 2021~22년 −76.6%. 두 기준선 모두 20%를 넘는다.

### [ISSUE-018] 보정하지 않은 p_up이 자산군마다 다른 방향으로 치우침
- 현상: walk_forward 구간에서 초과 p_up(`gbdt_p_up − climatology_p_up`)의 중앙값은 코인 +0.017/+0.037/+0.060, 주식 −0.007/−0.014/−0.018이다(1d/1w/1m, 결과값 미사용). `q10 > 0`이거나 `q90 < 0`인 행은 0%다. 이 수치는 디스크 run의 `oos_{h}.csv.gz`에서 계산했으므로 보유 종목만 담긴 표본이고(ISSUE-004) 유니버스 전체가 아니다. 전체 OOS를 저장한 뒤 다시 계산한다.
- 원인: p_up에는 확률 보정이 없고 conformal은 q10·q90에만 적용된다. Brier가 climatology보다 나쁜 것과 같은 원인으로 본다(가설).
- 근거: `backend/app/forecast/walkforward.py:42-49`, `oos_{h}.csv.gz` 분포(quant A9).
- 해결: 신호 구현 완료(2026-10-21, `strategy/signals.py`). 재학습 run `20261021T163606-f5e2aae3`의 전체 OOS로 다시 계산했다(walk_forward, 전략 유니버스, 결과값 미사용). 초과 p_up 중앙값은 코인 +0.015/+0.036/+0.062, 주식 −0.007/−0.012/−0.014다(1d/1w/1m). q10>0 또는 q90<0인 행은 여전히 0%다. 치우침은 그대로이므로 자산군 내 순위를 쓰는 설계를 유지한다. 신호는 자산군 안의 상대 순위를 쓴다(S1). 신뢰도는 원래 p_up이 아니라 시점 기준의 과거 적중률로 낸다. 원래 p_up으로 기준값을 잡으면 "코인 매수, 주식 매도"라는 자산군 베팅이 되기 때문이다.
- 검증: 부분 확인(2026-10-20). 중앙값 +0.017/+0.037/+0.060, −0.007/−0.014/−0.018과 'q10>0 또는 q90<0 = 0%'를 재현했다. 다만 이 수치는 보유 종목만 담긴 oos 파일에서 나왔고, 유니버스 전체가 아니다(ISSUE-004). 원인은 가설로 유지한다.

### [ISSUE-019] 1d 신호는 비용과 회전율 때문에 불리함
- 현상: 기대수익 |q50×scale|의 자산군별 중앙값이 1d는 코인 15bp·주식 10bp, 1w는 89bp·54bp, 1m은 388bp·204bp다. 초과 p_up의 1차 자기상관은 1d 0.63, 1w 0.89, 1m 0.93이다. 자기상관은 종목마다 날짜순 lag-1 자기상관을 구한 뒤 종목 평균을 낸 값이고, 종목 중앙값으로는 0.61/0.88/0.94다(evaluation-engineer 재계산). 모두 walk_forward 구간이고, 보유 종목만 담긴 디스크 run의 `oos_{h}.csv.gz`에서 계산했다(ISSUE-004). D-008의 1d 제외 근거도 같은 표본이다. 전체 OOS를 저장한 뒤 다시 확인한다.
- 원인: 1d 예측은 신호 크기가 작고 날마다 크게 바뀐다. 업비트 왕복 수수료(약 10bp)에 스프레드와 슬리피지까지 더하면 1d의 예상 우위가 상쇄된다.
- 근거: `oos_{h}.csv.gz` walk_forward 구간 분포(quant A10).
- 해결: S1은 1w(주)와 1m(보조)만 쓰고 1d는 제외했다(D-008). 재학습 run의 전체 OOS로 다시 계산한 수치(walk_forward, 전략 유니버스, 결과값 미사용)는 다음과 같다(quant, 2026-10-21). |q50×scale| 중앙값은 1d 코인 11.8bp·주식 5.1bp, 1w 77bp·28bp, 1m 353bp·107bp다. 초과 p_up 자기상관(종목별 평균)은 1d 0.62/0.66, 1w 0.92/0.85, 1m 0.94/0.89다. 1w에서 기대수익이 등록 허들(주식 0.80%, 코인 0.60%)을 넘는 행은 주식 4.7%, 코인 59.6%다.
- 검증: 부분 확인(2026-10-20). |q50×scale| 중앙값 15/10, 89/54, 388/204bp를 재현했다. 자기상관도 원 수치(종목별 평균 0.63/0.89/0.93)를 그대로 재현했다(중앙값은 0.61/0.88/0.94). 표본 한계는 ISSUE-018과 같다.

### [ISSUE-020] `LARGE_CAPS` 생존 편향
- 현상: `LARGE_CAPS`는 2026년 기준 대형주를 사후에 고른 목록이다. 예측 학습용으로 묶어 쓰는 것은 괜찮지만, 이 유니버스로 횡단면 전략을 백테스트하면 성과가 과대 추정된다. 주식 IC도 이 유니버스에서 계산됐다.
- 원인: 상장 폐지 종목이 없는 현재 기준 유니버스다(`universe.py` 모듈 설명에 이미 적혀 있음).
- 근거: `backend/app/forecast/universe.py:7-10,19-23`(quant A11).
- 해결: 미해결 — 2단계 담당: evaluation-engineer(전략 유니버스는 지수·섹터 ETF와 코인 4종으로 하고, 대형주 결과는 참고용으로 따로 보고, D-008), quant-researcher(신호 대상 유니버스 반영). quant 부분 완료(2026-10-21): `universe.strategy_symbols()`가 S1 유니버스이고, 대형주는 `s1.large_cap_reference`로 따로 돌린다. eval 부분(eval 2단계 wave A 구현(2026-10-21, verifier 검증 전)): 순위 edge 검정(`compare_all`, `PointInTimeEdge`)은 `rank_symbols=universe.strategy_symbols()`만 쓴다. 대형주 결과는 판정에 들어가지 않는다(D-018).
- 검증: verifier 확인(2026-10-20). `universe.py:7-10,19-23`.

### [ISSUE-021] 공급자 경계에서 OHLC를 검증하지 않음
- 현상:
  - `^VIX` 2026-10-19 봉은 open/high/low가 0인데 그대로 저장돼 있다.
  - `KRW=X`는 3,071봉 중 274봉에서 종가가 [저가, 고가] 범위를 벗어난다(중앙값 0.07%, 최대 1.47%, 2023-12-18).
  - `KRW=X`의 고가/저가 비율이 5%를 넘는 날이 6일이다(최대 11.25%, 2025-11-28).
- 원인: 공급자가 종가 NaN만 거른다.
- 근거: `backend/app/data/yfinance_provider.py:37`(data A4).
- 해결: 2단계 wave A(data, 2026-10-21, D-017). 모든 공급자 응답에 `quality.validate_bars` 적용: 종가·수정 종가가 없거나 0 이하면 버림, 시가·고가·저가가 깨진 봉은 남기고 경고 로그와 `ohlc_ok=False`, 범위 밖 종가는 품질 보고서에서만 셈. FX·지수의 고가·저가는 쓰지 않는다. 재수집 후 깨진 봉은 ICP-USD 2021-05-10 1개(^VIX 10-19는 Yahoo가 고쳐서 정상).
- 검증: verifier 확인(2026-10-20). `^VIX` 10-19 open/high/low/volume이 0이다. KRW=X 범위 밖 종가 274봉(최대 1.47% 2023-12-18, 중앙값 0.07%), 고가/저가 5% 초과 6일(최대 11.25% 2025-11-28). `yfinance_provider.py:37`.

### [ISSUE-022] 실패나 결측을 조용히 다른 값으로 대체하는 경로
- 현상: FakeProvider와 FakeExtractor는 설정값으로만 선택되고, 실제 실행에서 Fake로 넘어가는 경로는 없다. 다만 다음과 같은 경로가 있다.
  - `usd_krw_lookup`: 환율 봉이 없으면 모든 과거 날짜에 오늘 환율을 쓰고, 첫 봉보다 이른 날짜에는 첫 봉 환율을 쓴다. 확정 봉 필터도 없다.
  - `services/forecasts.py:283`: 환율 대체 경로가 `final_only` 없이 시세를 읽는다.
  - `forecast/data.py`: 오류가 나거나 봉이 300개 미만이면 경고만 남기고 제외한다. SPY나 BTC-USD가 빠지면 beta 피처가 NaN이 된 채 학습이 진행된다.
- 원인: 기능 저하를 허용하는 설계다. 또 "빈 응답에도 `synced_at`이 갱신된다"는 확인됐다(verifier 재현). 기존 sync가 있고 TTL이 지난 상태에서 공급자가 빈 목록을 주면 `synced_at`이 앞으로 간다(verifier `scratchpad\verifier\empty_refresh.py`, V-2). 그래서 갱신이 실패해도 캐시가 "최신"으로 표시되고, ISSUE-001과 겹치면 미완성 봉의 수명이 늘어난다. 남은 가설은 yfinance가 레이트 리밋이나 일시 오류 때 실제로 예외 대신 빈 DataFrame을 돌려주는가 하나다.
- 근거: `backend/app/services/market_data.py:140-152`, `backend/app/services/forecasts.py:281-284`, `backend/app/forecast/data.py:62-70`, `market_data.py:155` 이하 `_sync`(data A5).
- 해결: data 쪽 2단계 wave A(2026-10-21). 빈 응답이면 `synced_at`을 갱신하지 않음(테스트 `test_empty_refresh_does_not_advance_synced_at`). `usd_krw_lookup(start, strict=True)`. 엄격 로더 `app.forecast.data.load_daily`·`load_usd_krw`는 결측·오래된 값·공급자 실패를 `DataUnavailableError`로 멈춘다. `load_inputs`는 SPY·BTC-USD와 CONTEXT 종목이 없으면 예외. `forecasts.py:283`은 app-engineer 담당으로 남음(D-011).
- 검증: verifier 확인(2026-10-20). 세 경로를 코드로 확인했다. 가설 중 '빈 응답이어도 `synced_at`이 갱신된다'는 코드 경로(`market_data.py:177-221`)와 재현(`scratchpad\verifier\empty_refresh.py`)으로 확인했다. yfinance가 레이트 리밋 때 빈 DataFrame을 주는지는 미확인이다.

### [ISSUE-023] 환율 공백과 자산 간 달력 정렬
- 현상: `KRW=X`는 평일만 있다(주말 0개). 평일 결측 8일(예: 2025-01-01, 2017-07-11, 2019-05-22), 최장 공백 5일(2025-04-17 → 04-22), 전일과 종가가 같은 날 17일이 있다. 2% 넘게 움직인 날이 15일 있다(예: 2016-06-27, 2022-12-01 −3.5%). 이 날들이 실제 사건일인지는 대조한 근거가 없다(미확인). `^VIX`는 미국 휴장일(2026-05-25, 09-07)에 봉이 있고, `DX-Y.NYB`는 휴장일 봉이 3개다.
- 원인: Yahoo의 FX·ICE 일정이 NYSE 달력과 다르다. 휴장일 봉과 주말 공백은 데이터 오류가 아니다. 2% 초과 변동일이 실제 변동인지 데이터 오류인지는 확인하지 않았다.
- 근거: demo.db 조회, `scratchpad\quality.py`(data A6), `backend/app/services/market_data.py:140-152`(forward-fill 상한 없음).
- 해결: 2단계 wave A(data, 2026-10-21). `app/data/series.align_daily`(행 D = D+1 00:00 UTC, forward-fill 상한, `age_days`), `load_usd_krw`(상한 5일). FRED DEXKOUS(뉴욕 정오 고시)와 대조: Yahoo 2% 초과 15일 중 7일은 FRED도 같은 방향으로 1% 넘게 움직였다(2016-06-27, 2016-11-10, 2020-03-25, 2022-11-14, 2022-12-01, 2025-04-10, 2025-05-05). 나머지 8일은 FRED에 대응하는 움직임이 없다(가설: Yahoo 종가 시각·호가 오류). 두 출처 수준 차이는 중앙값 −0.08%, |차이| 99분위 1.5%. Yahoo 평일 결측 8일 중 5일은 FRED에 값이 있다.
- 검증: 부분 확인(2026-10-20). 평일 결측 8일, 최장 공백 5일(2025-04-17→04-22), 2% 초과 15일, VIX 휴장일 봉 2개, DXY 휴장일 봉 3개를 확인했다. '15일 모두 실제 사건일과 일치'는 근거가 없다.

### [ISSUE-024] `^VIX`·`^VIX3M`·`^TNX` 종가가 장 마감 뒤 값일 수 있음(가설)
- 현상: 주식 행은 이 지표들을 지연 0일로 본다. Yahoo의 VIX 종가가 16:15 ET 값이라면, 장 마감 뒤 15분 정보를 쓰는 셈이다.
- 원인: 가설, 확인 필요.
- 근거: `backend/app/forecast/universe.py:41-48`(quant A6).
- 해결: 미해결 — 2단계 담당: data-engineer(종가 시각 확인), quant-researcher(장 마감 뒤라면 지연을 1로 바꾸고 재학습 설정에 포함). quant 부분 완료(2026-10-21): 종가 시각이 확인되지 않아 보수적으로 주식 행의 VIX·VIX3M·TNX(와 vix_term) 지연을 1로 바꿨다. 설정 3에 포함된다. 백테스트가 다음 봉 시가에 체결하므로 체결 측면의 영향은 없다(D-008).
- 검증: 미확인, 가설 유지(2026-10-20). 코드상 지연 0만 확인했다(`universe.py:41-42,48`). 종가 시각은 확인하지 않았다.

### [ISSUE-025] 실제 DB 시세 캐시가 사실상 비어 있음
- 현상: `asset_manager.db`에는 일부 종목만 캐시돼 있고, SPY, BTC-USD, KRW=X, 유니버스 시세가 없다. 유니버스 전체는 `demo.db`에만 있다(Yahoo 실데이터, BTC 2021-11-08 종가 67,566으로 확인).
- 원인: 가설. 지금까지 학습이 다른 DB 파일을 대상으로 실행된 것으로 보인다.
- 근거: 실제 DB 읽기 전용 조회(data A9, eval도 같은 결과 확인).
- 해결: 2단계 wave A(data, 2026-10-21). 실제 DB의 `symbol_syncs`를 지우고 77종을 다시 받았다(유니버스 68종 + CONTEXT 4종 + KRW=X + 업비트 4종, 2015-01-01부터, 실패 0). price_bars·symbol_syncs에만 썼다. 결측은 AVAX 70일, 업비트 KRW-ETH·XRP 2017-10-21~23, DX-Y.NYB 2일, ^TNX 1일, KRW=X 평일 8일, 그리고 Yahoo 코인 전부 10-20(ISSUE-010).
- 검증: verifier 확인(2026-10-20). 실제 DB(symbol_syncs·price_bars만 열람)에는 SPY/BTC-USD/KRW=X가 0봉이고 유니버스 시세도 없다. demo.db에는 유니버스 전체가 있고 BTC 2021-11-08 종가는 67,566.83이다. demo.db 10-16~10-18 BTC 종가는 지금 Yahoo 응답과 같다.

### [ISSUE-026] `.gitignore`가 `.claude` 전체를 무시해 역할 정의가 커밋되지 않음
- 현상: `.gitignore` 마지막 줄의 `.claude` 규칙이 디렉터리 전체를 무시해서 `.claude/agents/*.md`가 추적되지 않는다. 새로 클론하면 역할 정의가 없다. 파일 끝에 줄바꿈도 없어서 `>>`로 규칙을 덧붙이면 두 규칙이 한 줄로 붙어 모두 깨진다. 민감 파일(`*.db`, `.env`, `backend/artifacts/`)은 잘 막혀 있고 기록에도 없다.
- 원인: c8216b6에서 "Claude Code 개인·임시 파일" 규칙으로 추가됐다.
- 근거: `git check-ignore -v .claude/agents/risk-engineer.md` → `.gitignore:38:.claude`, `tail -c` 확인 결과 마지막 바이트가 `e`(risk A8).
- 해결: 보류(`.gitignore`는 담당자가 없고, 커밋 여부는 사용자가 판단할 일이다. TODO_FOR_ME.md에 등록했다). 제안: `.claude/*` + `!.claude/agents/`로 바꾸고 마지막에 줄바꿈을 넣는다.
- 검증: verifier 확인(2026-10-20). `git check-ignore` → `.gitignore:38:.claude`, 마지막 바이트 'e', `git ls-files .claude` 0건. `docs/dev/`는 무시되지 않아 커밋 시 공개된다.

### [ISSUE-027] `str(exc)`를 응답에 그대로 내보내는 패턴(향후 키 유출 경로, 가설)
- 현상: 두 API 키는 `SecretStr`이고 Finnhub 키는 헤더로 보내므로 지금 유출 경로는 없다. 다만 `str(exc)`를 응답이나 작업 상태로 그대로 보내는 곳이 있다. 나중에 업비트 주문 API(access/secret 키, JWT)를 붙이면 같은 패턴으로 키나 계좌 정보가 흘러나갈 수 있다.
- 원인: 가설(앞으로의 위험). 지금 해당 요청에는 비밀값이 없다.
- 근거: `backend/app/data/upbit_provider.py:73`, `backend/app/data/yfinance_provider.py:53,60,77`, `backend/app/services/news.py:158`, `backend/app/services/forecasts.py:431`, `backend/app/services/predictions.py:147`, `backend/app/main.py:54-58`(risk A7).
- 해결: risk-engineer 몫은 2단계 wave A에 구현(verifier 확인 전). `execution.execute`는 브로커 예외를 고정 문구("주문 전송 실패", "실매매 브로커가 없음")로 바꾸고 로그에는 예외 타입만 남긴다. `paper.py`도 데이터 오류를 고정 문구(`RunReport.skipped`, 킬스위치 `detail`)와 예외 타입 로그로만 남겨, 엄격 로더의 예외 문구(공급자 `str(exc)` 포함)가 기록에 들어가지 않는다. 테스트: `test_execution.py::test_broker_errors_never_leak_secrets`(가짜 키·계좌번호를 심은 예외 → 결과·로그에 없음), `test_paper.py::test_unpriced_account_trips_stale_data`, `test_missing_inference_data_records_no_signal_and_sends_nothing`. 브로커 키 설정 항목은 실매매를 구현할 때까지 만들지 않는다. data-engineer 몫(공급자 예외 문구)은 미해결.
- 검증: verifier 확인(2026-10-20). 인용한 줄이 모두 `{exc}`/`str(exc)`를 응답이나 작업 상태로 보낸다. 키는 `SecretStr`(`config.py:27,34`)이다.

### [ISSUE-028] 홀드아웃 fold는 1년 내내 재학습하지 않음
- 현상: 표본 기간 fold는 91일마다 재학습하는데, 홀드아웃은 시작 시점 모델 하나로 365일을 예측한다. 운영(분기 재학습)과 조건이 다르다.
- 원인: `walk_forward`가 홀드아웃을 fold 하나로 처리한다(보수적 설계).
- 근거: `backend/app/forecast/cv.py:49-52`, `backend/app/forecast/walkforward.py:108`(eval E-7).
- 해결: eval 2단계 wave A 구현(2026-10-21, verifier 검증 전). 바꾸지 않기로 했다(D-019). 홀드아웃은 시작 시점 모델 하나로 예측한다. 운영보다 보수적이고, 홀드아웃이 참고용(D-015 ②)이 되었기 때문이다. 예측 report 수치는 바뀌지 않는다.
- 검증: verifier 확인(2026-10-20). `walkforward.py:108`, `cv.py:49-52`.

### [ISSUE-029] 표본 기간 마지막 fold의 라벨이 홀드아웃 구간 가격을 사용
- 현상: 표본 기간 마지막 fold는 홀드아웃 시작일 직전까지 이어진다. 그 끝부분 행의 목표값은 최대 32일 동안 홀드아웃 가격을 본다. 영향은 표본 기간 점수에만 있다. 학습과 conformal 보정 구간은 퍼지되어 있다.
- 원인: `folds()`가 홀드아웃 앞에 퍼지 간격을 두지 않는다(코드로 확인).
- 근거: `backend/app/forecast/cv.py:44-47`, `backend/app/forecast/walkforward.py:52-57`, `backend/tests/test_forecast.py:109-120`(학습 쪽만 검사, eval E-8).
- 해결: eval 2단계 wave A 구현(2026-10-21, verifier 검증 전). `PurgedWalkForward.folds`의 마지막 테스트 블록이 `holdout_start − (horizon_days + embargo_days)`에서 끝난다(`walk_forward_end`). verifier B-1 이후 퍼지 폭 전체를 빼도록 바꿨다. 주식 21세션은 최대 35일에 걸치기 때문이다. 그래서 walk_forward 목표값이 홀드아웃 가격을 쓰지 않는다. 테스트는 `test_walk_forward_targets_stop_before_the_holdout`. 다음 재학습(설정 3)부터 walk_forward 행이 기간별로 4~32일 줄어든다.
- 검증: verifier 확인(2026-10-20). `cv.py:44-47`의 마지막 fold `test_end`가 `holdout_start`이고 퍼지가 없다. 학습(`train_end = start - gap`)과 보정(`walkforward.py:52-57`)은 퍼지된다.

### [ISSUE-030] "backtest"라는 이름이 예측 OOS와 전략 백테스트에 겹침
- 현상: 기존 `Run.backtest`, `ForecastService.backtest`는 예측 OOS를 화면에 보여 주는 용도다. 새 `strategy/backtest.py`와 헷갈린다.
- 원인: 이름을 먼저 쓴 쪽이 예측 화면이다.
- 근거: `backend/app/forecast/store.py:34-38`, `backend/app/services/forecasts.py:370-387`(eval E-9).
- 해결: 보류(서비스·API 이름은 app-engineer 담당이고, 이번 단계에는 app-engineer를 투입하지 않는다, D-010). 그 사이 전략 쪽은 `run_backtest`라는 이름으로 구분한다.
- 검증: 사실 확인(2026-10-20). `store.py:34-38`, `forecasts.py:370-387`.

### [ISSUE-031] 연도별 일관성이 부분 연도를 한 해로 셈
- 현상: 몇 달뿐인 첫 해나 홀드아웃 직전 해도 다른 해와 같은 가중치로 센다.
- 원인: `groupby(year).mean()` 뒤 부호 비율을 낸다.
- 근거: `backend/app/forecast/report.py:96-97`(eval E-12).
- 해결: eval 2단계 wave A 구현(2026-10-21, verifier 검증 전). `metrics.year_share`는 그해 관측의 첫날~마지막 날이 182일 미만인 해를 뺀다. report 비교, 시점 기준 edge, 전략 연도 일관성에 모두 쓴다. 평가 변경이라 설정 3 report부터 적용한다(D-018). 테스트는 `test_year_share_leaves_out_partial_years`.
- 검증: verifier 확인(2026-10-20). `report.py:96-97`.

### [ISSUE-032] 셸에 `VIRTUAL_ENV`가 잡혀 있으면 `py -m uv`가 실패함
- 현상: `py -m uv run pytest`가 `backend\.venv\Scripts\python.exe: No module named uv`로 실패한다.
- 원인: 셸에 `VIRTUAL_ENV=backend\.venv`가 잡혀 있으면 `py`가 venv의 파이썬을 고른다(`py -0p`에서 `*` 표시로 확인).
- 근거: 실행 오류, `py -0p` 출력(eval E-11).
- 해결: 보류(사용자 환경 문제라 TODO_FOR_ME.md에 등록). `py -3.11 -m uv ...`를 쓰거나 `VIRTUAL_ENV`를 해제한다. CLAUDE.md 명령 절에 한 줄 추가할지는 리드가 판단한다.
- 검증: verifier 확인(2026-10-20). `py -m uv --version` → `No module named uv`, `py -0p`의 `*`가 `backend\.venv`다. `py -3.11 -m uv`로 우회해 모든 검증을 실행했다.

### [ISSUE-033] 문서·규칙 불일치(자리표시자, 추출기 기본값, 기록 폴더)
- 현상:
  - CLAUDE.md의 `Kaggle [대회명]`, `MDD [20]%`가 자리표시자 그대로다.
  - CLAUDE.md는 스크린샷 추출기를 Claude 기준으로 설명하지만, 실제 기본값은 `import_extractor="ollama"`다.
  - `docs/dev/`와 `backend/app/strategy/`가 없었다.
- 원인: 팀 규칙이 새로 추가됐다.
- 근거: `backend/app/config.py:31`, CLAUDE.md 「매매 신호·전략 규칙」(data A10, quant A12, risk A9, eval E-10).
- 해결: 미해결 — 2단계 담당: 리드. `docs/dev/`는 1단계 문서화로 만들었다(STRATEGIES.md는 quant-researcher가 2단계에 작성). 자리표시자는 D-001·D-002로 운영하면서 사용자 확정을 기다린다(TODO_FOR_ME.md). 추출기 설명은 리드가 CLAUDE.md를 갱신할 때 맞춘다.
- 검증: verifier 확인(2026-10-20). `config.py:31` 기본값 `ollama`, CLAUDE.md 자리표시자 두 곳.

### [ISSUE-034] 백테스트 킬스위치 참고 집계가 연말 세금 납부를 일일 손실로 셈
- 현상: S2-1d 백테스트(데모 자본 1억원 기준)의 킬스위치 참고 발동 1회(2024-12-31)는 그날 평가액이 −3.06% 줄어서 생겼다. 그중 약 −2.80%p는 그날 낸 2024년 양도세(약 350만원)이고, 시장 움직임은 약 −0.26%였다. d2의 2025-10-18 발동도 마지막 날 매도·세금 정산일과 겹친다. 기준선의 발동 횟수에도 같은 경우가 섞여 있을 수 있다(가설).
- 원인: `summarize`가 세금을 낸 뒤의 평가액 곡선으로 `kill_switch_triggers`를 계산한다. 세금 납부일의 평가액 감소가 일일 손실 3%로 잡힌다.
- 근거: verifier 재현 `scratchpad\verifier\s2_killswitch_check.py`. 평가액은 2024-12-30 125,082,105원에서 2024-12-31 121,253,775원으로 줄었고, `tax_by_year[2024]`는 3,505,083원이다. 코드는 `backend/app/strategy/backtest.py`의 `settle_taxes`(12-31 납부)와 `summarize`의 `kill_switch_triggers(eq, ...)`.
- 해결: 판정에는 영향이 없다. 채택 판정은 킬스위치를 끈 MDD로 하고(D-003), 발동 날짜는 참고용이다. 리드 결정으로 risk 방식을 채택했다(2026-10-22, 최종 해결). 백테스트와 모의투자가 같은 킬스위치 규칙을 쓴다(D-003).
  - risk: `risk.kill_switch_triggers(..., flows=)`와 `portfolio_breach(..., flows=)`. 일일 손실 규칙에서 그날 계좌 밖으로 나가거나 들어온 돈(세금, 입출금)을 뺀다. 낙폭 규칙은 세금을 낸 곡선 그대로 센다. flows를 넘기지 않으면 이전과 같다.
    - 일일 손실을 시장 손익으로 센 이유: 일일 손실 킬스위치는 하루짜리 이상 손실을 잡는 장치다. 연말 세금 납부로 운영이 매년 멈추면 오탐이다.
    - 낙폭은 세금을 포함한 이유: 세금은 실제 비용이고, 채택 MDD도 같은 세후 곡선으로 잰다(D-003, 백테스트와 운영의 규칙 일치). 입출금이 생기면 낙폭도 그만큼 보정해야 한다. 지금은 모의투자와 백테스트 모두 입출금이 없어 해당하지 않는다.
    - 모의투자(`paper.py`)는 세금·입출금을 모형화하지 않는다. 그래서 운영 킬스위치는 이 이슈의 영향을 받지 않았고, flows도 넘기지 않는다.
  - eval:
    - `run_backtest`가 날짜별 세금 납부액을 `BacktestResult.tax_paid`에 남긴다.
    - `summarize`가 `flows=-tax_paid`로 넘긴다.
    - 세금 납부일·청산일의 발동(이제 낙폭 규칙만 해당)은 `kill_switch_on_settlement_days`로 따로 표시한다.
    - 판정과 성과 수치는 바뀌지 않는다. 채택 MDD는 `max_drawdown`(세후 곡선)으로 계산하고 킬스위치를 쓰지 않는다. 테스트는 `summarize`에서 킬스위치 항목을 뺀 모든 값이 flows 유무와 무관하게 같은지 확인한다.
  - 영향: 이전 보고(wave A·B, wave C)의 `kill_switch_count`는 수정 전 방식으로 센 값이다. S2-1d의 1회(2024-12-31)는 새 방식에서 0회다. 기준선 횟수는 다시 계산하지 않았다(참고값).
- 검증: verifier 재현(2026-10-22). 세금을 빼면 그날 손실은 3% 한도 아래다. eval 테스트 `tests/test_backtest.py::test_kill_switch_daily_loss_leaves_out_taxes_paid`: 곡선이 3% 넘게 떨어진 세금 납부일이 발동으로 세지 않는다.
  - risk 테스트(`tests/test_risk.py`):
    - `test_daily_loss_leaves_out_taxes_and_other_cash_flows`
      - 이 이슈 수치는 flows가 없으면 발동하고, 세금을 flows로 넘기면 발동하지 않는다.
      - 같은 날 시장 −4%는 세금이 있어도 발동한다.
      - 입금은 손실을 가리지 않는다.
    - `test_drawdown_still_counts_taxes_paid`
  - 전체 405개가 통과했다. verifier 재확인 완료(2026-10-22): `_daily_loss`는 1 − (오늘 − flow)/어제이고 summarize가 flow = −세금을 넘기므로 세금이 더해져 손실에서 빠진다. 이 이슈 수치로 계산하면 (121,253,775 + 3,505,083) / 125,082,105 → 손실 0.26%라 발동하지 않는다. 낙폭 규칙과 채택 MDD는 세금을 낸 곡선 그대로다. 운영 킬스위치(`paper.py`의 `kill_switch_triggers`·`portfolio_breach` 호출)에는 flows를 넘기지 않아 동작이 바뀌지 않는다(fail-closed 유지). S2의 낙폭은 10.7%라 새 방식에서 발동은 0회가 맞다.

### [ISSUE-035] 유명 투자자 데이터 출처의 품질 문제(ARK 펀드 파일 갱신 중단, SEC User-Agent, 13F 중복 행)
- 현상(2026-10-22 확인):
  - ARK 보유 CSV(`assets.ark-funds.com/fund-documents/funds-etf-csv/`) 6개 중 ARKF·ARKX는 `Last-Modified` 2026-01-02, ARKW는 2026-10-06에서 멈춰 있다. ARKK·ARKG·ARKQ는 당일(10/22) 자료다. 펀드 페이지가 쓰는 `/api/fund/holdings/{id}`는 HTTP 500(HTML)을 돌려줘 대안이 없다. 예전 `ark-funds.com/wp-content/uploads/...` 경로는 301 → 404.
  - SEC EDGAR는 User-Agent가 `"asset-manager-dev (local test)"`처럼 연락처가 없으면 "Undeclared Automated Tool" 페이지로 거부한다. `앱이름 이메일` 형식이면 통과한다.
  - 13F 정보표는 같은 종목이 보고 주체(자회사·공동 운용자)별로 반복된다(Berkshire 2026-06-30: 89행 중 Apple 12행). 수정 보고서 `13F-HR/A`는 `amendmentType`이 `NEW HOLDINGS`(비공개였던 종목 추가)인 경우가 있어 원본을 대체하면 안 된다(Berkshire 2025-08-14, Pershing 2025-04-16 모두 NEW HOLDINGS).
  - Scion(마이클 버리)의 마지막 13F-HR은 2025-11-03 제출(2025-09-30 기준)이고 이후 제출이 없다. Appaloosa는 CIK가 둘인데 `0001006438`(APPALOOSA MANAGEMENT LP)은 2016년 이후 제출이 없고 `0001656456`(Appaloosa LP)이 현재 제출자다.
  - ARK 티커 열에 Bloomberg 거래소 접미가 붙는 행이 있다(`RKLB UQ`, `DKNG UW`). 현금·사모(OpenAI, Kalshi)·워런트 행은 티커가 비어 있고 CUSIP 자리에 내부 코드(`X9USDGSFT`, `PPOPENAIC`)가 있다. OpenFIGI는 이런 값과 SEDOL(`B3Z5T14`)에 `Invalid idValue format`, 케이맨 CINS(`G6683N103`, NU)에 `No identifier found`를 돌려준다.
- 원인: 출처 측 사정(ARK의 파일 발행 중단, SEC 접근 정책, 13F 서식 구조). 앱 코드 문제가 아니다.
- 근거: `curl -D -`로 받은 응답 헤더와 본문, `data.sec.gov/submissions/CIK*.json`, 각 제출의 `primary_doc.xml`(`backend/app/data/guru_provider.py` 모듈 docstring에 요약).
- 해결(`guru_provider.py`):
  - 가장 최신 펀드 파일보다 7일 넘게 오래된 펀드는 합산에서 빼고 스냅샷 `note`에 펀드와 날짜를 적는다(`ARK_MAX_FUND_LAG`). 1월 보유를 오늘 보유로 보여 주지 않기 위함. 한 펀드라도 HTTP 실패면 전체를 실패로 두고 이전 데이터를 유지한다.
  - 13F 행은 CUSIP 기준으로 합산하고 `putCall`(옵션)·`PRN`(채권 원금) 행은 뺀다. `13F-HR/A`는 `amendmentType`을 읽어 `NEW HOLDINGS`면 원본에 더하고 `RESTATEMENT`면 교체한다. 2023-01-03 이전 제출은 천 달러 단위로 환산한다.
  - User-Agent는 `AM_SEC_USER_AGENT`로 사용자가 채운다(TODO_FOR_ME.md). 비어 있으면 13F 투자자는 동기화하지 않고 사유를 표시한다.
  - ARK 티커는 첫 토큰만 쓰고, 티커가 없는 행은 `symbol=None`으로 둔다. OpenFIGI 실패·미발견은 `cusip_tickers`에 `symbol=None`으로 적고 30일 뒤 재시도한다.
- 검증: `tests/test_gurus.py`(고정 CSV/XML 표본, 네트워크 없음). 실제 네트워크 수동 시험 결과는 PROGRESS 보고에 기록. verifier 확인(2026-10-23 백엔드 검증 섹션): 실제 `GET /api/gurus`에서 갱신 중단 ARK 펀드 제외 note와 13F 6명의 `AM_SEC_USER_AGENT 미설정` 사유를 확인.

### [ISSUE-036] 스크린샷 가져오기가 수익률을 평균단가로 읽어도 미리보기가 `ok`로 통과시킴
- 현상: 증권사 앱(토스증권형) 보유 목록 스크린샷을 가져왔을 때 미국 주식 여러 종목의 `avg_price_usd`가 실제 현재가의 수십~수백분의 1 수준으로 인식됐다. 이 화면에는 평균단가가 없고, 종목마다 둘째 줄에 평가손익(원)과 수익률(%)만 있다. 저장된 "단가"는 수익률(예 −7.89%)의 절댓값(7.89)이 그대로 달러 단가로 들어간 값이었다(전 종목 손실 중). 미리보기는 모두 `ok`였고, 그대로 확정되어 장부의 투자원금이 실제의 수십 분의 1로 기록되고 수익률이 수백~수만 %로 표시됐다.
- 원인:
  - 추출 프롬프트가 "per-unit average purchase price in USD" 한 줄만 요구했고, 평균단가가 없는 목록 화면이 있다는 것, 수익률·평가손익·평가금액과 구분하라는 것을 말하지 않았다. 모델이 유일하게 보이는 소수 둘째 자리 숫자(수익률)를 단가 자리에 넣었다.
  - 미리보기 단가 검사가 두 가지뿐이었다. ① `PRICE_SANITY=(0.001, 1000)` 밴드는 장기 보유 승자(0.005배)까지 허용해야 해서 이런 값은 모두 통과한다. ② `_misread_price`는 원화 금액·원화 총액·보유 총액을 단가로 읽은 경우(비율이 환율·수량의 0.8~1.25배)만 잡는다. 수익률을 단가로 읽으면 어느 규칙에도 걸리지 않았다.
  - 추출 스키마에 평가금액·평가손익이 없어 서비스가 매입금액을 역산할 길이 없었다.
- 근거: `backend/app/services/statement_import.py:23`(`PRICE_SANITY`), `_misread_price`(후보 3개), 이전 `backend/app/services/screenshot_extractor.py` `SYSTEM_PROMPT`(단가 설명 한 줄). 프론트엔드 보유 목록은 이미 20배 규칙(`frontend/src/lib/holdings.ts` `SUSPICIOUS_COST_RATIO`)으로 같은 행을 의심 표시하지만, 가져오기 미리보기에는 그 기준이 없었다.
- 해결(2026-10-22, data-engineer):
  - 추출 스키마 `ExtractedHolding`에 `market_value_krw`(평가금액), `pnl_krw`(평가손익, 부호 포함), `return_pct`(수익률, 부호 포함) 추가. 셋은 장부에 쓰지 않고 검증·역산에만 쓴다. 시스템 프롬프트에 한국 증권사 앱(키움·토스·삼성·미래에셋·NH·KB·한투·신한) 보유 행의 열 순서와 뜻, "토스·키움 등 목록 화면에는 평균단가가 없을 수 있다. 없으면 avg_price를 null로 두고 평가금액·평가손익·수익률을 부호째 그대로 적어라. 수익률(%)을 단가로 쓰지 마라", `avg_price_usd`는 한 주당 매수가만이고 수익률·평가손익·평가금액·매입금액·비중·현재가가 아니라는 것, 달러 단가는 현재가와 자릿수가 비슷해야 하고 %·± 기호가 붙은 수는 단가가 아니라는 것, 모르면 `null`+`confidence=low`를 명시했다.
  - 서비스(`statement_import.py` `_row`): 매입금액이 화면에 없으면 `평가금액 − 평가손익`, 없으면 `평가금액 / (1 + 수익률/100)`, 그것도 없으면 `평가손익 / (수익률/100)`으로 `cost_krw`를 역산한다(`_derive_cost_krw`). 부호는 `_signed_decimal`이 `-`·`−`(U+2212)·`–`·`▼`를 음수로 읽는다. 단가(`cost_avg`)는 `cost_krw / 수량 / 오늘 환율`(원화 코인은 환율 없이)이다.
  - 화면의 단가가 없으면 `cost_avg`를 넣고 `price_estimated=True`, `message`="화면에 평균단가가 없어 {평가금액과 평가손익으로} 계산한 단가입니다(오늘 환율 기준)". `status`는 `ok`.
  - 화면의 단가가 있으면 먼저 의심 여부를 본다(`_price_doubt`): 수익률과 ±2% 안이면 "수익률", 현재가와 20배 이상 차이(`SUSPICIOUS_RATIO`, 프론트와 같은 기준)면 "다른 숫자". 그 다음 역산 단가와 비교한다(`_cost_agrees`). 달러 행은 역산 단가/화면 단가 비가 오늘 환율 기준 ±50% 안이면 일치(`FX_DRIFT_TOLERANCE`), 원화 행은 ±5%(`DERIVED_PRICE_TOLERANCE`).
    - 일치하면 의심을 지우고 화면 단가를 그대로 쓴다(매입금액이 뒷받침하는 100배 승자는 진짜다).
    - 의심 + 불일치면 화면 단가를 버리고 `cost_avg`를 넣는다. `price_estimated=True`, `message`="화면의 단가 $7.89은 수익률로 보여 쓰지 않고, 평가금액과 평가손익으로 계산한 단가를 넣었습니다(오늘 환율 기준)".
    - 의심 없음 + 불일치면 값은 두고 `warning`="평균단가 $X이 평가금액과 평가손익으로 계산한 단가 $Y과 N% 다릅니다. 둘 중 하나를 잘못 읽었을 수 있으니 확인하세요".
    - 의심 + 역산 불가(평가금액·손익도 없음)면 값은 두고 `warning`(20배 문구 또는 수익률 문구). 사용자가 단가를 고쳐 가져올 수 있게 `status`는 `ok`.
  - 리드 지시의 "±5%"를 달러 행에 그대로 쓰지 않은 이유: 원화 평가손익은 환차손익을 포함하므로 올바른 달러 단가와 원화 매입금액에서 역산한 단가는 매수 당시 환율/오늘 환율만큼 다르다(최근 몇 년 사이 매수면 10~25%). ±5%면 정상 행이 대부분 경고를 받는다. 1998년 이후 환율이 약 900~1,600원 사이였으므로 ±50%면 정상 쌍은 항상 안에, 다른 열을 읽은 값은 10배 이상 밖에 있다. 원화 행은 환율이 없어 ±5%를 그대로 쓴다.
  - 기존 `invalid` 경로(`_misread_price`의 원화·총액 오독, `PRICE_SANITY` 밖)는 그대로 유지하고, `invalid` 행의 `warning`은 항상 None이다. `PreviewRow`·`PreviewRowOut`에 `warning: str | None` 추가.
  - 프론트엔드(app-engineer 담당): `Import.tsx`에서 `ok` 행에도 `message`(역산 안내)와 `warning`을 표시하고, `warning`이 있는 행은 기본 미선택으로 둔다(`Import.tsx:33`의 `include` 조건, 현재 325행은 `status !== 'ok'`일 때만 message를 보여 준다). `npm run gen:api`로 `schema.d.ts` 재생성.
- 검증: `tests/test_imports.py` 통과 — 토스형 샘플(평균단가 없음, 평가금액·평가손익·수익률만 → `price_estimated` + 역산 매입금액·단가 일치, 수익률만·손익과 수익률만의 두 공식, 수량 없으면 invalid), 수익률 절댓값이 단가에 들어간 실제 사례 재현(평가금액·손익이 있으면 교정, 없으면 경고), 매입금액이 뒷받침하는 28배 승자는 경고 없음, 20배 경고, 수익률 오독 경고, 불일치 경고(값 유지), 기존 invalid 두 경로 유지, 정상 행·0.3배 손실 행은 `warning` None, 부호 파서. 백엔드 전체 pytest·`ruff check`·`ruff format --check` 통과. 프롬프트 변경은 실제 스크린샷으로 재시험이 필요하다(TODO: 사용자가 같은 스크린샷을 다시 올려 미리보기에서 역산 단가가 들어오는지 확인). verifier 확인 대기.

### [ISSUE-037] 범위 예측의 `range_reason`이 검증 결과와 무관하게 `forward_test_pending`이라 화면이 "과거 검증 통과"로 과장함
- 현상: `GET /api/forecasts/{symbol}`의 1d·1w·1m `range_reason`이 모두 `forward_test_pending`이다. 그런데 현재 run report의 `stock:range` edge는 1d만 True이고 1w·1m은 False(보정 p 1.0)다. 종목 상세 「앞으로 예상」의 배지는 1w 기준이라 `실전 검증 대기`가 뜨고, 옆 문장은 "과거 검증은 통과했지만 실전 확인이 끝나지 않았어요"라고 적는다. 접기 안 `Verdicts`도 1w·1m 범위를 "실전 검증 대기"로 적는다. 1w·1m 범위는 과거 검증을 통과하지 않았으므로 사실과 다르다(CLAUDE.md: 검정을 통과하지 못하면 '우위 없음'으로 표시).
- 원인: `report.live_edge_at`(`backend/app/forecast/report.py:488-492`)이 `FORWARD_TEST_KINDS`(rank·range·vol)에 대해 `comp.edge`를 보기 전에 `forward_test_pending`을 돌려준다. 전략 쪽에서는 "전진 검증 전까지 보류"라는 뜻이었는데, 프론트엔드 `edgeLabel`·`BADGE_NOTE`·`REASON_LABEL`(`frontend/src/lib/forecast.ts:47-51`, `frontend/src/components/ForecastPanel.tsx:83-87,180-185`)이 이를 "과거 검증 통과 + 실전 대기"로 해석했다. `services/forecasts.py`는 그 값을 그대로 전달한다.
- 근거: verifier가 실제 서버에서 대조(2026-10-22 18:40 KST). `GET /api/forecasts/status` report의 `horizons.1w.comparisons["stock:range"].edge == false`(1m도 false, 1d만 true)인데 `GET /api/forecasts/<보유 주식>` 응답은 세 기간 모두 `range_reason == "forward_test_pending"`. `frontend/src/lib/forecast.test.ts` "collapses the two edge flags"와 `backend/tests/test_forecasts_api.py::test_symbol_forecast_has_ordered_ranges_and_verdicts`가 이 동작을 그대로 기대한다.
- 해결: 리드가 (b)로 결정(2026-10-23, evaluation-engineer 수정, D-028). `report.live_edge_at`이 `comp.edge`를 먼저 읽는다: comparison이 없으면 `no_data`, `edge`가 False면 kind와 무관하게 `not_significant`, True인데 kind가 `FORWARD_TEST_KINDS`(rank·range·vol)이고 `FORWARD_CONFIRMED`에 없으면 `forward_test_pending`(edge False 유지), 그 외 `edge`. `EdgeStatus.edge` 값은 어느 경우에도 바뀌지 않고 reason 문자열만 바뀌므로 S1·S2·`signals.py`와 실서비스 플래그의 동작은 같다. `PointInTimeEdge.status`(백테스트 시점 판정)는 건드리지 않았다: 전진 검증 보류가 없고(과거 시점에서는 의미가 없음) `insufficient_history`·`inconsistent_years`를 따로 내는 등 reason 체계가 원래 다르며, 바꾸면 기록된 백테스트 사유가 재현되지 않는다. 프론트 `BADGE_NOTE.pending`·`REASON_LABEL` 문구는 app-engineer 몫(ISSUE-038과 함께).
- 검증: `tests/test_forecast.py::test_live_edge_reason_reads_the_walk_forward_verdict_first`(edge False·forward kind → `not_significant`, edge True·forward kind·미확정 → `forward_test_pending`, edge True·direction → `edge`, comparison 없음 → `no_data`, `FORWARD_CONFIRMED`에 넣으면 `edge`, 실패한 비교는 넣어도 `not_significant`). 기대값 수정 2건: `test_live_range_and_vol_edges_wait_for_the_forward_test`의 rank를 `forward_test_pending` → `not_significant`(합성 변동성 데이터에서 rank는 walk-forward 미통과), `tests/test_forecasts_api.py::test_symbol_forecast_has_ordered_ranges_and_verdicts`의 `range_reason`을 report의 `stock:range` edge 플래그에서 계산(동작 변경 없음). 현재 run(20261021T163606) report 기준 자산군 2 × 기간 3 × kind 4 = 24칸 중 16칸이 바뀜: walk-forward를 통과하지 못한 range·rank 전부가 `forward_test_pending` → `not_significant`. `forward_test_pending`으로 남는 것은 `stock:range 1d` 하나, direction 6칸은 `not_significant` 그대로, vol 6칸은 이 run report에 없어 `no_data` 그대로. edge 플래그는 24칸 모두 False로 변화 없음. 백엔드 전체 pytest·`ruff check`·`ruff format --check` 통과. 실제 서버(8001)는 재시작 전이라 화면 대조(1w·1m 배지가 '기준선과 차이 없음', 1d 범위만 '실전 검증 대기')는 verifier가 재시작 뒤 한다. verifier 미확인.

### [ISSUE-038] 홈 모델 상태 문장이 범위 예측의 기준선 우위를 "시장 평균보다 나았다"로 표현함
- 현상: 홈 「앞으로의 예상 자산」 아래 `modelStatusSentence`가 현재 run에서 "일부 기간에서 시장 평균보다 나았습니다. 실전 검증이 끝날 때까지는 참고만 하세요."를 낸다. 근거는 `1d stock:range` edge 하나다. 이 비교는 GBDT 범위 예측 vs EWMA-t 변동성 기준선의 interval score 비교이고, 방향(오를 확률)은 모든 기간에서 기준선과 차이가 없다. "시장 평균보다 나았다"는 수익률이 시장을 이겼다는 뜻으로 읽힌다.
- 원인: 용어표가 "기준선"을 "시장 평균"으로 바꿨고(`frontend/src/lib/forecast.ts:62-64`), 범위·방향을 구분하지 않고 한 문장으로 합쳤다. `ForecastPanel.tsx:86`의 `BADGE_NOTE.none`("시장 평균보다 낫다는 증거가 없어요")도 같은 표현이다(이쪽은 보수적이라 과장은 아님).
- 근거: `GET /api/forecasts/status` report의 comparisons 플래그(verifier 2026-10-22, 18개 중 1d stock:range만 edge True), `frontend/src/lib/forecast.test.ts` "summarizes the report".
- 해결(2026-10-23, app-engineer 수정 라운드 1): `frontend/src/lib/forecast.ts`의 `modelStatusSentence`가 "시장 평균" 대신 "단순 기준선(과거에 오른 날 비율)"이라 부르고 방향·범위 판정을 따로 적는다. 원래 제안: 무엇이 무엇보다 나았는지 적는다. 예: "1일 뒤 가격 범위는 단순 변동성 기준선보다 정확했지만, 오를지 내릴지는 기준선과 차이가 없습니다(우위 없음). 실전 검증 전까지 참고만 하세요." edge가 없을 때의 문장과 `BADGE_NOTE`의 "시장 평균"도 "기준선"으로 맞춘다.
- 검증: verifier 발견(2026-10-22). 수정 후 문장은 `live` 판정에서만 나오며(`direction_reason`/`range_reason`), 프론트 verifier가 `grep "시장 평균" src` 0건을 확인한다(2026-10-23 프론트엔드 검증 섹션).

### [ISSUE-039] 1d 예측의 `target_date`가 이미 지난 날짜인데 "다음 거래일"로 표시됨
- 현상: 2026-10-22(목) 18:40 KST에 `GET /api/forecasts/<보유 주식>`의 1d 기간은 `as_of 2026-10-20`, `target_date 2026-10-21`이다. 종목 상세 「앞으로 예상」 첫 줄이 "다음 거래일 · 2026-10-21 기준"으로, 이미 지난 날짜의 예측을 미래처럼 보여 준다. 가격 차트는 `buildRows`가 마지막 봉 이후 날짜만 그리므로 이 기간을 건너뛴다(정상). 같은 지연 때문에 홈의 "오늘" 변동(`price_as_of` 10-20)도 실제로는 10-19→10-20 세션의 변동이다.
- 원인(확인된 부분): 같은 시각 `GET /api/market/SPY/quote`(as_of 10-20)와 `GET /api/market/SPY/history`, 보유 종목 history가 모두 10-20 봉에서 끝난다. 공급자 응답에 10-21 봉이 아직 없다. 추론은 `load_inputs` → `_load` → `get_history(final_only=True)`로 마지막 확정 봉을 as_of로 쓰므로, 10-21 봉이 오기 전까지 1d 목표일은 달력상 지난 날짜가 된다. 30분 추론 캐시(`INFERENCE_TTL`, 캐시 키는 run·보유 종목만)는 봉이 도착한 뒤 최대 30분 더 지연시키는 요인이지 지금의 원인은 아니다.
- 원인(가설): 공급자(yfinance)가 미국 장 마감(05:00 KST) 뒤 13시간이 지나도 전일 봉을 주지 않은 이유(공급자 지연인지 이 환경의 시계 문제인지)는 확인하지 않았다. 어느 쪽이든 "목표일이 지난 1d 예측"은 봉 도착 전 구간에 늘 생긴다.
- 근거: verifier 조회(2026-10-22 18:40 KST): `/api/forecasts/<보유 주식>` 1d `target_date < today`, `/api/market/SPY/quote` as_of `2026-10-20T00:00:00`, `/api/market/SPY/history?start=2026-10-15` 마지막 봉 10-20. `backend/app/forecast/data.py` `_load`(final_only=True), `backend/app/services/forecasts.py` `INFERENCE_TTL`·`_latest`.
- 해결(2026-10-23, app-engineer 수정 라운드 1, 화면만): `isPastTarget`/`pendingPhrase`로 목표일이 지난 기간을 "채점 대기 (MM.DD 마감 기준)"으로 표시하고, 홈·종목 상세 변동 라벨은 `quoteTime.ts`의 `changeLabel`이 "오늘"/"전일 대비"/"MM.DD 종가 기준"을 고른다. 원래 제안: `target_date < 오늘`인 기간은 "다음 거래일" 대신 "채점 대기(10-21 마감 기준)"처럼 표시하거나 요약 줄에서 빼고, 홈·종목 상세의 "오늘" 변동은 `price_as_of`가 오늘이 아니면 날짜를 함께 적는다. 백엔드 변경은 필요 없다.
- 검증: verifier 발견(2026-10-22). 프론트 테스트(`forecast.test.ts`, `quoteTime.test.ts`)와 리드 브라우저 확인(2026-10-23, 홈 라벨 "MM.DD 종가 기준").

### [ISSUE-040] 추론 캐시 키가 세션 마감을 모르고, 보유 주식의 10-21 봉 기준 예측은 하루 내내 한 번도 만들어지지 않음
- 현상: ISSUE-039의 백엔드 후속. 실제 DB `forecast_log`(읽기 전용 조회, 2026-10-23 10:30 KST)에서 1d 행의 `as_of`는 10-20(10-21 19:36 KST 생성, 그리고 보유 종목이 추가된 10-22 16:59 KST에 다시 생성) 다음이 바로 10-22(10-23 10:28 KST 생성)다. `as_of` 10-21 행은 어느 종목에도 없다. 즉 10-22 05:30 KST(10-21 세션 마감 + 정산 30분)부터 10-23 05:30 KST까지, 추론이 다시 돈 10-22 16:59에도 보유 주식의 마지막 확정 봉은 10-20이었다. 2026-10-23 10:28 KST 조회에서는 1d가 `as_of 10-22, target_date 10-23`으로 정상이다.
- 원인(확인): 리드가 지목한 두 경로를 코드로 확인했다. ① `load_inputs`(`backend/app/forecast/data.py`)는 보유 종목과 맥락 시리즈를 `max_age=None`으로 읽는다(`stale_ok`는 참조 종목에만 적용). `get_history(final_only=True)`는 마지막 동기화가 15분(`HISTORY_TTL`)을 넘었거나 진행 중이던 봉이 그 사이 마감됐으면(`_closed_since_sync`) 다시 받으므로, 이 경로의 지연 상한은 15분이다. 동기화를 건너뛰지 않는다. ② `ForecastService._latest`의 추론 캐시 키는 `(run_id, 보유 종목)`뿐이라 세션이 마감되어도 바뀌지 않는다. 봉이 캐시에 들어온 뒤에도 최대 30분(`INFERENCE_TTL`) 전 세션 기준 결과(지난 1d 목표일)를 돌려준다. ①+②의 상한은 45분이라 13시간을 설명하지 못한다.
- 원인(가설): 나머지는 공급자 쪽이다. (a) Yahoo가 10-21 봉을 빼고(또는 종가 NaN으로, `validate_bars`가 버림) 응답했다. verifier가 같은 시각 `period="5d"` 경로인 `/api/market/SPY/quote`에서 as_of 10-20을 받은 것과 맞고, ISSUE-010이 코인에서 본 "자정 뒤 몇 시간 동안 전날 봉이 빠진다"와 같은 형태다. (b) yfinance는 오류를 예외로 올리지 않고 빈 DataFrame을 돌려주는 경우가 있다. 그러면 `_sync`가 "refresh returned no bars; cache left as it was" 경고만 남기고 `synced_at`을 옮기지 않아, 요청이 계속 실패하는 동안 옛 캐시가 조용히 유지된다(예외였다면 `_load`가 종목을 빼서 `insufficient_history`가 났을 것이다). (b)는 quote가 데이터를 돌려준 사실과 맞지 않아 (a)를 유력하게 본다. 당시 공급자 응답 원본과 서버 콘솔 경고는 남아 있지 않아 확정하지 못했다.
- 근거: 실제 DB `forecast_log`·`symbol_syncs` 읽기 전용 조회(종목명·수량 제외), `backend/app/forecast/data.py` `_load`·`load_inputs`, `backend/app/services/market_data.py` `get_history`·`_sync`·`_closed_since_sync`, `backend/app/data/yfinance_provider.py` `_download`, `backend/app/services/forecasts.py` `_latest`, ISSUE-010·039.
- 해결: ②만 고쳤다(app-engineer, 2026-10-23). `ForecastService._bar_epoch`가 달력 기준으로 "지금 확정돼 있어야 하는 마지막 주식·코인 봉 날짜"(`calendar.last_final_date`, SPY·BTC-USD 달력, 정산 지연 포함)를 구해 캐시 키에 넣는다. 세션이 마감되면 다음 요청이 바로 다시 계산한다(자산군당 하루 1회 추가 재계산). 공급자가 아직 봉을 안 줬으면 결과는 같고 30분 뒤 다시 시도한다(기존과 같음). ①은 바꿀 것이 없다. 공급자 지연 자체(a·b 구분, 빈 응답 시 경고를 상태로 노출할지)는 data-engineer 영역이고, 지난 목표일의 화면 표시는 ISSUE-039대로 프론트가 처리한다.
- 검증: `backend/tests/test_forecasts_api.py::test_inference_is_rebuilt_once_a_new_session_has_closed`(마지막 확정 봉 날짜가 바뀌면 `_compute`가 다시 호출되고, 바뀌지 않으면 캐시를 쓴다). 실제 서버는 재시작하지 않았으므로 코드 반영 전이다. verifier 미확인.

### [ISSUE-041] Norges Bank 13F의 Q1·Q3 표가 기밀 처리로 비어 있어 최신 분기 기준 스냅샷이 반년 동안 오류·stale이 됨
- 현상: EDGAR 회사 검색(Chrome, 2026-10-23)에서 NORGES BANK(CIK 0001374170)의 13F-HR 제출 크기가 분기마다 4KB와 830~900KB로 번갈아 나온다. 2026-05-11 제출(Q1 2026) `0001374170-26-000023`의 `primary_doc.xml`은 `isConfidentialOmitted=true`, `tableEntryTotal=1507`, additionalInformation에 "pursuant to a request for confidential treatment"이고, 정보 테이블 `Q1_2026_0.xml`은 627바이트(행 없음)다. 같은 날 제출된 13F-HR/A `0001374170-26-000021`은 1년 전 분기(Q1 2025)의 표를 `amendmentType=NEW HOLDINGS`, `reasonForNonConfidentiality=Confidential Treatment Expired`로 공개한다(852KB, 1,743종목). Q2·Q4 원본(2026-08-12, 2026-02-10, 2025-08-13, 2025-02-12)은 전체 표다. 수정 전 `choose_filings`는 보고 분기가 가장 최근인 13F-HR 하나만 고르므로 11~2월·5~8월에는 빈 표를 받아 `_rows_to_snapshot`이 "no equity rows"로 실패하고, 서비스는 마지막 성공 스냅샷을 유지하되 `error`·`stale`로 표시한다. 같은 날의 /A는 accession이 원본보다 작아 amendment 조건에서 빠진다(1년 전 분기라 합치면 안 되므로 결과적으로 맞다).
- 원인: 제출자의 기밀 처리 요청(확인). 왜 Q1·Q3만인지는 가설: 노르웨이 국내 공시가 반기(연말·반기말)라 그에 맞춰 Q2·Q4만 바로 공개하는 것으로 보인다. 2025~2026 네 분기 연속 같은 패턴을 관찰했다.
- 근거: EDGAR 회사 검색 결과와 위 두 제출 문서의 `primary_doc.xml`(브라우저로 직접 열어 읽음). `backend/app/data/guru_provider.py`의 수정 전 `choose_filings`·`_rows_to_snapshot`.
- 해결(data-engineer, 2026-10-23, D-030): `choose_filing_sets`가 보고 분기별 [원본, 이후 amendment…] 묶음을 최신순으로 돌려주고, `Sec13FProvider.fetch`는 최신 묶음의 표가 비어 있으면(`EmptyTableError`) 최대 `MAX_QUARTERS_BACK`=2분기 전까지 물러나 행이 있는 분기를 쓴다. 스냅샷 `note`에 "기밀 처리로 표가 비어 있는 분기 제외: {분기}. {분기} 기준 표를 표시"를 적어 화면이 `sync_note`로 보여 줄 수 있다. 세 분기가 모두 비어 있으면 빈 포트폴리오 대신 오류로 남긴다. `choose_filings`는 첫 묶음을 돌려주는 래퍼로 유지했다.
- 검증: `tests/test_gurus.py::test_sec_provider_falls_back_to_previous_quarter_when_table_is_confidential`(Q2 빈 표·Q1 전체 표 → `as_of` Q1 말, note에 두 분기 날짜; 전부 빈 표 → `EmptyTableError`), `test_choose_filing_sets_orders_quarters_newest_first`. 실제 EDGAR 호출은 `AM_SEC_USER_AGENT`가 비어 있어 하지 않았다(사용자 설정 대기). verifier 미확인.

### [ISSUE-042] pypdf가 하원 PTR 양식의 small-caps 라벨 소문자를 NUL 문자로 뽑아 행 구분이 깨짐
- 현상: 하원 서기국 PTR PDF(전자 제출본, 2026-09-09 제출 샘플 1건, 8쪽 78행)에 `extract_text`를 돌리면 양식의 small-caps 라벨이 `"F\x00\x00\x00\x00\x00 S\x00\x00\x00\x00\x00: New"`("Filing Status: New"), `"P\x00… T\x00… R\x00…"`("Periodic Transaction Report")처럼 소문자 자리가 NUL(U+0000)로 나온다. NUL을 모르는 첫 파서는 "F S: New" 행 구분 라벨을 인식하지 못해 구형 레이아웃 경로(거래 필드 기준 분할)로 떨어졌고, 직전 행의 라벨 텍스트가 다음 행 앞에 붙어 Owner 코드 78행이 전부 `SELF`로 나오고 자산명에 라벨 찌꺼기가 섞였다(실제 문서는 78행 모두 `DC`).
- 원인(확인): 양식의 라벨 글꼴이 small caps라 소문자 글리프에 유니코드 매핑이 없고, pypdf 6.21.x가 매핑 없는 글리프를 NUL로 내보낸다. 시스템 Python(pypdf 6.21.1)과 venv(6.21.2)에서 같다.
- 근거: 스크래치 `finnhub_probe/dump_text.py`로 뽑은 줄별 repr(라벨 줄에 `\x00` 반복), 수정 전 `validate_parser.py` 결과(owners `SELF` 78, 경고 "unparsed trailing text: F S : New"), 수정 후 결과(owners `DC` 78, 경고 0, 티커 33종, 금액 구간 5종, 페이지를 넘는 행 정상). 스크립트와 샘플 PDF는 세션 스크래치 폴더에만 있고 저장소에는 가상 데이터 fixture만 넣었다.
- 해결(data-engineer, 2026-10-23): `parse_ptr_text`가 맨 먼저 `text.replace("\x00", "")`로 NUL을 제거하고, 머리글 정규식 `_HEADING`을 글자 사이 공백 1칸 이상(`^(?:[A-Z]\s+)*[A-Z]\s*$`)으로 넓혀 "P T R"·"F I"·"T"를 걷어낸다. 라벨 정규식 `_LABEL`은 "F S: New"·"D : …"를 키 "FS"·"D"로 읽는다. 라벨이 하나도 없는 문서만 구형 경로를 탄다.
- 검증: `tests/test_congress.py::test_parse_ptr_text_drops_nul_characters_of_small_caps_labels`(NUL 포함 문자열 → owner `DC`, filing_status `New`, 금액 구간), `test_parse_ptr_text_reads_rows_across_wraps_and_pages`(가상 5행: 여러 줄 자산명, 페이지 넘김, `S (partial)`, `Over $50,000,000`, Owner 코드, Amended, 자본이득 Yes, 설명 라벨). 실제 샘플 1건 78행 전부 파싱(경고 0). 종이 제출 스캔본(텍스트 없음; 2026년 PTR 435건 중 7자리 DocID 53건이 그것이라는 것은 가설)은 `no_text`로 기록하고 화면에 건수만 적는다. verifier 미확인.

### [ISSUE-043] 백엔드가 `schema.d.ts`를 재생성한 뒤 하원 거래 테스트 픽스처가 `syncing`을 빠뜨려 `npm run build`가 실패함
- 현상: 2026-10-23 16:01 `frontend/`에서 `npm run build`(`tsc -b && vite build`)가 TS 오류 2건으로 멈춘다. `src/components/CongressTrades.test.tsx(32,3)` TS2322, `src/pages/Compare.test.tsx(53,7)` TS2741 — 둘 다 "`syncing`이 `CongressStatusOut`에 필수인데 픽스처에 없음". `npm test`(vitest, 타입 검사 없음) 26 파일 150개와 `npm run lint`(oxlint)는 통과한다.
- 원인(확인): 백엔드가 `CongressStatusOut`에 `syncing: bool`을 추가하고 15:57에 `openapi.json`·`schema.d.ts`를 재생성했다(`app/export_openapi`를 스크래치로 다시 뽑아 `openapi.json`과 비교하면 동일). 프론트 테스트 픽스처(15:43~15:45 작성)는 그 전 스키마를 따랐고, `tsconfig.app.json`이 `include: ["src"]`라 테스트 파일도 `tsc -b`에 들어간다.
- 근거: 위 tsc 출력, `stat` mtime(`schema.d.ts` 15:57:29, `CongressTrades.test.tsx` 15:45:14), `git diff -- frontend/src/api/schema.d.ts`.
- 해결: (app-engineer) 두 픽스처에 `syncing: false`를 넣는다. verifier가 16:0x에 app-f2에 전달.
- 검증: app-f2가 16:03 두 픽스처에 `syncing: false` 추가. verifier 재실행(트리 `3c5f93d2…`) `npm run build` 통과, oxlint 경고 0, vitest 26 파일 150개 통과. 해결.

### [ISSUE-044] 하원 거래 카드의 "(하루 60건씩)" 문구가 백엔드 배치 동작과 다르고 설정값을 프론트에 하드코딩함
- 현상: `frontend/src/components/CongressTrades.tsx:100`이 `docs_pending > 0`일 때 "`{n}건 더 받는 중(하루 60건씩)`"을 보여 준다.
- 원인(확인): 백엔드 `app/services/congress.py:60-63`은 한 번 트리거에 `MAX_DOCS_PER_SYNC = 60`건 배치를 `MAX_BATCHES_PER_SYNC = 10`회까지 연속 실행한다(모듈 docstring: "a first visit's year of backlog … is fetched in one background run instead of one batch a day"). 배치 수는 `AM_CONGRESS_MAX_BATCHES`로 바뀐다. 하루 60건이 아니고, 바뀔 수 있는 설정값이 화면 문구에 박혀 있다.
- 근거: 위 코드 위치, `app/api/congress.py:35` `run_sync(..., max_batches)`.
- 해결: (app-engineer) 숫자를 빼고 "n건 더 받는 중"만 두거나, 백엔드가 응답에 넣는 값으로 바꾼다. 비차단.
- 검증: app-f2가 16:03 `CongressTrades.tsx:101`을 "`{n}건 더 받는 중`"으로 바꿈(숫자 제거). 테스트 `:171` 기대 문구도 함께. verifier가 소스·dev 서버 서빙 모듈(`하루` 0건)에서 확인. 해결.

### [ISSUE-045] 하원 PTR 파서가 페이지 경계로 갈라진 금액 상한 행을 버리고, `D:` 둘째 줄을 가짜 unparsed로 세고, 점 표기 티커를 정규화하지 않음
- 현상: verifier가 실제 공개 PDF 51문서(592행)를 재파싱해 비교한 결과 2행(0.3%)이 DB에 없었고(금액 "$X -"와 "$Y" 사이에 페이지 머리글과 자산명 나머지 줄이 끼는 경우), `congress_docs.error` 4건 중 2건은 `D:` 설명이 두 줄인 문서의 둘째 줄이 `unparsed`로 기록된 것이었으며, `BRK.B`·`MOG.A`처럼 점 표기 티커 5행이 앱 표기(`BRK-B`)와 매칭되지 않았다. 또 `POST /api/congress/sync`가 TTL 24시간 안이면 `syncing: true`만 돌려주고 아무것도 하지 않아 첫 동기화 뒤 남은 백로그 469건이 다음 날까지 그대로였다(VERIFICATION.md F-2 백엔드 섹션 N-F2B-1·2·4·8).
- 원인: `_AMOUNT_TAIL`이 바로 다음 줄만 봤다. 라벨(`D:` 등) 값의 연속 줄을 합치지 않았다. 심볼 정규화 함수가 없었다. 동기화 due 판정이 pending 문서 수를 보지 않았다.
- 근거: `backend/app/data/congress_provider.py`(`_AMOUNT_TAIL`, `parse_ptr_text`의 `open_label`), `backend/app/services/congress.py`(`_is_due`, `trades`, `_run`), verifier 재현 스크립트(스크래치 `verify-be/`).
- 해결(2026-10-23, data-engineer): 금액 꼬리를 다음 3줄 안에서 찾음(`_AMOUNT_TAIL_LINES=3`, 행 시작처럼 보이는 줄은 제외). 라벨 연속 줄을 값에 이어 붙임. `normalize_symbol`(`.`·`/`→`-`, 대문자)을 저장·조회 양쪽에 적용하고 매 배치 기존 행을 SQL UPDATE로 바로잡음. 한 번도 받지 않은 문서가 남아 있으면 TTL과 무관하게 10분 뒤 다시 due(`BACKLOG_RETRY`)이고, 실패 문서만 남으면 24시간 TTL을 따른다(서기국이 못 주는 PDF 하나 때문에 10분마다 색인 ZIP을 다시 받지 않도록). `/sync`·`/trades`는 `due()`일 때만 배경 작업을 걸고 `syncing`은 실제로 작업이 걸렸을 때만 true. `_CAP_GAINS`의 ``도 `(?![A-Za-z])`로 고쳐 줄 끝 ✓·Yes를 인식.
- 검증: `tests/test_congress.py`(20)·`tests/test_congress_service.py`(19)·`tests/test_congress_api.py`(4), 전체 pytest 610 passed. 실제 서버 백로그 소진은 verifier가 `fetched_at`으로 복원해 확인(VERIFICATION 부록: 8배치 약 40초).
- 회귀(2026-10-23 저녁, verifier 재확인에서 발견): 위 "라벨 연속 줄을 값에 이어 붙임"이 실제 PTR 레이아웃(행 → `F S:` → `S O:` → `D:` → 다음 행)에서 다음 행의 자산명 첫 줄을 `S O`/`D` 값에 붙여 버렸다. 공개 PDF 14건에서 624행/133 warning(연속 규칙을 끄면 751행/8)으로 행 17%가 빠지고 자산명 394행이 `(GOOG)`처럼 잘렸다. 실제 DB에도 77문서 351행 unparsed·잘린 자산명이 저장돼 있었고, `parsed` 문서는 다시 읽는 경로가 없어 파서만 고치면 DB가 그대로 남는 문제가 함께 드러났다. 픽스처는 `D:`가 `F S:` 앞에 있고 `S O:`가 없어 테스트가 잡지 못했다.
- 회귀 해결(2026-10-23, data-engineer): `parse_ptr_text`의 라벨 처리를 다시 짰다. 모든 행 뒤에 오는 `F S`(filing status)를 행 경계로 쓰고, 값이 줄바꿈될 수 있는 라벨은 `D`·`C`(`_FREE_TEXT_LABELS`)만으로 한정해 `S O`·`F S` 뒤의 줄은 다음 행으로 넘긴다. 픽스처 `ptr_text_sample.txt`를 실제 순서로 바꾸고 SELF 소유 두 줄 행이 라벨 뒤에 오는 케이스를 `test_labels_under_a_row_never_swallow_the_next_row`로 고정했다. 저장된 문서는 `services/congress.py`의 `REPARSE_BEFORE`(UTC 시각 상수) 이전에 파싱된 `parsed` 문서를 다음 동기화 때 새 문서·실패 문서 뒤 순서로 한 번 다시 받아 그 문서의 행을 한 트랜잭션에서 지우고 다시 넣는다(`_to_reparse`, `_is_due`는 재파싱 잔량이 있으면 10분 뒤 다시 due). 파서를 또 고치면 이 상수를 수정 시각 이후로 옮긴다(D-030 8항).
- 회귀 검증(2026-10-26, verifier 부록 2): 같은 14건이 757행/0 warning(연속 규칙 끔 751보다 6행 많은 것은 `$2,000.00`·`Spouse/DC Over …` 표기도 읽기 때문), 자산명 `(` 시작 0행, `D:` 53행이 모두 제 행에 붙음. 테스트 22·20·4, 전체 pytest 613 passed, gen:api 산출물 불변. 실제 DB의 parsed 460건 중 365일 창 안 458건이 다음 동기화 때 다시 읽힌다(60×10배치 한 트리거 안). 남은 한계: `status`의 `docs_pending`이 재파싱 잔량을 포함하지 않음(N-F2C-1), 문서 중간 두 줄 `D:` 조각이 다음 행 자산명 앞에 붙을 수 있음(14건에서 0건, TODO_FOR_ME). N-F2C-1은 `status().docs_pending`에 재파싱 잔량을 더해 해결(2026-10-26).

### [ISSUE-046] 캔들 보기 읽기판(`BarReadout` 오버레이)이 lightweight-charts 캔버스 아래에 깔려 보이지 않음
- 현상: 리드가 브라우저에서 종목 상세를 캔들 보기로 바꾸자 왼쪽 위 읽기판이 DOM에는 있으나 화면에 보이지 않았다(2026-10-26). vitest(jsdom)는 캔버스를 그리지 않아 통과했다.
- 원인: lightweight-charts 5.2.1이 캔버스를 `position:absolute`에 `zIndex '1'`·`'2'`로 쌓고 배경을 불투명하게 칠한다. 오버레이 `div`는 `absolute`였지만 z-index가 없어, DOM 순서상 뒤에 있어도 z-index 1·2 아래로 그려졌다.
- 근거: `frontend/node_modules/lightweight-charts/dist/lightweight-charts.development.mjs`에 `zIndex = '1'` 3곳·`zIndex = '2'` 3곳(verifier grep). 수정 전 `CandleChart.tsx` 오버레이 클래스 `pointer-events-none absolute top-2 left-2 … bg-surface/85`.
- 해결(2026-10-26, app-engineer): 오버레이 클래스에 `z-10` 추가 + 이유 주석. `CandleChart.test.tsx`(신규, `vi.mock('lightweight-charts')`로 마운트)가 `z-10`·`pointer-events-none`, 크로스헤어 콜백으로 봉 전환(문자열·BusinessDay time), 빈 `seriesData`면 마지막 봉 복귀를 고정.
- 검증: verifier가 dist CSS에 `.z-10{z-index:10}` 생성, 번들의 zIndex 1·2, vitest 28 files/167 tests(build·oxlint 0) 확인. 리드가 브라우저에서 재확인(2026-10-26): 라이트·다크 모두 읽기판이 캔버스 위에 보이고 호버한 봉으로 바뀌며 벗어나면 마지막 봉으로 돌아옴.

### [ISSUE-047] 직접 입력으로 가져온 거래의 메모가 "스크린샷 가져오기"로 기록되고, 일괄 삭제 문구도 "스크린샷으로 가져온 거래"라 출처가 틀리게 보임
- 현상: `POST /api/imports/manual`로 만든 행을 `POST /api/imports/commit`으로 기록하면 `transactions.note == "스크린샷 가져오기"`가 된다(verifier 프로브, 메모리 DB, 합성 AAPL 3주: `tx note: 스크린샷 가져오기`). 거래 페이지 메모(`frontend/src/pages/Transactions.tsx:177`)와 일괄 삭제(`frontend/src/components/BulkDelete.tsx:8,25` "스크린샷으로 가져온 거래 N건을 삭제할까요?")가 이 메모를 그대로 쓴다.
- 원인: `CommitRow`/`CommitRowIn`에 출처가 없고 `services/statement_import.py` `commit()`이 모든 행에 `note=IMPORT_NOTE`(`services/transactions.py:18`) 상수를 붙인다. `PreviewRow.origin`은 미리보기 응답에만 있다.
- 근거: 위 코드 위치. app-engineer 보고에 "담당 외 파일이라 두었음"으로 인지되어 있음.
- 해결: 미정(낮음, 비차단). 선택지 ① `IMPORT_NOTE`를 출처 중립 문구로 바꾸고 `BulkDelete` 문구도 "가져온 거래"로(기존 DB의 옛 메모와 호환되게 `only_imported`·프론트 필터가 두 문구를 모두 허용) ② `CommitRowIn.origin`을 받아 메모를 "직접 입력"으로 나눔. 담당: 리드 배정(`services/transactions.py`·`BulkDelete.tsx`).
- 검증: 미해결. 재현은 VERIFICATION.md "가져오기 직접 입력 (2026-10-26)"의 `probe.py`.

### [ISSUE-048] 단가가 수천 배 틀린 가져오기 거래가 있으면 코치의 "실제 추이 낙폭"과 월간 리뷰 입금 분해가 불가능한 값을 사실처럼 보여 줌 (verifier N-COACH-1)
- 현상: 데모 DB에 원화 총액을 USD 단가로 기록한 직접 입력 검증 행 5건(원가/평가 3,946~68,783배, 앱의 20배 `단가 확인` 규칙에 걸리는 행)이 남아 있었다. `GET /api/coach/diagnosis`의 `risk.actual`이 `twr_max_drawdown_pct` 598,141%, `current_drawdown_pct` 584,636%를 내고 `actual_error`는 null이었다. 월간 리뷰 2026-10은 넣은 돈 3,398억원·시장 손익 −3,398억원(자산 5,818만원)으로 분해됐다. 화면은 "−598141.2%"·"지금 고점 대비 −584636.7%"를 그대로 적었다.
- 원인: `benchmarks.cash_flows`가 거래 금액(수량 × 틀린 단가)을 그날 입금으로 잡아 평가액을 수만 배 넘는 입금이 생기고, `strategy/coach.twr_index`가 `V_d − f_d ≤ 0`(= `1 + r_d ≤ 0`)인 날을 거부하지 않아 지수가 음수로 넘어갔다. 단서 문구는 "가져온 거래의 날짜"만 말하고 단가는 말하지 않았다.
- 근거: `docs/dev/VERIFICATION.md` "포트폴리오 코치 (2026-10-27)" N-COACH-1(재현 스크립트 경로 포함). 메모리상 실제 사용자 DB에도 단가가 틀린 가져오기 행이 있어 실서비스에서도 재현 가능성이 높다.
- 해결(2026-10-27): ① risk-engineer — `twr_index`를 fail-closed로: 평가액이 음수이거나 `V_d − f_d ≤ 0`인 날이 있으면 날짜·원인을 담은 한국어 `ValueError`("…입금을 뺀 수익률이 -100% 이하라 시간가중 지수를 만들 수 없습니다(단가가 틀린 거래가 있는지 거래 페이지에서 확인하세요)"). `V_{d-1} == 0`인 날은 기존대로 수익률 0으로 둔다(전량 매도 뒤 재매수가 정상 사용이고 `portfolio.history()`가 그런 날을 0으로 내기 때문). ② app-engineer — 서비스가 이 ValueError를 잡아 `actual=None`·`actual_error`로 응답하고, 거래 통화 단가가 거래일 종가와 20배 이상 차이 나는 "단가 확인" 거래가 있으면 실제 추이 낙폭을 계산하지 않고 그 사실(건수·종목)을 `actual_error`에 적으며, 월간 리뷰는 장부 사실인 입금·시장 손익은 그대로 두되 `suspicious_trades`와 단서를 붙이고 화면은 그 숫자에 손익 색을 쓰지 않는다. 근본 해결은 사용자가 거래 페이지에서 단가를 고치는 것이다(TODO_FOR_ME).
- 대안(미채택, risk-engineer 제안): 시작 시점 유입 가정 `r = (V_d − V_{d−1} − f_d)/(V_{d−1} + f_d)`는 이 병리를 수식 차원에서 없애지만 `tests/test_coach_math.py`가 현재 공식을 손계산으로 고정하고 있어 별도 결정으로 미룬다.
- 검증: `tests/test_coach.py`에 fail-closed 테스트(정확히 −100%도 거부, 첫 위반일 보고, 음수 거부, 0 구간 재시작) 추가, `test_coach_api.py`에 단가 20배 틀린 매수로 `actual=None`·`actual_error` 확인. verifier 재검증은 수정 라운드 뒤 리드가 테스트·브라우저로 확인(아래 PROGRESS 참고). verifier 재검증(2026-10-27) **해결 확인**: 데모 DB에서 `risk.actual=null`·`actual_error` "단가 확인이 필요한 거래 5건(…)", 598,141% 소멸, 창 수치 독립 재계산 117항목 차이 0; 같은 자산 추이·입금으로 `twr_index`를 직접 부르면 ValueError(2026-10-19), 20배 필터를 끈 서비스 경로도 `actual_error`로 닫힘; 리뷰 2026-10 `suspicious_trades=5`·caveats[0] 단가 확인 문장. pytest 883·vitest 220·ruff·oxlint·build 통과. 상세 `VERIFICATION.md` "수정 라운드 재검증". 남은 권고 N-COACH-10(20배 경계·분할 복원 직접 테스트 없음).

### [ISSUE-049] `test_gurus_api.py::test_compare_starts_first_sync_in_background_then_reports_overlaps`가 날짜가 지나면 혼자 실패함
- 현상: 2026-11-02 전체 pytest에서 이 테스트만 실패. 픽스처의 ARK 기준일이 2026-10-20으로 고정돼 있어 오늘과 7일 넘게 벌어지자 응답이 `stale=true`로 바뀜. 코드 변경 없이 날짜만으로 깨지는 테스트.
- 원인: `services/gurus.py`의 stale 판정(`today - as_of > MAX_AGE["ark"]`)은 실제 날짜를 쓰는데, 비교 라우트의 백그라운드 첫 동기화(`api/gurus.py`)가 `GuruService`를 직접 만들어 테스트의 `now` 주입이 요청 경로 override로 닿지 않음.
- 근거: 실패 메시지의 `stale` 값, `api/gurus.py:50` 부근의 서비스 생성, 픽스처 상수.
- 해결(app-engineer, 2026-11-05): 픽스처 기준일을 `date.today() - timedelta(days=1)` 상대 날짜로 바꾸고 단언도 그 값으로. 프로덕션 코드는 바꾸지 않음. 백그라운드 라우트에 시계를 주입하는 정리는 비차단 후속(TODO).
- 검증: app-engineer `tests/test_gurus_api.py` 통과, verifier 1차 검증에서 전체 pytest 재현 예정.

### [ISSUE-050] 강의 한 편의 글자수 초과가 앱 전체 import를 막음
- 현상: 2026-11-05 세션 재시작 뒤 `pytest` 전체가 수집 단계에서 `ValueError: body is 1540 chars; must be 700-1500 (chasing-buys)`로 멈추고 서버도 뜨지 않음. 콘텐츠 작성자가 검토 지적을 반영하던 중 본문이 상한을 넘은 상태로 세션이 끊김.
- 원인: `app/learn/catalog.py`가 import 시점에 모든 강의를 로드·검증하고(fail-closed), `deps.py`가 `LearnService`를 import하므로 강의 하나의 검증 실패가 앱 전체로 번짐. 의도된 설계(잘못된 콘텐츠를 조용히 내보내지 않음)이지만 작성 중에는 전체 테스트가 함께 멈춤.
- 근거: 스택 트레이스 `app/deps.py:29 → app/services/learn.py:28 → app/learn/catalog.py:61 → content/chasing_buys.py:5 → model.py:312`.
- 해결: 1차(quant-researcher, 리드 결정 D-034 8): 본문 상한을 1,500 → 1,800자로 올림(두 페르소나가 요구한 구조 문장을 넣을 자리; 하한 700 유지, 읽기 시간 계산 동일)과 "저장 전에 `tests/test_learn_content.py`를 먼저 돌린다"는 절차. → **재발**: verifier 1차 검증(N-LEARN-1) 중 같은 날 두 번 더(글자수 2,644·2,025·1,871자 초과, 이어서 금지어) 앱 전체 import가 막혀 홈·거래·코치까지 모든 API가 죽었다. 절차만으로는 막히지 않음. / 2차(리드 결정, quant-researcher `catalog.py` + app-engineer 서비스·화면): fail-closed의 범위를 앱 전체 → 강의 한 편으로 좁힘. `catalog._load()`가 모듈을 하나씩 import해 실패한 강의만 빼고 `LESSON_LOAD_ERRORS[id]`에 기록·로그하며, `GET /api/learn/lessons`가 `load_errors`와 단서를 내보내고 화면이 그 단서를 보여 준다. `tests/test_learn_content.py`는 `LESSON_LOAD_ERRORS == {}`를 단언하므로 CI는 여전히 한 편이라도 틀리면 실패한다(조용한 대체 아님).
- 검증: `tests/test_learn_content.py` 189 passed(깨진 모듈·잘못된 export·미작성 id를 monkeypatch로 흉내 내 나머지가 살아남는 테스트 포함), verifier 2차 검증에서 재현 예정.

### [ISSUE-051] `test_portfolio_api.py::test_sparklines_read_closes_where_each_position_is_priced`가 2026-11-11부터 날짜만으로 실패함
- 현상: 2026-11-11 전체 pytest `1 failed, 1431 passed`. 실패 줄은 `assert 0 < len(aapl["closes"]) < len(btc["closes"])` → `assert 5 < 5`. 전날 같은 코드로는 전부 통과했다.
- 원인: `tests/conftest.py`의 `provider`는 `FakeProvider(today=TODAY)`이고 `TODAY = date(2026, 10, 16)`(금요일)인데, `PortfolioService.sparklines`는 서비스의 `today()`(실제 오늘)에서 30일 창을 잡는다. 실제 날짜가 11-11이 되면 창 시작이 10-12(월)라 두 시계열 모두 10-12~10-16의 5봉만 남아 "평일 수 < 매일 수" 가정이 깨진다. ISSUE-049와 같은 유형(고정 픽스처 + 벽시계).
- 근거: `app/services/portfolio.py`의 `start = self.today() - timedelta(days=days)`, `tests/conftest.py`의 `TODAY`, 실패 메시지의 두 목록 길이(5, 5).
- 해결(app-engineer, 2026-11-11): 이 테스트만 `get_portfolio_service`를 `today=TODAY`로 고정하는 override를 쓰고 기대값도 `TODAY` 기준으로 바꿨다(봉 수 23·31 단언). 프로덕션 코드는 바꾸지 않았다. 서비스 기본 시계를 N일 앞당기는 임시 pytest 플러그인(스크래치)으로 전체를 돌려 같은 유형을 찾았다: 수정 전 +30일·+200일 모두 이 1건만 실패.
- 검증: 수정 뒤 현재 시계와 +200일 시계에서 전체 통과(app-engineer). verifier 확인(VERIFICATION.md "배포 1단계 검증" N 절): `test_portfolio_api.py` 26 passed, 단언이 약해지지 않았음, 더 강한 시계 이동에서 이 테스트는 통과. 같은 유형이 더 나와 ISSUE-054로 이어졌다. 남은 위험: 함수 본문에서 `date.today()`를 직접 부르는 곳(`services/forecasts.py` 730일 창, `services/projection.py` 5년 창, `api/market.py` 기본 start 365일)은 플러그인이 옮기지 못한다. 가짜 시세가 2026-10-16에서 끝나므로 시간이 지나면 같은 식으로 줄어든다(TODO_FOR_ME 후속).

### [ISSUE-052] `backend/.env`에 로그인이나 production 설정을 넣으면 기존 API 테스트가 전부 401/403이 됨(배포 작업 중 발견, 잠재)
- 현상: 실제 실패는 아직 없었다. risk-engineer가 보안 계층을 만든 뒤 지적: `tests/conftest.py`의 `client`가 `create_app()` → `get_settings()`로 `backend/.env`를 읽으므로, 사용자가 `.env`에 `AM_AUTH_PASSWORD_HASH`·`AM_SESSION_SECRET`(또는 `AM_ENV=production`, `AM_DEMO_MODE=true`, 요청 제한)을 넣는 순간 기존 API 테스트 1,000여 건이 401/403/429가 된다.
- 원인: 테스트 앱이 개발자의 로컬 설정 파일에 의존한다. 배포 전에는 `.env`에 동작을 바꾸는 값이 키 정도뿐이라 드러나지 않았다.
- 근거: `tests/conftest.py`의 `create_app()` 호출, `app/config.py`의 `env_file=BACKEND_DIR / ".env"`. DEPLOY.md가 "공개 데모를 돌리는 PC에서는 실제 앱에 항상 로그인을 켠다"고 안내하므로 곧 현실이 되는 조합이다(D-035 7).
- 해결(app-engineer, 2026-11-11): conftest가 app 모듈을 import하기 전에 `AM_ENV=development`, `AM_DEMO_MODE=false`, `AM_AUTH_PASSWORD_HASH`·`AM_SESSION_SECRET` 빈 값, `AM_RATE_LIMIT_PER_MINUTE=0`, `AM_CLIENT_IP_HEADER`·`AM_STATIC_DIR` 빈 값, `AM_ALLOWED_HOSTS` 기본값을 환경변수로 고정한다. 보안 테스트 3개 파일은 `Settings(_env_file=None)`을 주입해 원래 영향이 없다. 실매매 값도 같은 자리에서 꺼짐으로 고정한다(verifier N-DEPLOY-11 제안: 규칙은 코드·에이전트가 실매매를 켜지 않는다는 것이고, 테스트 프로세스에서 꺼짐으로 고정하는 것은 그 규칙을 강화하는 쪽이다. 사용자의 `backend/.env`는 건드리지 않는다).
- 검증: verifier 2차 M 절 — 셸 환경변수로 production·데모·로그인·요청 제한 1·다른 허용 호스트·정적 폴더를 준 적대적 환경에서도 API 테스트 10개 파일 275 passed(평범한 환경과 같음). 실매매 값 고정을 넣은 뒤 재실행도 같음.

### [ISSUE-053] 새로 쓴 `tests/test_static_serving.py`가 끝나지 않아 전체 pytest가 97%에서 30분 넘게 멈춤
- 현상: 2026-11-11 11:14 verifier의 전체 pytest가 97% 부근에서 멈췄고, 같은 시각 app-engineer의 시계 이동 실행도 끝나지 않았다. CPU를 쓰면서 진행이 없었다.
- 원인: 앱 코드가 아니라 테스트 도우미. 경로 탈출 테스트가 ASGI 앱을 직접 부르면서 쓴 가짜 `receive()`가 매번 즉시 `http.request`를 돌려줬다. Starlette `FileResponse`는 파일을 보내는 동안 연결 종료를 기다리며 `receive()`를 반복 호출하므로 양보 없는 무한 루프가 됐다(`index.html`을 주는 첫 경로에서).
- 근거: 멈춘 테스트 `test_nothing_outside_the_folder_can_be_read`, 도우미의 `receive` 구현, verifier 로그 `A_pytest_full_hung_1114.log`.
- 해결(app-engineer, 2026-11-11): 도우미를 "요청 1회 뒤에는 대기"로 바꾸고 `asyncio.wait_for` 20초 상한을 넣었다. 파일은 5초 안에 끝난다(43건).
- 검증: verifier가 12:32에 그 파일 43 passed(4.7초)를 확인. "실제 서버에서는 일어나지 않는다"는 주장은 verifier가 반박하지 못했다(K 절): 실제 uvicorn과 컨테이너에 keep-alive 35요청, Range 9종, 동시 50요청, 전송 중 끊기 30회, 멈춘 연결 20개를 보낸 뒤에도 전부 끝나고 서버가 정상. 교훈: 작성 중인 테스트가 멈춘 채 디스크에 남으면 다른 사람의 전체 pytest가 함께 걸린다. ASGI를 직접 부르는 도우미에는 처음부터 시간 상한을 둔다.

### [ISSUE-054] 날짜가 지나면 깨지는 테스트가 ISSUE-051 말고도 더 있었음(가장 이른 것은 2026-11-30경)
- 현상: verifier가 함수 본문의 `date.today()`까지 옮기는 시계 이동 플러그인으로 전체 pytest를 돌리자 추가 실패가 나왔다. `test_ml.py::test_train_smoke_and_prediction_api`는 2026-12-01부터 실패(`assert 404 == 200`), `test_rules_api.py::test_check_reports_each_holding_in_its_own_currency`는 2027-11경부터(`bars == 0`), `test_forecasts_api.py` 10건은 2028-09-21~10-31 사이부터, `test_projection.py` 2건과 `test_demo_mode.py` 2건은 2030-12~2032-01 사이부터 실패. ISSUE-051을 고칠 때 쓴 첫 플러그인은 서비스의 기본 시계 인자만 옮겨서 이 넷을 놓쳤다.
- 원인: ISSUE-049·051과 같다. 가짜 시세는 `TODAY = 2026-10-16`에서 끝나는데 서비스가 실제 오늘에서 창을 잡는다. LSTM 예측은 입력 창이 약 110일이라 몇 주 만에 봉이 모자라고, 규칙 점검·예측·시뮬레이션은 창이 길어 더 늦게 드러난다.
- 근거: verifier 스크래치의 시계 이동 로그와 이분 탐색 결과(VERIFICATION.md "배포 1단계 검증 2차" N 절, N-DEPLOY-10), `services/predictions.py`·`services/forecasts.py`·`services/projection.py`·`api/market.py`의 `date.today()` 호출.
- 해결(app-engineer, 2026-11-11): `PredictionService`에 `today` 기본 인자(`date.today`, 동작 불변)를 넣고 `test_ml.py`가 서비스의 오늘을 `TODAY`로 고정. `test_rules_api.py`는 기존 autouse fixture에서 `get_rule_service`를 `today=TODAY`로 고정(프로덕션 변경 없음). 단언은 그대로다. `test_forecasts_api.py`(2028-09 이후)와 `test_projection.py`·`test_demo_mode.py`의 4건(2030-12 이후)은 `services/forecasts.py`의 날짜 호출이 캐시·달력 로직과 얽혀 있어 이번에는 고치지 않았다(TODO_FOR_ME 팀 후속).
- 검증: app-engineer — 두 파일 22건이 +20·+400·+800일에서 통과, 현재 시계 전체 1479 passed. verifier 재확인(VERIFICATION.md "마지막 재확인") — +0/+20/+60/+400일 모두 1479 passed, `PredictionService`의 기본 시계는 실제 시계라 실서비스 동작 불변, 두 테스트의 단언은 줄지 않음. 교훈: 고정 날짜 픽스처를 쓰는 테스트는 서비스의 시계도 같이 고정한다. 시계를 옮긴 전체 실행을 단계가 끝날 때 한 번씩 돌린다.

### [ISSUE-055] 검증 기록에 적은 문자열 때문에 실매매 방지 테스트가 실패함
- 현상: 2026-11-11 14:1x 시계 이동 전체 실행 중 `tests/test_execution.py::test_no_file_turns_live_trading_on` 1건 실패. 메시지는 `docs/dev/VERIFICATION.md`의 한 줄을 가리켰다. 같은 실행의 앞 회차(그 줄이 생기기 전)는 통과했다.
- 원인: 이 테스트는 저장소 파일을 훑어 실매매를 켜는 꼴의 문자열(변수 이름 뒤에 켜짐 값)이 있으면 실패한다. verifier가 "적대적 환경에서도 테스트가 통과한다"를 설명하면서 그 꼴의 문자열을 그대로 인용했다. 코드·설정이 바뀐 것은 아니다.
- 근거: 실패 메시지의 파일·줄, `tests/test_execution.py`의 `PATTERNS`.
- 해결(verifier, 리드 지시): 그 줄을 "실매매 값을 켠 환경변수" 같은 표현으로 바꿨다(자기 절의 문구 수정).
- 검증: 수정 뒤 `tests/test_execution.py` 12 passed, 그 테스트의 패턴 4개를 `VERIFICATION.md` 전체에 돌려 0건(verifier N-DEPLOY-14). 교훈: 기록·문서에서도 그 변수 이름과 켜짐 값을 붙여 쓰지 않는다. 가드 테스트가 문서까지 훑는 것은 의도된 동작이다.

### [ISSUE-056] 새 CI docker 잡이 GitHub Actions 첫 실행에서 실패함(로컬 재현은 통과했었음)
- 현상: 2026-11-11 커밋 `68a38f6` 푸시 뒤 첫 실행에서 backend·frontend 잡은 통과, docker 잡은 "The image has no secrets, database or trained models in it" 단계에서 실패. 로그에 찾은 파일은 없었다.
- 원인: 그 단계는 `found="$(docker run … find / -xdev … 2>/dev/null)"` 꼴인데, `find`가 이미지 사용자(10001)로 돌아 읽을 수 없는 폴더 4곳(`/var/cache/ldconfig`, `/var/cache/apt/archives/partial`, `/etc/ssl/private`, `/root`)에서 종료 코드 1을 낸다. GitHub의 `run:`은 `bash -eo pipefail`이라 출력이 비어 있어도 대입문의 종료 코드로 단계가 끝난다. app-engineer와 verifier의 로컬 재현은 `-e` 없이 돌려서 통과했다. 이미지에 비밀이 든 것이 아니라 점검 명령의 결함이다.
- 근거: 리드의 로컬 재현 — 이미지 사용자로 실행하면 `exit=1`·출력 없음(stderr에 Permission denied 4줄), `--user 0`으로 실행하면 `exit=0`·출력 없음. GitHub 작업 목록의 실패 단계 이름.
- 해결(app-engineer, 2026-11-11): 그 `docker run`에 `--user 0`을 넣고 `2>/dev/null`을 뺐다(전에는 `/root`를 읽지 못해 검사에서 빠져 있었으므로 검사도 더 강해졌다). 같은 종류를 하나 더 찾아 고쳤다: 스모크 단계의 `assets="$(grep … | sed …)"`는 일치가 없으면 grep의 종료 코드 1로 단계가 말없이 끝나 다음 줄의 오류 안내가 실행되지 않았다 → `|| true`.
- 검증: app-engineer가 docker 잡의 모든 단계를 `bash --noprofile --norc -eo pipefail`로 로컬에서 실행해 전부 종료 코드 0(`/root/.env`와 `/app/leak.db`를 심으면 둘 다 잡힘). GitHub 재실행: 수정 커밋 `8192c65`에서 backend·frontend·docker 세 잡 모두 통과. 교훈: CI 단계를 로컬에서 재현할 때는 러너와 같은 셸 옵션(`-eo pipefail`)으로 돌린다. verifier의 P 항목도 같은 이유로 이 결함을 잡지 못했다.

### [ISSUE-057] 로컬 Ollama 모델이 실제 증권사·거래소 화면에서 평가금액을 매입금액으로 읽음(일부는 경고 없이 통과)
- 현상: 2026-11-11 사용자의 실제 화면 3장(증권사 앱의 보유 종목 모아보기, 거래소 앱의 보유자산 목록, 거래소 앱의 스테이킹 현황)을 미리보기(`POST /api/imports/screenshot`, 엔진 `ollama`, 모델 `qwen2.5vl:7b`)에 넣은 결과. 수량과 티커는 전부 맞았지만 금액 해석이 틀렸다. ① 평균단가가 없는 증권사 목록(평가금액 + 평가손익 + 수익률만 표시)의 주식 행 전부에서 **평가금액을 `cost_krw`로** 읽어 단가가 현재가와 같아졌다(손익 0%로 들어감). `status ok`, 경고 없음. ② 거래소 목록의 한 행은 평가금액을 매수금액으로 읽었고, 평균단가와 13% 차이라는 경고가 떴다. ③ 같은 목록의 다른 행은 평균단가의 소수점을 놓쳐 1,000배로 읽었고, 현재가 대비 검사로 `invalid`가 됐다. ④ 스테이킹 화면은 평가금액을 원가로 읽었다. `status ok`, 신뢰도 low, 경고 없음. ⑤ 증권사 이름을 세 장 모두 틀리게 적었다. 지원하지 않는 코인 한 행은 `unsupported`로 바르게 걸렀다.
- 원인(가설, 확인 전): 7B 로컬 비전 모델이 "평가금액 / 평가손익(수익률)"만 있는 화면에서 큰 금액을 매입금액 칸에 넣는다. 서비스의 역산 규칙(`매입금액 = 평가금액 − 평가손익`)은 추출기가 평가금액과 평가손익을 따로 내줄 때만 쓰이고, 추출기가 `cost_krw`를 이미 채워 오면 그 값을 믿는다. 음수 손익(파란색, 부호 표기)을 못 읽었을 가능성도 있다.
- 근거: 같은 화면을 사람이 읽어 계산한 매입금액(평가금액 − 평가손익)이 화면의 수익률과 소수 둘째 자리까지 맞는데, 미리보기의 `cost_krw`는 평가금액과 같았다. 실제 종목·수량·금액은 공개 저장소 규칙에 따라 적지 않는다. 예전에 가져온 거래의 평균단가가 크게 틀렸던 일(홈의 `단가 확인` 배지가 생긴 계기)과 같은 계열이다.
- 해결: 보류. 사용자 결정(2026-11-11): 스크린샷 가져오기 개선은 대기하고, 실제 장부는 사람이 읽은 값으로 교체했다(백업 뒤 기존 거래를 새 거래로 바꿈). 후보: ⓐ 추출 스키마가 평가금액·평가손익·수익률을 별도 칸으로 받고 서비스가 `매입금액 = 평가금액 − 평가손익`을 직접 계산해 화면의 수익률과 대조(어긋나면 `warning`) ⓑ `cost_krw ÷ 수량`이 현재가와 ±1% 안이면 "평가금액을 매입금액으로 읽었을 수 있음" 경고 ⓒ 같은 화면을 Claude 엔진으로 읽어 비교 ⓓ 스테이킹 화면 규칙.
- 검증: 미실시(수정 없음). 현재 상태에서는 `ollama` 엔진의 미리보기 금액을 사람이 화면과 대조하지 않고 확정하면 손익이 틀린 장부가 된다.

### [ISSUE-058] Yahoo 재무 지표의 단위·기준 기간·통화가 필드마다(일부는 종목마다) 다름
- 현상: yfinance 1.7.0의 `Ticker.info`에서 ① 같은 응답 안에 `dividendYield`는 퍼센트(0.31), `trailingAnnualDividendYield`는 분수(0.0030), `debtToEquity`는 퍼센트 스케일(84.3), 이익률·ROE·성장률은 분수다. ② `operatingMargins`의 기준 기간이 종목마다 다르다: 표본 8종목 중 6종목은 최신 분기의 영업이익 ÷ 매출과 소수 4~5자리까지 같았고, 대형주 한 종목은 최근 4개 분기 합과 같았고(0.652 대 최신 분기 0.662), 적자 소형주 한 종목은 손익계산서의 어느 값과도 맞지 않았다. 그래서 처음 구현(Yahoo 값을 "최근 분기"로 표시)에서는 같은 카드의 분기 표로 계산한 값과 영업이익률이 1~6%p 어긋났다. ③ 해외 기업의 미국 상장 종목은 PSR이 "달러 시가총액 ÷ 현지 통화 매출"이고 주당순자산이 어느 통화와도 맞지 않는다. ④ 분기 손익계산서 가운데 열이 통째로 비는 종목이 있다. ⑤ ETF는 손익계산서가 없고 PBR이 엉뚱하다. ⑥ 모르는 티커의 응답과 yfinance가 삼킨 HTTP 오류가 같은 모양이다. ⑦ `trailingEps`가 주가를 따라 바뀌는 종목이 있다(verifier 관찰: AAPL 11-11 응답 8.98 → 11-12 응답 9.16, 주가 +2.04%, `trailingPE`는 38.81 → 38.82로 거의 고정. 같은 응답의 연간 손익계산서 Diluted EPS는 8.98. TSM은 +4.3%). 리드가 실제 앱에서 같은 종목을 90분 간격으로 받았을 때 EPS가 2~12% 달랐던 것이 이 현상이다. ⑧ 은행(JPM)은 `info.totalRevenue`가 4개 분기 매출 합보다 4% 작아 PSR과 순이익률의 분모가 달랐다.
- 원인: Yahoo가 필드마다 정의·단위·기간을 달리 주고 yfinance가 그대로 전달한다. `operatingMargins`가 종목마다 다른 이유는 확인 전이다(가설: 실적 발표 직후에는 최신 분기 값으로 채워졌다가 나중에 12개월 값으로 바뀐다. 8종목과 모순은 없지만 확정할 근거가 부족하고, 한 종목은 어느 쪽으로도 설명되지 않는다).
- 근거: data-engineer가 흔한 예시 종목을 한 번씩 조회해 원본을 저장하고, 주가·EPS·손익계산서·대차대조표로 다시 계산해 대조했다(첫 표본 7종목, 추가 2종목). 리드가 실제 앱의 응답에서 카드 비율과 분기 표의 불일치를 관찰했다(1~6%p).
- 해결(data-engineer, D-036 7): 단위는 공급자 계층에서 퍼센트로 통일한다. 영업이익률은 돌려주는 분기 행에서만 계산하고 Yahoo `operatingMargins`는 쓰지 않는다(계산 불가면 None). 순이익률·매출 성장률은 행에서 계산하고 계산할 수 없을 때만 Yahoo 값으로 대체한다. EPS·PER·PSR도 손익계산서 우선이다(최근 4개 분기 Diluted EPS 합 또는 같은 12개월의 연간 열, 주가 ÷ 그 EPS, 시가총액 ÷ 4개 분기 매출 합. 처음에는 Yahoo 값끼리만 대조해 ⑦을 통과시켰다 — verifier N-FUND-1). 예상 PER·PBR·ROE·부채비율·배당수익률은 같은 응답으로 다시 계산한 값과 어긋나면 None, 통화가 다르면 6개 필드 None(이 경우 PER은 Yahoo 값 그대로 남는 한계), ETF는 `supported=False`, 모르는 티커는 오류로 처리한다.
- 검증: `tests/test_fundamentals.py` 271 passed, 저장본 14건을 최종 파서에 넣으면 비율·EPS·PER·PSR이 손익계산서 행과 일치(AAPL 11-12: EPS 8.98, PER 39.60). 리드가 실제 앱에서 다시 받아 영업이익률이 분기 표와 일치하고 PER × EPS가 주가와 일치함을 확인. verifier의 독립 대조와 재확인은 VERIFICATION.md "기업 재무 지표 검증"(해소 확인). 후속 수정(2026-11-13, verifier N-FUND-4): 손익계산서로 계산한 EPS가 Yahoo `trailingEps`와 1.5배 넘게 다르거나 부호가 다르면(0 대 0이 아닌 값 포함) EPS·PER을 둘 다 None으로 두고 경고 로그를 남긴다(분할 뒤 소급 조정되지 않은 분기 표, 표의 EPS와 거래 단위가 다른 종목). Yahoo 값이 없으면 대조 없이 계산값을 쓴다. 연간 열 EPS는 직전 연간 열과 350~380일 간격일 때만 쓴다(결산월을 바꾼 회사의 9·15개월 "연간" 열 제외). 남은 한계: 1.5배 안의 오차(예: 분기 하나만 소급되지 않은 2:1 분할)는 그대로 나가고, 어긋나서 비운 EPS·PER에는 화면에 이유가 없다(N-FUND-13). 통화가 다른 종목의 PER은 Yahoo 값 그대로다(N-FUND-8).

### [ISSUE-059] 예전 검증 기록 두 줄에 데모 DB의 잔여 행으로 적힌 티커 목록이 실제 보유 종목과 겹침
- 현상: 2026-11-12 재무 지표 단계의 verifier가 "파서 주석에 저장소에 처음 나오는 종목 이름이 있다. 실제 보유 종목이 섞였는지 리드가 대조하라"(N-FUND-7)고 요청했다. 대조해 보니 새 코드는 문제가 없었지만(주석의 이름은 흔한 예시였고 실제 보유와 겹치는 하나는 데모 seed에 이미 있는 종목), `docs/dev/VERIFICATION.md`의 포트폴리오 코치 검증 절(커밋 `b482db8`, 2026-10-27) 두 줄이 "단가 확인이 필요한 거래 5건"과 "손절선 아래 보유 5종목"의 티커를 나열하고 있었고, 그 다섯 개가 사용자의 실제 보유 주식과 같았다.
- 원인: 그 검증에 쓴 데모 DB에 이전 "직접 입력" 검증이 남긴 행이 있었고(같은 절에 "이전 직접 입력 검증이 남긴 행"으로 기록됨), 그 행을 만든 사람이 합성 티커 대신 실제 앱에서 본 종목을 입력한 것으로 보인다(가설 — 당시 스크립트는 남아 있지 않다). 검증 기록은 API 응답 문장을 그대로 옮겨 적었다.
- 근거: `git grep`으로 그 티커들이 저장소에서 이 두 줄에만 나옴을 확인(다른 언급은 ARK 보유 CSV 예시 등 보유와 무관한 문맥). 수량·금액·계좌 정보는 없고, 문서 어디에도 그것이 실제 보유라는 말은 없다.
- 해결(리드, 2026-11-12): 작업 트리에서 두 줄의 티커 목록을 "티커 가림"으로 바꿨다. 새 파서 주석의 종목 이름 하나도 일반 표현으로 바꿨다. 이미 푸시된 커밋 이력에는 남아 있다 — 이력을 다시 쓰는 것(강제 푸시)은 사용자 결정 사항이라 하지 않았고 TODO_FOR_ME에 적었다.
- 검증: 수정 뒤 `git grep`에서 해당 티커 0건(작업 트리). 교훈: 검증·데모용 입력에는 합성 티커(`AAA`·`BBB`)나 데모 seed 종목만 쓴다. verifier가 API 응답을 기록에 옮길 때 종목 이름이 들어 있으면 데모 seed 목록과 대조한다.

### [ISSUE-060] 보유하지 않은 종목의 상세 화면에서 원화 숫자에 달러 기호가 붙음
- 현상: 2026-11-17 가시성 개편 확인 중, 원화 표시로 보유하지 않은 흔한 예시 종목을 열자 머리글에 "471,977원 $471,977.31"처럼 같은 숫자가 두 번 나왔다(실제 달러 가격은 약 352달러).
- 원인: `pages/AssetDetail.tsx`의 `liveUsd`가 보유 종목이 아니면 `last?.close`를 썼는데, 그 봉은 이미 표시 통화(원)로 환산된 값이었다.
- 근거: 리드의 390px 스크린샷, 해당 코드. 보유 종목은 `position.price`(달러)를 써서 드러나지 않았다. 이번 개편 이전부터 있던 오류다.
- 해결: 환산 전 마지막 봉에서 달러 값을 얻고, 업비트 원화 차트에는 달러 값을 표시하지 않는다. 환율이 아직 오지 않은 동안 달러 숫자에 "원"이 붙던 반대 경우도 함께 고쳤다(app-engineer).
- 검증: 합성 종목 AAA 테스트 추가(예전 식으로 되돌리면 실패). 리드가 같은 화면에서 "471,589원 $352.78"을 확인. 차트 축은 환율이 오기 전 잠깐 환산 전 값에 "원" 표기를 쓰는 문제가 남아 있다(후속).

### [ISSUE-061] Git Bash에서 프론트 테스트가 전부 "0 test"로 실패
- 현상: 2026-11-17 세션 재시작 뒤 Git Bash에서 `npx vitest run`·`npm test`를 돌리자 56개 파일이 모두 `Cannot read properties of undefined (reading 'config')` 또는 `Vitest failed to find the runner`로 실패했다. 같은 시각 PowerShell에서는 56 files / 501 tests 통과.
- 원인: 가설 — Git Bash 셸의 작업 폴더가 소문자 드라이브(`c:\`)로 잡혀 Node가 같은 모듈을 `c:`와 `C:` 두 경로로 두 번 불러오고, vitest의 러너 상태가 둘로 갈린다. 확인한 것은 "같은 코드가 PowerShell(`C:\`)에서는 통과한다"까지다.
- 근거: 두 셸에서의 실행 결과. 코드 변경 없이 셸만 바꿔 결과가 달라졌다.
- 해결: 프론트 테스트·린트·타입 검사는 PowerShell에서 돌린다(CLAUDE.md 명령어 절과 실수 기록에 적음). 코드는 바꾸지 않았다.
- 검증: PowerShell에서 반복 실행해 통과. verifier도 같은 방식으로 재현.

### [ISSUE-062] `tests/test_news.py::test_news_endpoint`가 2026-11-16부터 날짜만으로 실패함
- 현상: 2026-11-17 가시성 개편 1차 검증 중 전체 pytest가 `1 failed, 1839 passed`(16:17 재실행은 `1 failed, 1849 passed`). 실패는 `assert {...} <= set(body["articles"][0])`의 `IndexError: list index out of range`. 이번 변경(프론트엔드)과 무관하다.
- 원인: 픽스처 기사 날짜가 2026-10-15·16으로 고정인데 `NewsService.summary(days=30)`가 실제 오늘에서 30일 창을 잡는다. 이 테스트는 `client`를 써서 서비스의 기본 시계(실제 시각)를 그대로 쓴다. ISSUE-051·054와 같은 종류다. 그때 verifier의 시계 이동 플러그인은 `date.today`·`datetime.now`·모듈 `_now`만 바꿨고, `NewsService.__init__`의 기본 시계는 람다라서 옮겨지지 않아 놓쳤다.
- 근거: verifier 스크래치 플러그인(`plug/news_clock.py`, `NewsService`의 기본 시계만 N일 이동)으로 같은 테스트를 돌리면 −2일(2026-11-15)은 `1 passed`, −1일·0일은 `1 failed`. `backend/app/services/news.py` 369~371행, `backend/tests/test_news.py` 26~46·145~152행.
- 해결: 미실시(verifier는 코드를 고치지 않는다). 제안: `test_news_endpoint`에서 `get_news_service`를 `now=lambda: NOW`로 고정하거나 픽스처 기사 날짜를 오늘 기준으로 만든다. 단언은 줄이지 않는다.
- 검증: 수정 전. 다음 커밋의 CI backend 잡이 실패한다(커밋을 막는 항목). VERIFICATION.md "가시성 개편 1차 검증" B-1.

### [ISSUE-063] 카드 여백을 폰에서 20px로 줄인 뒤, 예전 화면의 `-mx-6` 표가 카드 밖으로 4px씩 나옴
- 현상: 390px에서 규칙 화면의 "지금 점검 결과" 표와 종목별 규칙 표, 코치 화면의 리밸런싱 표·상관 히트맵의 가로줄과 글자가 흰 카드의 왼쪽·오른쪽 밖으로 4px씩 나온다. 640px부터는 정상이다.
- 원인: 가시성 개편에서 `components/ui.tsx`의 `Card`가 `p-6` → `p-5 sm:p-6`으로 바뀌었는데, 손대지 않은 화면은 카드 여백 24px을 전제로 `-mx-6`을 쓴다.
- 근거: verifier 프로브(390px) — 가로 스크롤 상자 `-mx-6 overflow-x-auto`의 너비가 366px, 카드는 358px. 스크린샷에서 줄이 카드 밖으로 나온 것을 확인. 위치: `pages/Rules.tsx` 204·331행, `pages/Coach.tsx` 403·560행, `components/CorrelationHeatmap.tsx` 28행. `-mx-5`를 쓰는 거래 화면은 맞는다.
- 해결: 미실시. 제안: 다섯 곳을 `-mx-5 sm:-mx-6`(안쪽 여백도 같이)으로 맞춘다.
- 검증: 수정 전.

### [ISSUE-064] 같은 말 "손절 검토"가 홈과 코치 화면에서 서로 다른 종목 수를 가리킴
- 현상: 실제 장부에서 홈의 "지금 확인할 것"과 규칙 화면 칩은 "손절 검토 3종목 · 추세 이탈 6종목"인데, 코치 화면 체크리스트 "손실 중일 때"는 "손절 검토 9종목"이라고 적는다.
- 원인: 가시성 개편에서 칩과 홈 줄의 "손절 검토"를 손절선(`cut_loss`)에 닿은 종목으로 좁혔다(`lib/rules.ts`). 코치 체크리스트(`lib/coach.ts` 389~393행 `inLossChecklist`)는 예전대로 `status === 'cut'` 전부를 "손절 검토 N종목"이라고 센다.
- 근거: 같은 시각의 홈·규칙·코치 스크린샷(390px), 해당 코드. 공부 화면의 "이번 주 볼 것"은 백엔드 `label_ko`를 그대로 써서 어긋나지 않는다.
- 해결: 미실시. 제안: 코치 문장을 `countReviews`로 세어 "손절 검토 N종목 · 추세 이탈 M종목"으로 적거나, 전부를 가리킬 때는 "매도를 검토할 종목 N개"처럼 다른 말을 쓴다.
- 검증: 수정 전.

### [ISSUE-065] 가격 차트의 "52주 최고" 라벨 위치 수정이 실제 화면에서는 겹침을 없애지 못함
- 현상: 보유하지 않은 흔한 예시 종목의 상세 화면(390px, 3개월)에서 "52주 최고"와 "오늘" 글자가 서로 겹친다.
- 원인: `PriceForecastChart.tsx`의 새 규칙 `highLabelPosition`은 최고점이 오늘 선 가까이 있으면 라벨을 점의 왼쪽에 둔다. 주석은 "오늘 라벨은 오늘 선의 오른쪽"이라고 전제하지만, 오늘 라벨은 `position: 'insideTopRight'`이고 세로선은 폭이 0이라 글자가 선의 왼쪽에 그려진다. 그래서 두 라벨이 같은 쪽에 놓인다. 테스트는 순수 함수의 반환값만 확인한다.
- 근거: verifier 스크린샷과 확대본(보유 종목·코인 화면에서도 "오늘"은 선의 왼쪽에 있음), 해당 코드 55~69·189~218행.
- 해결: 미실시. 제안: 최고 라벨을 점 아래나 오른쪽으로 보내거나 오늘 라벨의 위치를 실제로 선 오른쪽(`insideTopLeft` + 오른쪽 여백)으로 옮긴 뒤 실제 화면에서 확인한다.
- 검증: 수정 전.

### [ISSUE-066] 홈이 요청을 한꺼번에 보낼 때 업비트 한도 502가 가끔 나오고, 그동안 홈의 줄·칩이 말없이 빠짐
- 현상: 실제 앱(8001)에 홈이 보내는 요청 10개를 동시에 보내면 가끔 `502 {"detail":"Upbit rate limit reached; try again shortly"}`가 온다. 1분 간격 8회 × 10요청에서 1건(`coach/diagnosis`), 그 전 수동 2회 × 10요청에서 2건(`coach/diagnosis`, `learn/skills`). 770px 홈 캡처 한 장에서는 규칙 줄과 목록의 규칙 칩이 통째로 없었다(같은 화면을 다시 열면 있었다).
- 원인: 가설 — 시세 캐시(60초)가 끝난 직후 여러 엔드포인트가 동시에 업비트 원화 시세를 다시 받는다. 화면은 줄마다 "로딩·오류면 그리지 않음"이라 실패한 줄이 빠졌다가 재시도(5xx는 최대 3회) 뒤에 나타난다. 이번 개편 이전에도 같은 요청 구성이었으므로 새로 생긴 문제인지는 확인하지 못했다.
- 근거: verifier 스크래치 `conc_log.txt`·`conc/r1_coach_diagnosis.body`, `backend/app/data/upbit_provider.py` 90행, `frontend/src/api/queryClient.ts`의 retry 규칙.
- 해결: 미실시. 제안: 업비트 시세를 요청 간에 한 번만 받도록 묶거나(재무 지표의 종목 락과 같은 방식), 한도 응답에 짧은 대기 뒤 한 번 재시도. 화면은 규칙 줄이 오류로 빠질 때 자리를 비워 두지 않도록 줄 높이를 유지하거나 "점검 결과를 받지 못했어요"를 적는다.
- 검증: 수정 전.

### [ISSUE-067] 보유 종목이 없고 학습된 모델이 있으면 `GET /api/forecasts/held`가 500
- 현상: verifier의 정적 서빙 점검 스크립트(앱 팩토리 + 빈 메모리 SQLite + FakeProvider, 저장소의 학습 산출물은 그대로)에서 `GET /api/forecasts/held`가 `ValueError: Input data must be 2 dimensional and non empty.`로 끝났다.
- 원인: `services/forecasts.py`의 `held_forecasts` → `_latest` → `_compute`가 보유 종목이 0개일 때 빈 행으로 `model.predict`를 부른다.
- 근거: 스크래치 `static_check.py` 출력의 traceback(`services/forecasts.py` 295·112·142행, `forecast/models.py` 198행).
- 해결: 미실시. 홈은 보유 종목이 있을 때만 이 요청을 보내므로(`Dashboard.tsx`의 `ForecastRecord`, 테스트 있음) 화면에서는 드러나지 않는다. 제안: 보유가 없으면 빈 목록을 바로 돌려주고 그 경우의 API 테스트를 추가한다.
- 검증: 수정 전. 배포 이미지는 학습 산출물이 없어 이 경로에 닿지 않는다.

### [ISSUE-068] 예전 티커 SPLG는 Yahoo에서 시세가 없다(2025-10-31부터 SPYM)
- 현상: ETF 목록을 만들며 Yahoo에서 확인하니 `SPLG`는 `quoteType=ETF`이지만 이름이 없고 최근 5일 봉이 0개("possibly delisted"), 같은 펀드의 `SPYM`은 이름과 봉이 정상이다.
- 원인: 운용사(State Street)가 2025-10-31 개장 전에 티커를 SPLG → SPYM으로 바꿨다(운용사의 AP 공지 PDF, 현재 펀드 페이지는 SPYM만 표시). 예전 스크린샷이나 사용자의 기억으로 SPLG를 넣으면 티커 확인·시세 조회가 실패한다.
- 근거: 스크래치 `etf_yahoo.py` 출력, https://www.ssga.com/library-content/products/fund-docs/etfs/us/information-schedules/ap-notice/notice-to-aps-ticker-fund-name-and-benchmark-index-name-changes-10-31-25.pdf
- 해결: `app/data/etf_catalog.py`의 SPYM 항목에 `former_symbols=("SPLG",)`를 두어 `describe`·`asset_kind`가 SPLG도 같은 펀드로 본다. 스크린샷 추출 프롬프트(`services/screenshot_extractor.py`)에 "SPLG는 SPYM으로 쓴다"를 넣었다. 직접 입력(`/api/imports/manual`)과 거래 입력의 티커 확인(`statement_import`·`transactions`)에서 SPLG → SPYM으로 바꾸는 것은 담당 영역 밖이라 제안만 한다(`etf_catalog.etf_info(s).symbol`로 바꾸면 된다).
- 검증: `tests/test_etf_catalog.py`(SPLG와 SPYM이 같은 항목). verifier 확인 전.

### [ISSUE-069] 가져오기에 과거 매수일을 넣으면, 평균단가가 없는 화면(토스)의 달러 행은 원화 원금이 화면과 달라진다
- 현상: 코드 읽기로 확인(아직 날짜 칩은 없음). 평균단가가 없는 달러 행은 미리보기에서 `단가 = 원화 매입금액 / 수량 / 오늘 환율`로 채우고 `implied_fx`를 비운다(`statement_import._row`, 486·506행). 확정(`commit`)은 그 행에 `fx_rate`를 넣지 않으므로 장부는 매수일 환율(`ledger.trade_fx` → `usd_krw_lookup`)로 원화 원금을 다시 만든다. 매수일이 오늘이면 같지만, 180일 전(오늘 1,342.87원, 그날 1,495.29원)이면 화면의 매입금액보다 약 11% 크게 기록된다.
- 원인: 원화 매입금액이 화면의 사실인데, 단가 역산(오늘 환율)과 장부 환산(매수일 환율)이 서로 다른 날의 환율을 쓴다.
- 근거: `services/statement_import.py` 341~360·445~510행, `services/ledger.py` 153행, 스크래치 `date_probe.py`(메모리 SQLite, 실제 시세)로 본 날짜별 환율.
- 해결: 미실시(담당 영역 밖, 제안). 날짜를 고른 확정에서 `price_estimated` 달러 행은 매수일 환율 r로 `단가 = 원화 매입금액 / 수량 / r`, `fx_rate = r`로 다시 계산해 원화 원금을 화면 값 그대로 지킨다(행에 `cost_krw`를 실어 보내야 한다). 또 `IMPORT_NOTE`를 정확히 같은지로 비교하는 곳이 두 군데라(`transactions.delete_all(only_imported)`, `coach._origin`) 노트에 "매수일 추정"을 덧붙이면 가져온 거래 지우기와 학습 코치의 출처 판정이 깨진다. 별도 상수로 두고 두 곳이 둘 다 알아보게 해야 한다.
- 검증: 수정 전.

### [ISSUE-070] 사기 전 확인 API 테스트가 날짜를 400일 옮기면 실패한다(고정 날짜 테스트의 네 번째 같은 종류)
- 현상: `python -m tests.shifted_clock`의 +400일 실행에서 `tests/test_coach_api.py::test_pretrade_for_a_held_stock_without_a_cash_record`가 실패했다(`stop_price_before` 259.19 vs 기대 236.29). +1·+45일은 통과.
- 원인: 테스트의 `_fixed_clock`이 코치 서비스만 `TODAY`로 고정하고 `get_rule_service`는 고정하지 않아, 비교 대상인 `GET /api/rules/check`가 실제 오늘 기준의 다른 고점 구간을 봤다. 제품 코드는 맞다(verifier가 두 시계를 모두 고정한 탐침으로 +400일 통과 확인).
- 근거: verifier 탐침 `scratchpad/verify-L/test_probe_L2.py`, 재현 `py -3.11 -m uv run python -m tests.shifted_clock 400 -- tests/test_coach_api.py -k pretrade`. 같은 종류: ISSUE-051·054·062.
- 해결: `tests/clocks.py`의 `pin_service_clocks(app, today, artifacts_dir)`가 `app/deps.py`에서 `today`를 받는 서비스 빌더를 모두 고정하고, `tests/test_clocks.py`가 빠진 빌더가 생기면 실패한다. `test_coach_api`·`test_learn_api`·`test_glossary_api`·`test_imports`·`test_imports_manual`이 이 도우미를 쓴다(가져오기 테스트의 2099년 우회 날짜도 고정 날짜 + 1일로 바꿈). CLAUDE.md 실수 기록의 ISSUE-062 줄에 재발로 적었다.
- 검증: 리드가 `python -m tests.shifted_clock` 전체 실행으로 +1·+45·+400일 모두 2950 passed, "date-independent: yes"(2026-11-26). verifier 재확인 전.

### [ISSUE-071] 종목 화면은 "이미 손절선 아래"인데 칩·홈은 손절선 아래로 세지 않는다
- 현상: 리드가 실제 데이터 화면(390px)을 열어 보니, 손실 중인 보유 종목의 규칙 카드가 손절선(고점 기준)을 하나로 보여 주며 "이미 손절선 아래예요"라고 하는데, 칩은 회색 "고점에서 내려옴"이고 홈 "지금 확인할 것"의 "손절선 아래 N종목"에도, 배우기의 "손절선 아래 종목"에도 빠져 있었다. 같은 카드의 "발동한 조건"은 세 번째 이름 "고점 대비 하락"을 썼다.
- 원인: 화면이 보여 주는 손절선은 `StopBasis`(평균단가 기준과 고점 기준 중 높은 쪽)인데, "손절선 아래" 판정(주의색 칩·홈 집계)은 평균단가 기준 조건(`cut_loss`)만 본다(D-037의 이익 보전/손절 구분이 StopBasis 도입 뒤 맞지 않게 됨).
- 근거: 실제 화면 캡처(스크래치, 저장소 밖), `strategy/rules.py`의 라벨 규칙, `lib/rules.ts`의 `ruleChip`.
- 해결: 결정(리드): 현재가가 화면의 손절선(StopBasis) 아래이고 평가손실 중이면 어느 기준이든 "손절선 아래"(주의색, 홈·배우기 집계 포함), 이익 중 고점 기준만 걸리면 "고점에서 내려옴"(회색). risk-engineer가 `RuleCheck.below_stop`(가격 ≤ `cut_price`이고 가격 < 평균단가)과 `stop_basis`(`avg_cost`|`trailing`)·`stop_basis_ko`를 추가했고, app-engineer 둘이 칩(`lib/rules.ts`의 `ruleChipKind`)·카드·홈 "지금 확인할 것"·배우기 묶음(`reviewGroups`)이 모두 이 필드만 읽게 했다. 조건 이름은 "고점에서 내려옴" 하나만 쓴다.
- 검증: 리드가 실제 데이터 화면(390px)을 다시 찍어 칩이 주의색 "손절선 아래"로 바뀌고 홈 집계에 그 종목이 들어간 것을 확인했다. 백엔드·프론트 테스트는 담당자가 통과를 확인했다. verifier 2차 검증(2026-11-27): 실제 데이터에서는 규칙 점검·홈·배우기·규칙 표가 모두 일치. 이익 중 고점 기준 손절선만 걸린 경우의 카드·사기 전 확인 문구는 ISSUE-073으로 따로 연다.

### [ISSUE-072] exchange_calendars가 1970년 전 정규 휴장일을 거래일로 남긴다
- 현상: 사이클 가설 검증(계획 M-A)을 위해 달력 시작을 1927년으로 넓힌 뒤 실제 S&P500 지수(`^GSPC`, 1927-12-30~)를 점검하니 "봉 없는 거래일" 416개가 나왔고 `load_daily`가 "416 calendar dates without a bar"로 실패했다. 빠진 날은 모두 1928~1969년의 정규 휴장일(새해 대체·링컨 생일·워싱턴 생일·성금요일·5/30·7/4·노동절·콜럼버스 데이·선거일·재향군인의 날·추수감사절·크리스마스)이었다. 그대로 두면 `refill_gaps`가 그 날들을 매번 다시 요청한다.
- 원인: exchange_calendars 4.13.2가 1970-01-01 이전의 정규 휴장일(`regular_holidays`, 1927~1969년 426일)을 세션 목록에서 빼지 않는다. 임시 휴장(1933 은행 휴일, 1945 V-J 등)은 제대로 빠지고, 휴일 규칙이 내는 날짜 자체는 맞다.
- 근거: `cal.is_session("1928-01-02")`·`("1969-12-25")`는 True, `("1970-12-25")`는 False. 세션에서 규칙 날짜를 빼면 Yahoo `^GSPC`와 missing 0·extra 0.
- 해결: `app/data/calendar.py`의 `_sessions()`가 세션에서 정규 휴장일을 뺀 집합을 만들고 `_is_session`·`expected_dates`가 이를 쓴다(1970년 이후 결과는 바뀌지 않음). 같이 확인한 데이터 사실: `^GSPC`는 1962-01-02 전까지 시가·고가·저가 없이 종가만 있고(시가 체결 금지, 종가 대 종가로만 평가), 1952년까지 있던 토요일 장은 데이터·달력 모두 없어 금→월 수익률에 섞여 있다. USD/KRW(`KRW=X`) 첫 봉은 2003-12-01(`assets.FX_USDKRW_FIRST`)이고 2008-07-31→08-26에 26일 구멍이 있다.
- 검증: `tests/test_internal_indexes.py` 29개(1970년 전 휴장일 7건, 1950년 249세션, 1929·1987 폭락일과 1933 은행 휴일 공백 보존), 실제 `^GSPC` 24,844봉·`^IXIC`·`^NDX` 모두 missing 0·extra 0, 전체 3,107 통과(data-engineer). verifier 확인(2026-11-27): 1970년 전 휴장일 425개 제거, 1970년 이후 세션은 원래 달력과 같음(14,599), `^GSPC`·`^IXIC` missing 0 / extra 0.

### [ISSUE-073] 이익 중 고점 기준 손절선만 걸린 종목을 칩은 "고점에서 내려옴", 카드·사기 전 확인은 "이미 손절선 아래"라고 한다
- 현상: 합성 AAA(평균단가 100, 현재가 119, 60일 고점 150)에서 규칙 점검은 `below_stop=False`·"고점에서 내려옴"(회색)인데, 종목 화면 규칙 카드의 "손절 시 손실" 줄은 "이미 손절선 아래예요", `/pretrade`는 주의 줄 "이미 손절선 아래"를 낸다. 지금 실제 데이터에는 해당 종목이 없어 보이지 않는다.
- 원인: `frontend/src/lib/rules.ts`의 `alreadyBelowStop`은 `cut_distance_pct >= 0`만, `strategy/coach.py`의 `pretrade_check`는 `stop_basis.price <= stop_before`만 보고, ISSUE-071에서 정한 "평가손실 중" 조건을 적용하지 않는다.
- 근거: verifier 재현 스크립트(스크래치 `verify-L2/repro_stop.py`), `strategy/rules.py`의 `below_stop`(`in_loss and price <= cut_price`), `test_coach.py`의 사기 전 확인 시험이 이익 중 사례(평균단가 100, 현재가 110, 손절선 120)를 "이미 손절선 아래"로 단언.
- 해결: 카드는 서버의 `below_stop`을 읽고(`lib/rules.ts`의 `alreadyBelowStop = below_stop === true`), 사기 전 확인의 `below_stop` 줄은 평가손실 중일 때만 낸다. 이익 중이면 "고점에서 내려옴" 이름을 쓴다.
- 검증: verifier 3회차(2026-11-30) 확인: 합성 AAA(평균단가 100·현재가 119·고점 150) 규칙 점검 `below_stop=False`·"고점에서 내려옴", `pretrade_check` `below_stop_before=False`·`below_stop` 줄 없음(손실 쌍둥이는 있음). 화면(임시 8003 데모 + 이익 중 데모 종목 1건): 규칙·종목 화면 회색 칩, 카드 "고점에서 내려옴 · 아직 평균단가보다 위예요", `/pretrade` "(고점에서 내려옴)"이고 "이미 손절선 아래" 0, 홈 주의색 칩·배우기·코치 집계에서 빠짐. 통과.

### [ISSUE-074] 바꾼 규칙 이름의 옛 이름이 화면 문구에 남아 있다
- 현상: `Rules.tsx`의 안내문이 '손절 검토'·'추세 이탈'·'이익 보전 검토'를 라벨이라고 설명하고, `lib/coach.ts`에 "손절 검토·추세 이탈에 걸린 종목이 없어요.", 용어 카드(`learn/glossary.py`)에 "'추매 검토'"가 남아 있다. 주석과 일부 시험 데이터도 옛 이름이다.
- 원인: 이름을 바꿀 때 라벨 정의만 고치고 그 이름을 문장 안에 적은 곳을 찾지 않았다. 문구 검사 시험은 "관망" 같은 낱말만 막고 이 옛 이름들은 막지 않는다.
- 근거: verifier가 backend/app·frontend/src 전체를 grep.
- 해결: 현재 이름으로 다시 쓰고, 백엔드·프론트 문구 검사에 `손절 검토|추세 이탈|이익 보전|추매 검토|매도 검토`를 넣었다.
- 검증: verifier 3회차(2026-11-30) 확인: backend/app·frontend/src 비시험 소스에서 옛 이름 0건, 백엔드 3개 시험(`test_coach.py`·`test_glossary_content.py`·`test_learn_content.py`)·`sourceWords.test.ts` 금지 목록에 있음. 통과(개발 전용 `testing/holdingRows.ts:167`의 `'관망'`만 남음).

### [ISSUE-075] 코인에 "거래일"을 쓰는 곳이 남아 있다
- 현상: 보유하지 않은 코인의 사기 전 확인이 "최근 60거래일 고점"이라 하고(같은 응답의 `price_facts`는 "최근 20일"), 보유 코인의 종목 화면 규칙 카드가 "최근 N거래일 중 가장 높았던 값", 코치 습관 점검의 손절선 아래 보유 줄이 "N거래일째"라고 쓴다. 보유하지 않은 코인 화면의 "다음 거래일"도 같다.
- 원인: 단위를 문자열에 고정해 두었다(`services/coach.py`, `strategy/coach.py`, `RuleCard.tsx`, `lib/coach.ts`의 `lagPhrase`, `AssetDetail.tsx`). `LagFlagOut`에는 자산군 칸이 없다.
- 근거: verifier가 임시 서버(8003, 합성 DB·가짜 시세)에서 ETH-USD로 재현.
- 해결: 서버는 `day_unit` 규칙을 쓰고, 화면이 단위를 정해야 하는 곳에는 단위를 응답에 실어 보낸다(`rule_lag[].day_unit_ko` 등).
- 검증: verifier 3회차(2026-11-30, 임시 8003 데모) 확인: 코인 규칙 줄 "최근 60일 …", "최근 39일 … (기준 5일)", `rule_lag.day_unit_ko` 코인 "일", 배우기 "BTC 25일 · TSLA 21거래일", 보유하지 않은 코인 사기 전 확인 "최근 60일 고점"·"최근 20일", 주식은 "20거래일". 통과(전문가 화면 `/rules` 전역 설정 라벨 "(거래일 수)"는 남음, 코인에도 적용되는 설정).

### [ISSUE-076] 코치 습관 점검이 뺀 가져온 보유 수를 적지 않고 옛 "업로드일" 단서를 남긴다
- 현상: `/api/coach/patterns`는 가져온 보유를 판단에서 빼지만 뺀 건수 단서(`imported_note_ko`)가 없고, "스크린샷으로 가져온 거래는 날짜가 업로드일일 수 있어…" 단서가 남아 있다(이제 날짜는 "대략 언제 샀어요?"로 정한다).
- 원인: 배우기 쪽에만 단서를 붙이고 코치 서비스에는 붙이지 않았다.
- 근거: verifier 임시 DB 응답, `services/coach.py`.
- 해결: 뺀 건수 단서를 붙이고 옛 단서를 지금 규칙에 맞게 고쳤다.
- 검증: verifier 3회차(2026-11-30, 8003에 가져오기 2행 커밋) 확인: 습관 점검 caveats에 "가져오기로 넣은 보유 2건은 …"과 날짜 추정 2건 단서, "업로드일" 0, 배우기 습관 caveat 같은 문장. 통과.

### [ISSUE-077] 화면에 두 번째 "투자 조언이 아닙니다", 설정 이름(`AM_…`), 모델 이름이 남아 있다
- 현상: 틀의 바닥 줄과 별도로 `/coach`·`/portfolio`(예상 자산 카드)·`/compare`·`/projection`에 같은 고지가 한 번 더 나온다. 규칙 화면과 코치 칩에 `AM_LIVE_TRADING`, 코치에 `AM_RISK_*`, 비교 화면에 `AM_SEC_USER_AGENT`(설정 없을 때), 예측 접기 안에 "LightGBM 분위수 모델"이 보인다. 가져오기 화면은 서버 `status.problem` 원문을 그대로 보인다.
- 원인: 이 화면들은 바닥 줄 규칙(D-040 2차) 전에 만든 고지·설정 이름을 그대로 두었다. 소스에서 설정·모델 이름을 막는 검사가 없다.
- 근거: verifier의 파일·줄 목록, 390px 캡처(스크래치).
- 해결: 1차: 페이지 안 고지를 지우고(자기 바닥 줄이 필요한 화면은 `OWN_NOTICE_PATHS`로), 설정·모델 이름은 쉬운 말로 바꾸고, 시험 외 프론트 소스에서 `AM_[A-Z]`와 모델 이름을 막는 소스 검사 시험을 넣었다. 2차(app-engineer, 2026-11-30): 남은 두 곳을 지웠다(예상 자산 카드 끝은 "참고용으로만 보세요.", 하원 `coverage_note`에서 고지 문장 제거). `npm run check:screens`가 그려진 화면 글자(접힌 내용 포함)에서 "투자 조언이 아닙니다" 2회 이상·`AM_…`·영어 오류 원문을 세어 하나라도 있으면 실패한다(로그·`report.json`에는 개수와 패턴 이름만). 임시 서버에서 화면×폭 71번, 0건.
- 검증: verifier 3회차(2026-11-30): 실패(일부 남음). `AM_`·모델 이름은 실제 앱 15화면 × 390·770에서 0. 그러나 `/portfolio`(`PortfolioForecastCard.tsx:217-218`, JSX 줄바꿈으로 "투자 / 조언이 아닙니다"가 나뉘어 소스 검사에 안 걸림)와 `/compare`(`schemas/congress.py:9`의 `coverage_note`를 `CongressTrades.tsx:113`이 그대로 보임)에 고지가 두 번. 오류 원문 노출은 ISSUE-079로 분리. verifier 4회차(2026-11-30) 확인: 실제 앱 화면 자동 점검 71개 페이지×너비 모두 0(두 번째 고지·설정 이름·오류 원문 포함, '/'는 냉시작 뒤 다시 실행 0), 텍스트 덤프 실제 8화면·데모 12화면 × 390·770에서 고지 1회. 음성 대조(합성 HTML)에서 고지 2회·접힌 `AM_`·"Unknown symbol"을 각각 잡고 exit 1. 통과(단서: 접힌 `<details>` 안 두 번째 고지는 세지 않음).

### [ISSUE-078] 거래 내역의 "매수"가 빨강, "매도"가 파랑이다
- 현상: `Transactions.tsx`가 "매수"에 `text-gain`(빨강), "매도"에 `text-loss`(파랑)를 쓴다.
- 원인: 증권사 관례를 첫 거래 화면부터 따랐다. "빨강은 상승 손익에만"(D-040 2차)과 어긋난다.
- 근거: verifier 파일·줄 확인. 2차 이전부터 있던 줄이다.
- 해결: 중립 글자색(`text-ink`)으로 바꾸고, 손익 도우미(`lib/format.ts`) 밖에서 `text-gain`·`text-loss`를 쓰면 실패하는 소스 검사(`colorRoles.test.ts`)를 넣었다.
- 검증: verifier 3회차(2026-11-30) 확인: `Transactions.tsx:186-188` `text-ink`, 매수·매도에 손익색을 쓰는 다른 곳 없음(남은 `--gain-mark`는 가격 캔들·오르내림 막대). 통과.

### [ISSUE-079] 오류 상자와 의원 공시 상태 줄이 서버·네트워크 오류 원문(영어, 공급자 이름)을 그대로 보인다
- 현상: 상단 검색에 영어 회사 이름이나 한글 이름을 넣으면 `/assets/<입력>`에 "Unknown symbol '…'"·"Invalid stock symbol '…'"이 주의색 상자에 그대로 나온다(8003 데모 390px). 같은 상자가 502 `MarketDataError`(공급자 이름이 든 "… info failed for …", "Upbit request failed: …"), 네트워크 끊김("Failed to fetch"), 500("Internal Server Error"), 422 검증("quantity: Input should be …")을 그대로 보인다. `/compare`의 의원 공시 상태 줄은 `최근 갱신 실패: {status.error}`로 공급자 오류를, 종목 화면 학습 버튼은 `학습 실패: ${job.error}`로 파이썬 예외 문자열을 보인다.
- 원인: `components/ui.tsx:385-391` `ErrorBox`가 `error.message`를 그대로 그리고, `api/client.ts:47-57,80`이 서버 `detail`(없으면 `statusText`)로 메시지를 만든다. `app/main.py:64-78`이 `str(exc)`를 `detail`로 보낸다. `sourceWords.test.ts`는 소스 글자만 보므로 실행 중 메시지는 못 잡는다(D-040 2차 "오류 원문을 보이지 않는다"와 어긋남). 관련: `CongressTrades.tsx:118`, `ForecastPanel.tsx:85`.
- 근거: verifier 3회차 스크래치 `verify-L4/probe.mjs` 결과(`demo390_summary.txt`), `curl /api/market/<영어 이름>/info` → 404 `{"detail":"Unknown symbol '…'"}`.
- 해결: 단일 출처 `frontend/src/lib/errorText.ts`. `ErrorBox`는 여기서 고른 쉬운 한 줄만 그리고 원문은 `console.error`로만 보낸다(모르는 티커 "이 이름의 종목을 찾지 못했어요. 영어 티커(예: AAPL)로 검색해 보세요", 네트워크 끊김, 5xx, 422, 404·409·403·413). 서버 한국어 문장은 4xx이고 한글이 있으며 원문 흔적(영어 오류 문구·설정 이름·snake_case·백틱·공급자·모델 이름·영어 단어 3개 연속)이 없을 때만 그대로 보인다(정책 검증·데모 거절 문장). 의원 공시 상태 줄·투자자 비교 갱신 실패·학습 실패·학습 진행 줄·강의 저장 오류·거래 폼 종가 안내도 쉬운 말, `/learn`은 일정 공급자 원문(`week.errors`)을 보이지 않는다. `main.py`의 `detail`·`api/client.ts`·401 처리는 그대로. 시험 `errorText.test.ts`·`ErrorBox.test.tsx` 외(app-engineer).
- 검증: 프론트 70파일 835 통과, 임시 서버 화면 점검에서 모르는 티커 화면 2개 포함 오류 원문 0(app-engineer). verifier 4회차(2026-11-30, 임시 8005·8006): 화면 오류 원문 0 — 모르는 티커 4종(영어·한글) "이 이름의 종목을 찾지 못했어요…", 백엔드 끔 → "지금 정보를 가져오지 못했어요…", 정책 422 한국어 문장 그대로, 데모 403 그대로, 백엔드 오류 문장 76개 중 영어가 보인 것 0. 원문 목표는 통과. 그러나 영어 `DomainError`의 이유가 "입력한 값을 확인해 주세요"로 사라짐(ISSUE-083), 공급자 장애가 "티커로 검색해 보세요"로 보임(ISSUE-084).

### [ISSUE-080] 과거 폭락 강의가 시점 규칙 결과가 "아직 나오지 않았다"고 적는다
- 현상: `/learn/past-booms-and-busts`의 일반 원칙 마지막 줄 "이 앱도 과거 자료로 … 시점 규칙을 시험하고 있습니다. 아직 결과가 나오지 않았으므로, …".
- 원인: 강의는 채점 전에 썼다. S3·S4·S5는 2026-11-27 채점에서 셋 다 기각됐다(STRATEGIES.md).
- 근거: `backend/app/learn/content/past_booms_and_busts.py:78-80`.
- 해결: 일반 원칙 마지막 줄을 "이 앱도 과거 자료로 계절, 선거 주기, 붐 과열에 맞춰 … 시점 규칙을 시험했습니다. 세 규칙 모두 그냥 계속 들고 있는 것보다 낫다는 기준을 넘지 못했습니다. 그래서 이 강의는 언제 줄이고 언제 늘릴지를 말하지 않습니다."로 고쳤다(규칙 이름·수익률 숫자 없음, 계획 M-A의 "채택 없으면 강의에 사실 한 단락"과 같음). 시험 `test_past_crashes_lesson_states_timing_rules_failed`가 옛 표현("아직 결과가 나오지 않았", "시험하고")을 막는다(quant-researcher).
- 검증: `tests/test_learn_content.py`·`test_learn_api.py` 361 통과, `LESSON_LOAD_ERRORS == {}`(quant-researcher). verifier 4회차(2026-11-30) 확인: `/learn/past-booms-and-busts` 화면에 고친 세 문장 그대로, 옛 표현 0, pytest 3304·shifted_clock 3회 통과. 통과.

### [ISSUE-081] 기준을 고르지 않은 사람에게 배우기 화면이 "내가 정한 규칙"이라고 쓴다
- 현상: `GET /api/coach/presets`의 `saved=false`(8003 데모)인데 `/learn` "이번 주 볼 것"이 "내 규칙에 걸림" · "내가 정한 규칙의 조건에 들어왔어요"라 쓰고, 습관 "뚜렷함 · 정한 규칙 어기기" 바로 아래에 "규칙과 정책을 아직 적지 않았어요."가 붙는다.
- 원인: 문구가 `saved`를 보지 않는다(D-040: 고른 적 없으면 "기본 기준(보통)"). `backend/app/services/learn.py:65`, `backend/app/strategy/skills.py:66`, `frontend/src/lib/learn.ts:71,90`.
- 근거: verifier 3회차 스크래치 `verify-L4/demo390/_learn.txt`.
- 해결: 문장은 서버가 정한다. `CoachService.standard_saved()`(프리셋 `saved`도 이것), `build_watch(standard_saved=…)`가 상세 문장을 "기본 기준(보통)의 조건에/손절선에/추가 매수 가격에…"로, 주간 응답에 `standard_saved`, `/learn` 칩은 "기본 기준에 걸림"(app-engineer). 습관 이름 `rule_breaking`은 "점검 기준 어기기", 정책 미저장 단서는 "아직 기준을 고르지 않아 기본 기준(보통)으로 봤어요."(risk-engineer). 손절 강의의 옛 이름 인용도 고치고 `OLD_HABIT_LABELS` 시험으로 막는다(quant-researcher). 규칙·코치·종목·사기 전 확인 화면의 고정 "내가 정한" 문장도 `useStandardState()`로 저장함/저장 안 함/모름 세 갈래로 나눴다(`lib/rules.ts`의 `rulesRowCaption`·`ruleChipTitle`·`rulesFootnote`, `lib/coach.ts`의 `coachIntro`·`coachRowCaption`·`firedRulesLabel`·`noViolationsLine`·`checklistSourceLine`, app-engineer). 4회차 뒤: 강의·용어 카드에서 읽는 사람이 이미 기준을 정했다고 쓰던 문장 9곳(손절 강의 요약·콜아웃·첫 단락·단서 설명, 크기 조절, 리밸런싱, 분산, 용어 `rebalancing`·`chasing-buy`)을 "정해 둔 …(고르지 않았으면 기본 기준인 '보통')"으로 바꾸고, `OWNED_STANDARD_RE`(`내가 정한|내가 저장한|내 정책|내 규칙(?! 점검)`)로 모든 강의·용어 문자열을 막는 시험 3개를 넣었다(quant-researcher, 강의·용어 시험 842 통과). 코치 체크리스트 `firedRulesLabel`(저장 안 함 → "기본 기준(보통)에서 걸린 규칙"), `DEFAULTS_NOTE_KO` 새 문장, 메뉴 코치 설명 "점검 기준과 지금 상태를 견줘요"(app-engineer). 저장 안 함 상태로 홈·`/rules`·`/coach`·`/learn`·`/pretrade` 결과·`/assets/VOO`를 그려 `OWN_STANDARD_RE`가 허용 목록("내 규칙 점검" 화면 이름, "내 기준 고르기" 링크) 밖에서 나오지 않는다는 화면 시험(`src/testing/ownStandardWords.ts`). 리드가 backend/app·frontend/src 전체를 다시 찾아본 결과 남은 곳은 `saved === true` 갈래·주석·화면 이름뿐.
- 검증: 백엔드 3304 통과(evaluation-engineer 전체 실행), 임시 데모 서버 응답에서 "기본 기준(보통)의 조건에 들어왔어요" 확인(app-engineer). verifier 5회차(2026-12-02~03, 커밋 46b3afa, 임시 8030·5190 seed 사본에서 policy·rule 행을 지운 saved=false → `PUT /api/coach/preset {"name":"normal"}` 뒤 saved=true): 저장 안 함에서 8화면(`/`·`/rules`·`/coach`·`/learn`·`/learn/stop-loss-and-rules`·`/pretrade?symbol=VOO&amount=1000000`·`/assets/VOO`·`/menu`) × 390·770의 `내가 정한|내가 저장한|내 정책|내 규칙(?! 점검)|발동한 기본 기준|서버 설정의 기본값` 0건, 4회차 실패 세 문장 모두 바뀜("정해 둔 손절·추가 매수 규칙을, 고르지 않았으면 기본 기준인 '보통'으로…", "기본 기준(보통)에서 걸린 규칙", 코치 머리 "아직 기준을 고르지 않아 기본 기준(보통)의 값을 보여 드려요…"). 저장 뒤 "내가 정한" 문장 복원, 실제 앱(saved=true)도 같은 모양 → **통과**(스크래치 `verify-L6/unsaved390`·`saved390`·`real390` 등). 이전: verifier 4회차(2026-11-30, 임시 8005 데모 saved=false → PUT preset 뒤 saved=true): 배우기 칩·상세·습관 이름·단서, 규칙·종목 화면 각주와 칩 마우스 설명, 코치 머리·체크리스트, 사기 전 확인 문장이 저장 여부에 따라 바뀜(저장 뒤 "내가 정한" 문장 복원, 기본 기준 단서 0). 일부 실패: 저장 안 함에서 ① 강의 목록 요약 "규칙 페이지는 내가 정한 손절·추가 매수 규칙을…"(`stop_loss_and_rules.py:13`), ② 코치 체크리스트 "발동한 기본 기준(보통) 규칙"(`lib/coach.ts:453`), 같은 화면 "서버 설정의 기본값을 보여 줍니다". class_drift 판정 변경(가까워지지만 아직 밖 = `over`): 무작위 장부 3000개 독립 재구현 불일치 0, be20329 대비 숫자 변화 0·warn→over 2645줄만 바뀜, 칩-문장 충돌 0 → 통과(가장자리 ISSUE-082).

### [ISSUE-082] 허용폭 경계에서 목표 비중 문장이 "같아요"·"허용 안 숫자"인데 "허용 범위를 벗어나요"·"기준 넘음"이다
- 현상: 허용폭 0인 정책에서 합성 AAA 80만원·BTC 20만원, 목표 80/20, AAA 400원 매수 → class_drift 두 줄이 "주식 사면 80.0% · 목표 80.0%와 같아요 (허용 ±0%포인트, 지금 80.0%) · 이 매수로 허용 범위를 벗어나요", 칩 "기준 넘음". 무작위 장부 20000개에서 over 44338줄 가운데 46줄은 반올림한 차이가 허용폭 이하로 적힌다(예: "10.0%포인트 많아요 (허용 ±10%포인트) · 벗어나요").
- 원인: 판정은 실제 차이(허용폭 + 1e-9)로 하고, 문장(`coach.drift_pt_ko`)은 소수 한 자리로 반올림한다. API는 `rebalance_band_pt` ge=0을 받는다.
- 근거: verifier 4회차 스크래치 `verify-L5/edge_band0.py`·`edge_band0.txt`·`fuzz_round.py`, `strategy/coach.py:333-341`, `schemas/coach.py:37`.
- 해결: 판정은 그대로 두고 문장만 판정에 맞춘다. 새 `band_pt_ko(band)`, `drift_pt_ko(drift, target, band, *, inside)`: 허용 안이면 실제로 같을 때만 "같아요", 0으로 반올림되면 "거의 같아요", 아니면 1·2자리 중 허용폭 이하인 숫자; 허용 밖이면 1·2자리 중 처음으로 허용폭을 넘는 숫자("10.04%포인트"), 없으면 허용폭 0일 때 "조금 많아요/적어요", 아니면 "N%포인트 넘게 많아요/적어요". 사기 전 확인과 위반 목록이 같은 함수를 쓴다. 시험: 경계 단위 시험, 허용폭 0 재현, 무작위 1500개 장부 성질 시험(옛 함수로는 실패 확인)(risk-engineer, `test_coach.py`). evaluation-engineer 독립 확인(엔진 코드를 보기 전에 "문장 숫자를 다시 읽어 허용폭과 비교하면 판정과 같게 읽힌다" 규칙을 스크래치 `eval-fix5/RULES.txt`·`oracle.py`로 정의): 무작위 장부 2만 개 + 경계 1706개 = class 줄 58357개, 직접 호출 31448문장에서 판정-문장 불일치 0, 4회차 기준 대비 판정 변화 0, verifier의 `fuzz_pretrade.py` 5000개 재실행 불일치·칩 충돌 0. 손계산 시험 4개(`TestPretradeClassWordsAtTheBandEdge`)와 바뀐 습관 문장 단언(`test_coach_math.py` 406 통과). 작은 발견: 허용폭이 소수 셋째 자리 이상이면 마지막 갈래가 허용폭 표기 자체를 찍어 실제 차이보다 최대 0.004%포인트 크게 적힌다(판정과는 맞음) → risk-engineer가 그 갈래에서 실제 차이를 허용폭 표기의 자릿수로 내림해 찍도록 고침(문장 숫자 ≤ 실제 차이 ≤ 허용폭, (12.585, ±12.589) → "12.585%포인트", (−2.995, ±2.996) → "2.995%포인트 적어요", `test_coach.py` 끝 시험 2개, `test_coach.py`·`test_coach_math.py` 647 통과). 화면에 안 보이는 기존 차이(위반 목록 1e-12, 사기 전 확인 1e-9)는 범위 밖으로 둔다.
- 검증: verifier 5회차(2026-12-03, 46b3afa). 엔진을 보기 전에 일치 규칙 R1~R4(판정과 같게 읽힘·숫자 자릿수와 방향·"-0"/하이픈 음수 없음·칩과 꼬리 문장 일치, `verify-L6/RULES_082.txt`)를 정하고 `fuzz082.py`(seed 20261202)로 직접 호출(허용폭 0·정수·소수 1~7자리·임의 실수, 경계 ±1e-13~0.1) + 무작위 장부 2만 개 pretrade class 줄 54,924 + `violations()` 31,046줄, 합계 240,591문장: R1·R3·R4 위반 0, 파싱 실패 0, R2 위반 103건은 모두 허용폭 소수 7자리 이상(ISSUE-088). 4회차 재현 → "목표 80.0%보다 0.01%포인트 많아요 (허용 ±0%포인트, 지금 80.0%) · 이 매수로 허용 범위를 벗어나요"·기준 넘음(실제 차이 0.008) → **통과**.

### [ISSUE-083] 영어로 된 장부 거절 사유가 "입력한 값을 확인해 주세요"로 바뀌어 무엇을 고칠지 알 수 없다
- 현상: 임시 8005에서 거래 폼으로 VOO 99999주를 매도(보유 13주)하면 서버 422 "Cannot sell 99999 VOO on 2026-11-20: only 13 held at that point"가 오고, 화면(390)은 "입력한 값을 확인해 주세요"만 보인다. 같은 경우: 통화 섞기, 미래 거래일, 주식을 KRW로, 가져오기 "Nothing to import"·"Upload at least one screenshot", 스크린샷 키 없음(입력 문제가 아닌데 "입력한 값을 확인").
- 원인: ISSUE-079의 `errorLine`은 한글 문장만 통과시키는데, 사용자가 고쳐야 하는 `DomainError` 다수가 영어다(`services/ledger.py:84,109`, `services/transactions.py:100-167`, `services/statement_import.py:327-387`, `services/screenshot_extractor.py:166-181`). 응답에 기계 코드도 없다. ISSUE-079 수정이 서버가 보내는 오류를 종류별로 나눠 보지 않고 글자 모양으로만 규칙을 정했다.
- 근거: verifier 4회차 스크래치 `verify-L5/int_tx.txt`, `r422_tx2.json`, `errors.json`(영어 40개), `et/run2.txt`.
- 해결: 가져오기·사진 읽기 쪽(data-engineer): `statement_import.py`·`screenshot_extractor.py`의 사용자 대상 오류를 "~요"로 끝나는 쉬운 한국어 한 문장으로 바꿨다(예: "스크린샷을 한 장 이상 올려 주세요", "기록할 종목을 확인 목록에서 한 개 이상 골라 주세요", 키 없음 → "사진 읽기 기능이 아직 설정되지 않았어요. 직접 입력으로 넣어 주세요"; 설정·공급자·모델 이름 없음, 원문은 로그로만). 시험 `test_imports.py` 끝(문장 규칙·금지어, SDK 예외 6종·멈춤 사유 3종·로컬 읽기 실패 6종). 장부·거래·배당·벤치마크·투자자·예측 쪽(app-engineer): `OversellError` "{날짜}에 {이름} {수량}{주/개}를 팔 수 없어요. 그날 가진 수량은 {N}{주/개}예요. 수량이나 날짜를 확인해 주세요.", 통화 섞기·미래 날짜·주식을 원화로·허용 밖 코인(code `unsupported_coin`)·비교 종목 없음·규칙 설정 값 오류를 한국어 한 문장으로. 화면은 사용자가 고칠 것(422)은 서버 문장을 그대로 보인다. 시험 `tests/test_error_messages.py`(AST로 서비스의 `DomainError`·`NotFoundError` 메시지를 f-string 자리·모듈 상수까지 풀어 "~요"로 끝나는 한국어 한 문장, 영어 세 낱말 연속·snake_case·백틱·`AM_`·공급자 이름·금지어 없음; data-engineer 파일 포함). 남김: `main.py` 예외 핸들러의 "Unknown symbol" 원문(화면은 문맥별 문장으로 바꿔 보임), 코치 정책 검증의 엔진 영어 `{exc}`(화면은 "입력한 값을 확인해 주세요"), 킬스위치 `detail` 원문.
- 검증: verifier 5회차(2026-12-03, 임시 8030). 422 9종(과매도 "2026-11-20에 VOO 99,999주를 팔 수 없어요. 그날 가진 수량은 13주예요…", 미래 날짜, 주식을 KRW로(가져오기 commit 포함), 허용 밖 코인 `unsupported_coin`, 통화 섞기, 사진 읽기 키 없음, 규칙 값 오류, 정책 합)이 서버 한국어 문장 그대로이고 390 거래 폼에서 과매도·통화 섞기가 그대로 보임. `nothing_to_import`·`no_screenshot`은 pydantic이 먼저 막아 API로는 닿지 않음(화면이 빈 기록을 막음). `test_error_messages.py` 반대 검사: 앱 사본에 주입 13개 중 영어·`{exc}`·`AM_`·모듈 상수·`message=`·"요" 없음·예외 이름·새 하위 클래스 등 9개를 잡고, `str(exc)`·지역 변수·`.format()`·`%` 4종은 못 잡음(실제 트리 84곳 중 15곳 미수집, 지금은 모두 한국어) → **통과**(시험 빈틈 ISSUE-086).

### [ISSUE-084] 시세 공급자가 끊기면 홈·규칙·코치가 "이 이름의 종목을 찾지 못했어요. 티커로 검색해 보세요"라고 하고, 배우기는 "거래 기록이 없어"라고 한다
- 현상: 임시 8006에서 공급자 호출이 전부 실패하게 하자(사본 DB, 거래 16건) `/api/rules/check`·`/api/learn/skills`·`/api/learn/week`가 404 `{"detail":"Unknown symbol 'KRW=X'"}`. 화면(390) `/`·`/portfolio`·`/rules`(상자 2개)·`/coach`(상자 4개)가 "이 이름의 종목을 찾지 못했어요. 영어 티커(예: AAPL)로 검색해 보세요", `/learn`은 습관·이번 주 카드가 빠지고 "거래 기록이 없어 기초부터 순서대로 보여 드려요."
- 원인: ① `services/market_data.py:224-226` `get_quote`가 공급자 None(네트워크 실패 포함)을 `SymbolNotFoundError`로 바꿔 404(be20329부터). ② `lib/errorText.ts`의 `UNKNOWN_SYMBOL`이 경로와 무관하게 글자로 판정(이번 변경). ③ `pages/Learn.tsx:248-252`가 skills 오류·로딩을 기록 없음과 구분하지 않음(be20329부터). 같은 종류(코드 근거만): `services/rules.py:373` history_error "…시세를 받지 못했습니다 (MarketDataError)" → `RuleCard.tsx:230`, `skipped.reason`=str(ValueError) 영어 → `RuleCard.tsx:62`·`Rules.tsx:390`.
- 근거: verifier 4회차 스크래치 `verify-L5/int_offline.txt`, `rules_noproxy.json`, `be8006.log`(yfinance "possibly delisted; no price data found" → 404).
- 해결: ① data-engineer: `market_data.get_quote`·`get_history`(캐시가 전혀 없을 때)에서 공급자가 아무것도 주지 않으면, 아는 종목(`assets.is_built_in_symbol`: `KRW=X`·코인 4종·`KRW-*`·내부 지수, 또는 `symbol_syncs`·`price_bars`·`transactions`에 있는 종목)은 `PriceUnavailableError`(`MarketDataError` 하위, 502, "{symbol} 시세를 지금 받지 못했어요. 잠시 뒤 다시 시도해 주세요"), 처음 보는 종목만 `SymbolNotFoundError`(404). yfinance는 바꾸지 않았다: 네트워크 실패와 모르는 티커가 같은 빈 결과라 구분할 공개 수단이 없다. `get_quotes`는 공급자 호출만 작업 스레드에서 하고 아는 종목 판정은 호출 스레드에서 한다(DB 세션 공유 금지). 시험 `test_market_data.py` 끝. ② app-engineer: `errorLine(error, { context })`가 5xx를 먼저 "지금 정보를 가져오지 못했어요"로 가르고, 티커 안내는 `context: 'symbol'`(종목 상세·거래 폼·사기 전 확인)의 404·`UNKNOWN_SYMBOL`에서만. 홈 미니 차트·`_prev_close`는 `MarketDataError`도 잡아 빈 값(가짜 값 없음). 규칙 `history_error`는 `HISTORY_NOT_FOUND_KO`/`HISTORY_UNAVAILABLE_KO`/`HISTORY_EMPTY_KO`, `skipped.reason`은 `SKIPPED_REASON_KO`(원문은 로그만, 예외 이름 삭제), 코치 `_bars`도 한국어. ③ `/learn`은 불러오기 실패면 섹션마다 오류 상자, 먼저 볼 주제는 "내 기록을 읽지 못해 우선 기초부터 순서대로 보여 드려요.", 로딩 중에는 기다림 — "거래 기록이 없어"는 실제로 기록이 없을 때만. 시험 `errorText.test.ts`·`ErrorBox.test.tsx`·`RuleCard.test.tsx`·`pages/Rules.test.tsx`·`Learn.test.tsx`(084를 굳히던 옛 시험은 다시 씀).
- 검증: verifier 5회차(2026-12-03, 임시 8031 + 죽은 프록시, 사본 DB, Fake 아님). `/api/rules/check`·`/api/learn/skills`·`/api/learn/week`·`/api/coach/diagnosis`·`/api/coach/pretrade`가 502 "KRW=X 시세를 지금 받지 못했어요. 잠시 뒤 다시 시도해 주세요", `/api/market/VOO/info` 502. 390 화면 `/`·`/portfolio`·`/assets/VOO`·`/pretrade`(각 1)·`/rules`(2)·`/coach`(4)가 "지금 정보를 가져오지 못했어요…", `/learn`은 섹션 오류 상자 3개 + "내 기록을 읽지 못해 우선 기초부터 순서대로 보여 드려요."; 티커 안내 0·"거래 기록이 없어" 0·원문 0. 온라인에서 진짜 없는 종목(ZZZZQ·QQZZX·APPLE)은 종목 상세에서만 티커 안내 → **통과**.

### [ISSUE-085] 코치·사기 전 확인 문장에 ASCII 하이픈, 겹친 부정, 빠진 마침표·띄어쓰기가 남아 있다
- 현상(임시 데모 390·770): 코치 습관 "평균단가보다 -27.4% 아래(손절선 −25%)에서 추가 매수했습니다"(ASCII "-"와 "−"가 섞이고 음수와 "아래"가 겹침), 월간 리뷰 "변화 -4,749,897원"(벤치마크 줄도), 사기 전 확인 가격 단서 "…바꾼 값이에요 지난 종가로…"(마침표 없음), 코치 위반 목록 "…적어요(허용 ±5%포인트)"(괄호 앞 띄어쓰기 없음), 코치 체크리스트 "여유 −9.2%포인트", 사기 전 확인 "기본 기준의 손절선 기준"("기준" 겹침).
- 원인: 이번 회차의 `signed_ko`·`drift_pt_ko` 정리가 `rules.py` 추매 줄과 class_drift에만 적용됐다. `strategy/coach.py`의 습관 `{drop:.1f}`, `pages/Coach.tsx:765,781`(`formatKrw` 음수), `PRICE_FACTS_BASIS_KO`(끝 마침표 없음), violations f-string. 모두 be20329부터.
- 근거: verifier 4회차 스크래치 `verify-L5/demo390/_coach.txt`·`_pretrade_symbol_VOO_amount_1000000.txt`, `summary.json`의 `hyphenNum`.
- 해결: 서버 쪽(risk-engineer): 물타기 "평균단가보다 27.4% 낮은 가격(손절선 −25%)에서 추가 매수했습니다", 같은 종류인 재매수 "평균단가보다 20.0% 낮은 가격에 손실 매도한 3일 뒤…", `TWR_RETURN_FLOOR_KO` "−100%", `_won`·`_fmt_pct`·skills `_pct`·`_g`가 "-0"을 내지 않고 음수는 유니코드 −, `PRICE_FACTS_BASIS_KO`·`PRICE_FACTS_PARTIAL_KO` 끝 마침표, 위반 목록 괄호 앞 띄어쓰기. `test_coach.py`·`test_rules.py`·`test_skills.py`·`test_stress.py` 끝에 `*_KO` 상수·생성 문장에 `(?<![A-Za-z0-9])-\d`와 띄어쓰기 없이 붙은 문장이 없다는 시험. 화면 쪽(app-engineer): `formatKrw`·`formatUsd`와 축약형이 음수를 "−"로, 0으로 반올림되면 부호 없음(월간 리뷰 금액이 이것으로), 체크리스트 여유 줄은 "최대보다 N%포인트 많아요", 사기 전 확인 "산 뒤 평균단가로 다시 잡은 {손절선}으로 계산". `scripts/screen-check.mjs`가 그려진 화면 글자에서 ASCII 하이픈+숫자를 세어 1 이상이면 실패(일부러 만든 페이지로 걸리는 것 확인). 임시 서버 화면 점검 71회 전부 0건.
- 검증: verifier 5회차(2026-12-03, 임시 데모 390·770). 습관 "평균단가보다 27.4% 낮은 가격(손절선 −25%)에서 추가 매수했습니다", 월간 리뷰 "변화 −65,248원"·벤치마크 "▼−298,144원", 체크리스트 "최대보다 9.6%포인트 많아요", 위반 목록 "…적어요 (허용 ±5%포인트)", 가격 단서 끝 마침표, 사기 전 확인 "산 뒤 평균단가로 다시 잡은 기본 기준의 손절선으로 계산"; "-0"·하이픈 음수 0. 화면 자동 점검(46b3afa, 71 페이지×너비) ascii minus 포함 전부 0, 반대 검사(스크래치 neg.html: "-4,749,897원"·"-27.4%"·접힌 `<details>` 안 "-12원")를 x3으로 잡고 exit 1, clean.html("KRW-BTC"·날짜·"A-1") 0 → **통과**.

### [ISSUE-086] 오류 문장 시험이 `.format()`·`str(exc)`·지역 변수로 만든 거절 메시지를 보지 않는다
- 현상: `tests/test_error_messages.py`의 수집기는 리터럴·f-string·`+`·모듈 상수만 푼다. 실제 트리에서 거절 클래스 호출 84곳 중 15곳이 수집되지 않는다(코치 `*_KO.format(...)` 10곳, `services/coach.py:1441` `DomainError(str(exc))`, `ledger.py:138`, `rules.py:235` `_settings_problem_ko(exc)`, `statement_import.py:337`·`347`). 앱 사본에 영어 메시지를 이 네 모양으로 넣으면 시험이 통과한다. 지금 15곳의 실제 문장은 모두 한국어다. 심각도 낮음.
- 원인: `_text()`가 Call·Name(지역)·BinOp(%)를 None으로 돌려주고 그 호출을 조용히 건너뛴다(verifier 확인).
- 근거: verifier 5회차 스크래치 `verify-L6/neg_error_messages.py`·`neg_error_messages.txt`.
- 해결: app-engineer: 수집기를 새로 써서 `.format()`(상수·리터럴)·`%`·다른 `app` 모듈 상수·지역 변수(대입이 모두 글일 때)·모듈 도우미 함수(모든 `return`이 글일 때)·`IfExp`를 풀고, `__init__`에서 메시지를 만드는 클래스(`OversellError`·`PriceUnavailableError`)는 `super().__init__`에서 검사한다. 그래도 풀 수 없는 호출은 `UNRESOLVED_ALLOWED`(파일:함수 → 건수·이유)와 비교해 새로 생기면 실패, 목록에 있는데 사라져도 실패(지금 목록은 비어 있음). 마지막 미해결이던 `CoachService.what_if`의 `DomainError(str(exc))`는 엔진의 한국어 상수로 먼저 거르고 남은 거절은 로그 + `WHAT_IF_INVALID_KO`. 수집 메시지 94개(호출 87곳, 지난번 빠지던 15곳 포함). 새 시험 `test_no_refusal_is_skipped_silently`·`test_the_collector_reads_every_message_shape`. 반대 검사(스크래치 앱 사본에 영어를 `str(exc)`·지역 변수·`.format`·`%`·허용 목록 낡은 항목으로 넣음) 5종 모두 실패 확인(`app-fix6/neg_results.txt`). 남은 범위: `services/coach.py`가 엔진 예외 글을 붙이는 `{exc}` 7곳은 이 시험의 `{exc}` 검사 대상 파일 밖 → ISSUE-090.
- 검증: verifier 6회차(2026-12-03, 8564b3f 사본 `verify-L7/neg086`) → **통과**. 고치지 않은 시험을 앱 사본에 영어 거절을 리터럴·f-string·`.format`·`%`·지역 변수·도우미 함수·`str(exc)`·`exc.args[0]`·새 서비스 파일·클래스 속성 메시지로 넣고 돌려 10종 모두 실패, 낡은 허용 목록 항목도 실패, 한국어 대조군 통과. 수집 메시지 101개·호출 90곳·미해결 5개(모두 허용 목록). 남은 빈틈(별칭 import, `exc` 아닌 예외 변수 이름, 검사 대상 밖 파일, 매개변수 자리표시자, 도우미에 넘긴 영어 인자, services·api 밖 DomainError) → ISSUE-094.

### [ISSUE-087] 가져오기 화면이 사진 읽기 키가 없을 때 공급자 이름·파일 경로를 보인다
- 현상: 키 없는 임시 서버 `/import`(390)에 "사진을 읽을 Anthropic API 키가 아직 설정되지 않았어요. backend/.env 파일에 Anthropic API 키를 넣습니다(넣을 자리는 .env.example에 적혀 있어요). 백엔드 서버를 다시 시작합니다."가 나온다. `/api/imports/status`의 `problem`에도 같은 공급자 이름. be20329부터. 심각도 낮음.
- 원인(가설): 주인 설정 안내로 만든 문장이라 "화면에 모델·공급자 이름·설정을 보이지 않는다"(D-040)의 예외로 남았고, 화면 점검의 이름 목록에 Anthropic이 없어 걸리지 않는다.
- 근거: `frontend/src/pages/Import.tsx:538,560-563`, `backend/app/api/imports.py:36`, 스크래치 `verify-L6/int_pages_online.txt`.
- 해결: 리드 결정 — 화면은 누구에게나 한 문장, 주인용 설정 방법은 TODO_FOR_ME. app-engineer: `/imports/status`의 `problem`이 읽기 방식과 상관없이 `READER_NOT_READY_KO` "사진 읽기가 아직 준비되지 않았어요. 직접 입력으로 넣어 주세요."(키 없음·로컬 프로그램 꺼짐·모델 없음의 이유는 로그로만), `/import`의 설정 단계 목록(`SetupNeeded`)을 지우고 `ReaderNotReady`(한 문장 + "직접 입력하기 ›" → `#manual`로 스크롤), 유료 사진 읽기 안내도 회사 이름 대신 "사진은 숫자를 읽기 위해 바깥 AI 서비스로 보내고, 이 앱에 저장하지 않아요."(키 이름 `readerClaude` → `readerOutside`). `screen-check.mjs`가 그려진 글자(접힌 곳 포함)에서 공급자·모델 이름(Anthropic·Claude·OpenAI·ChatGPT·Gemini·Ollama·qwen·GDELT·FinBERT·Finnhub·LightGBM·yfinance·OpenFIGI·Upbit, "Finance"가 뒤따르지 않는 Yahoo)과 파일 경로(`.env`·`backend/`·`*.py` 등·`C:\`)를 세어 1 이상이면 실패. 펀드 보유 회사 이름 칸(`/compare`의 "ANTHROPIC PBC" 같은 데이터)은 `data-company-name`으로 표시해 세지 않음. 반대 검사 neg.html(이름 5·경로 5 → exit 1)·clean.html(0 → exit 0). 시험 `test_imports.py` 끝(세 경우 모두 같은 한 문장), `Import.test.tsx`, `sourceWords.test.ts`(금지 이름에 Claude·Ollama·OpenAI 추가). 임시 서버(유료 읽기 키 비움 8041, 로컬 읽기 죽은 주소 8042)에서 `/import` 390·770 직접 확인.
- 검증: verifier 6회차(2026-12-03, 8564b3f 사본) → **일부 실패**. 통과: 유료 읽기 키 비움(8031)·로컬 읽기 죽은 주소(8032) 둘 다 `problem`이 같은 한 문장, `/import` 390·770 같은 문장 + "직접 입력하기 ›", 이름·경로 세기 반대 검사(이름 1·경로 2 → exit 1, clean 페이지 0). 실패: 같은 이름 세기가 재무 카드 회사 소개(데이터)의 제품 이름을 세어 실제 장부로 돌린 관문이 실패(ISSUE-091). 못 세는 모양(입력칸 속성·일부 경로·이름) → ISSUE-095. status API 응답에는 `engine`·`model` 값이 남음(화면에는 안 보임).

### [ISSUE-088] 허용폭이 소수 7자리 이상이면 "N%포인트 넘게"가 실제 차이보다 크게 읽힌다
- 현상: 허용폭 b=5.032922998279121, 실제 차이 d=5.032922999279121(over)에서 "목표 80.0%보다 5.032923%포인트 넘게 많아요"(실제 차이는 5.032923보다 작음). 무작위 240,591문장 중 103건, 모두 7자리 이상 허용폭. 심각도 아주 낮음.
- 원인: `band_pt_ko`가 `:.6f`로 반올림해 허용폭 표기를 올리고, over 마지막 갈래가 그 표기를 "넘게"의 하한으로 쓴다(verifier 확인). API `rebalance_band_pt`는 임의 실수를 받는다.
- 근거: `strategy/coach.py:341,405`, 스크래치 `verify-L6/fuzz082.txt`.
- 해결: risk-engineer: `band_pt_ko`가 허용폭 표기를 "실제 허용폭에서 `PCT_TOL`(1e-9) 안이고 `band + EPS`(1e-12) 이하인 값 중 소수 자릿수가 가장 적은 것"(자릿수 0~9마다 반올림 → 내림 후보, Decimal 정밀도 80)으로 정한다. 그래서 허용 밖으로 판정된 차이는 언제나 표기보다 크고 "N 넘게"의 N ≤ 실제 차이, 사람이 넣은 값("2.55"·"0.00001"·"1.2345678")은 그대로, 10자리 이상은 9자리. 허용 밖 마지막 갈래에 안전장치(차이가 표기보다 크지 않으면 숫자 없이 "조금 많아요/적어요", 비유한 값 제외). 판정은 그대로. 예: "목표 80.0%보다 5.032922998%포인트 넘게 많아요". 시험 `test_coach.py` 끝 2개(이슈 예·7/8/10자리 경계·흔한 값 그대로, seed 20261203 무작위 4,000 허용폭 × 경계 차이 — 옛 코드로 둘 다 실패 확인). evaluation-engineer가 엔진을 보기 전에 정한 규칙 R0~R4(스크래치 `eval-fix6/RULES.txt`)로 `test_coach_math.py` 끝 `TestBandWordsWithManyDecimals` 7개(무작위 6,000건 포함): 옛 코드 R2 위반 299건 → 새 코드 0.
- 검증: verifier 6회차(2026-12-03, 8564b3f 사본) → **통과**. 엔진을 보기 전에 정한 규칙 R1~R5(`verify-L7/RULES_088.txt`: 표기 허용폭과 실제 차이 ≤ 1e-9이고 실제+1e-12를 넘지 않음, "N 넘게"의 N ≤ 실제 차이, 허용 안 숫자 ≤ 표기, 방향·부호·하이픈 없음, 흔한 입력 그대로 표기)로 `fuzz088.py`(seed 20261206, 허용폭 소수 0~15자리 3,000개 × 경계 오프셋 24개 양방향 + 무작위 + 이웃 float) 270,847번 호출 → 위반 0, 파싱 실패 0. 흔한 값 0·5·10·2.5·2.55·1e-5·99.5·0.1·1.2345678·33.333333333이 그대로 표기.

### [ISSUE-089] 규칙 설정이 단기 이동평균 ≥ 장기 이동평균을 받아들인다
- 현상: 임시 서버에서 `PUT /api/rules/settings`에 `ma_short=200, ma_long=20`을 넣으면 200으로 저장된다(verifier가 원복). 화면 이름("60일 평균 아래"·"20일선 위")과 실제 창이 어긋날 수 있다. 기존부터로 보임. 심각도 낮음.
- 원인(가설): 스키마·서비스에 두 값의 순서 검사가 없다(`ma_short.*ma_long` 검색 0건).
- 근거: 스크래치 `verify-L6/api422b.txt`.
- 해결: risk-engineer: `strategy/rules.py`에 `MovingAverageOrderError(ValueError)`(scope·symbol·short·long·scope_ko)와 `check_moving_average_order`, `RuleSettings.__post_init__`에서 덮어쓴 뒤 값 기준(전역 → 코인 → 종목) `ma_short < ma_long`이 아니면(같아도) 거부 — `replace`·`from_config`·프리셋 경로 모두 같은 검사. 지금 이동평균은 전역 값뿐(`SymbolRule`·`AssetClassRule`에 필드 없음, 시험으로 단언)이라 층별 검사는 대비용. 시험 `test_rules.py` 끝 3개(옛 코드는 ImportError로 실패). 기본값·프리셋 3종 통과. 설정값 시작 검사(risk-engineer): `config.Settings`의 `model_validator`가 `AM_RULES_MA_SHORT ≥ AM_RULES_MA_LONG`이면 시작을 거부(메시지는 설정 이름만, 값은 찍지 않음, `hide_input_in_errors` 유지), 시험 `test_rules.py` 끝(60/60·200/20·61/60 거부, 기본값·59/60 통과, 오류 글에 값 없음), `test_rules`·`test_security`·`test_coach` 501 통과. app-engineer: `services/rules.py`가 `MovingAverageOrderError`를 잡아 422 `invalid_rule_settings` "짧은 이동평균 기간(200일)은 긴 이동평균 기간(20일)보다 짧아야 해요."(코인·종목 덮어쓰기면 "코인 규칙의 …"·"BTC 종목 규칙의 …"), `defaults()`도 `from_config`의 같은 예외를 500 대신 같은 422로(시작 검사를 빠져나간 경우의 두 번째 방어). 시험 `test_rules_api.py` 끝(200/20·60/60 PUT 422와 저장값 유지, 저장된 규칙 없이 기본값이 뒤집힌 상태에서 규칙·코치·배우기 API 7개가 500이 아님), `Rules.test.tsx`(422 문장이 화면 경고 상자에 그대로). 임시 8041에서 PUT 200/20 → 422 확인.
- 검증: verifier 6회차(2026-12-03, 8564b3f 사본) → **통과**. `Settings`가 200/20·60/60·61/60·"abc" 거부·59/60 통과, 오류 글에 값 없음, uvicorn도 200/20으로는 시작 거부. 임시 8030 PUT 200/20·60/60·61/60 → 422 한국어 문장, 저장값 (20,60) 유지, 20/60은 200. 저장된 규칙을 지우고 기본값을 200/20으로 바꾼 상태에서 규칙·코치·배우기·포트폴리오 API 15개 + PUT 프리셋 → 500 없음(`verify-L7/api089.txt`·`flip089.txt`).

### [ISSUE-090] 코치 서비스가 엔진의 영어 검증 글을 사용자 문장에 붙인다
- 현상: `services/coach.py`의 7곳(정책 적용 395·현금 기록 414·기준 적용 541·정책 저장 594·현금 저장 608·과거 수익률 단서 881·사기 전 확인 1221)이 `{exc}`로 엔진(`strategy/coach.py`) 예외 글을 붙인다. 엔진 `raise ValueError` 90곳은 대부분 영어라, 사용자가 고칠 수 있는 422는 화면이 서버 문장을 그대로 보이므로 정책 폼에 "정책이 잘못되었습니다: goal_krw must be positive" 같은 글이 보일 수 있다. ISSUE-083에서 남겨 둔 항목, app-engineer가 086 보고에서 다시 짚음. 심각도 중간.
- 원인: 엔진 검증 문장이 영어이고, 오류 문장 시험의 `{exc}` 검사가 `services/coach.py`를 대상 파일에 넣지 않았다(확인됨).
- 근거: `backend/app/services/coach.py:396,415,541,594,608,881,1222`, `strategy/coach.py:302-314,479-499,553-559`.
- 해결: risk-engineer: `strategy/coach.py`에 `InputError(ValueError)`(`field`·`message_ko`, `str(exc) == message_ko`)와 `INPUT_FIELD_LABELS_KO`(필드 → 화면 라벨), 사용자 입력 검증 33종(Policy 11필드·CashRecord 3필드·프리셋·pretrade_check 입력·what_if_weights)을 한국어 "~요" 문장으로(예: "목표 금액에는 0보다 큰 금액을 적어 주세요", "주식·코인·현금 목표 비중의 합이 지금 90%예요. 합이 100이 되게 적어 주세요"). 내부 불변식은 영어 ValueError 그대로. 경계값 변화 없음(`test_coach.py` 끝 성질 시험, 554 통과). evaluation-engineer: `test_coach_math.py`의 영어 단언 28곳을 `InputError` + `field`로, HEAD 엔진을 읽어 잡은 거부 경계 시험 13개 추가(323 통과, 경계 변화 없음). app-engineer: `services/coach.py`의 `{exc}` 7곳 → `InputError`는 `message_ko` 그대로, 그 밖은 로그 + 원문 없는 상수(`STORED_POLICY_INVALID_KO` 등), `_dec`·`_date`의 영어 필드 이름·입력 원문 제거, 빈 종목은 "종목을 적어 주세요". 새 `api/validation.py`가 `/api/coach` 경로의 FastAPI 입력 검증 422(영어 목록)를 한국어 한 문장 `{"detail", "code": "invalid_input"}`으로(예: goal_krw −1 → "목표 금액에는 0 이상의 숫자를 적어 주세요"), 다른 경로는 기본 그대로. `api/coach.py` what-if 비중 원문 되풀이 제거. 시험: `test_error_messages.py`의 원문 금지 검사 대상에 `services/coach.py`(`test_refusal_pastes_no_exception_text`), 엔진 `InputError` 문장 전수 검사(`test_input_error_sentences_are_plain_korean`), `test_coach_api.py` 끝 19건(정책·현금·사기 전 확인·what-if·깨진 저장 행), `Coach.test.tsx`(422 문장이 그대로 보임). 반대 검사 2종 실패 확인(스크래치 `app-fix6/neg090`). 관련 백엔드 464 + 164 통과, 프론트 884 통과. 남김: 코치의 "~다"로 끝나는 옛 거절 문장 일부(원문·영어 없음).
- 검증: verifier 6회차(2026-12-03~04, 8564b3f 사본, 임시 8030·5190) → **일부 실패**. 통과: 정책 PUT 28종·사기 전 확인 10종·what-if 10종·리뷰 2종·프리셋 1종에서 영어 필드 이름·snake_case·"Input should"·예외 이름 0, 입력 원문("abc"·"2026-13-45" 등) 되풀이 0, 다른 경로 422는 FastAPI 기본 그대로, 390 코치 정책 폼·사기 전 확인 경고 상자에 서버 문장 그대로, 값이 틀린 저장 행은 500 없이 한국어 422. 실패: JSON이 아닌 저장 정책·현금 행은 코치·배우기 API 8개가 500, 검증에 실패한 저장 정책은 화면에서 복구할 길이 없음(ISSUE-092). 진단 창 reason의 `WINDOW_ERROR_KO.format(error=exc)` 2곳이 엔진 영어 원문을 붙임(ISSUE-094). 문장 다듬기(ISSUE-096). "~다"로 끝나는 거절 7종은 남김대로.

### [ISSUE-091] 화면 점검이 회사 소개(데이터)에 든 제품 이름을 공급자 이름으로 세어, 실제 장부로 돌린 관문이 실패한다
- 현상: 8564b3f에서 `.\scripts\precommit.ps1 -Screens`(5173, 실제 장부)가 5단계에서 실패 — `/assets/:symbol` 4너비 모두 "PROVIDER OR MODEL NAME x1 (Gemini)". 재무 API의 영어 회사 소개에 제품 이름이 들어 있다. seed 임시 서버로는 0이라 087의 "71회 0건"이 이 경우를 보지 못했다. 심각도 중간(관문이 실제 데이터에서 늘 빨가면 실패를 무시하게 됨).
- 원인: `screen-check.mjs`가 `data-company-name` 요소만 빼고 세는데, `FundamentalsCard`의 회사 소개 문단(영어 원문)에는 그 표시가 없다(verifier 확인).
- 근거: 관문 로그 `%TEMP%/asset-manager-precommit-20261203-183846/screens/report.json`(`sourceNames:["Gemini"]`), `verify-L7/precommit_out.txt`·`sc_l7desc.txt`.
- 해결: (app-ia, 2026-12-04) 외부 데이터 글에 붙이는 일반 표시 `data-external-text`를 만들어 `FundamentalsCard`의 회사 소개, `NewsCard`의 제목·매체, `CongressTrades`의 의원 이름·원문 링크에 달고, 회사 이름에는 기존 `data-company-name`을 달았다. `screen-check.mjs`는 두 표시가 붙은 요소의 글자와 속성 글자를 빼고 센다.
- 검증: 작성자 확인 — 표시 없는 회사 소개 페이지(l7desc)는 이름 1로 여전히 걸리고, 표시를 단 페이지(l7datamarked, Gemini·Ollama·Claude·경로 포함)는 0. seed 사본 화면 점검 67회 0건. verifier 7회차(2026-12-04) → 일부 통과. 실제 장부 `-Screens` 관문 통과(공급자 이름 0), 표시 없는 회사 소개는 여전히 1로 걸리고 표시한 글은 0(`verify-L8\sc_neg*.txt`). 남음: 종목 화면 머리·재무 요약 부제·가져오기·거래 검색의 회사 이름에 표시가 없음(ISSUE-102).

### [ISSUE-092] 저장된 정책·현금 행이 깨지면 코치·배우기가 500이거나, 고칠 화면이 없는 안내를 낸다
- 현상(8564b3f 사본): (a) `policy_json`·`cash_json`이 JSON이 아니면 `/api/coach/policy`·`diagnosis`·`rebalance`·`presets`·`pretrade`·`stress`, `/api/learn/skills`·`week`가 모두 500. (b) 값이 틀린 저장 정책은 모든 코치 API가 422 "저장된 기준을 읽지 못했어요. 내 기준 화면에서 다시 골라 주세요."인데, 390 `/my-standard`는 그 한 줄만 그리고 기준 고르기 버튼이 없고 `/coach`도 정책 폼 없이 같은 문장만 세 번 — 화면으로 복구할 길이 없다. (c) 저장된 현금이 음수면 저장 행 문구 대신 "원화 현금에는 0 이상의 숫자를 적어 주세요"(사용자는 아무것도 적지 않음). 심각도 중간(검증 규칙을 나중에 조이면 예전 저장 행이 이 상태가 됨).
- 원인(가설): JSON 칼럼 디코드 오류가 서비스의 `ValueError` 처리 밖에서 나고, GET policy·presets가 저장 행을 검증한 뒤에만 답해 폼을 그릴 기본값도 오지 않는다.
- 근거: `verify-L7/broken090.py`·`broken090.txt`·`int_recover.txt`.
- 해결: (app-fix8, 2026-12-04) 원인 확인 — JSON 칸 디코드가 ORM 읽기에서 나 서비스 밖이었다. `services/coach.py`가 정책 행을 글자로 읽어 직접 풀고(`_stored`·`_decode_json_object`), JSON 아님·객체 아님·검증 실패를 모두 "읽지 못한 행"으로 다룬다(원문은 로그만). `GET /api/coach/policy`(`policy_payload(recover=True)`)·`/presets`는 깨진 행이면 200 + 기본값 + `stored_invalid`·한국어 안내, 계산 API는 한국어 422 그대로. 저장(`PUT /preset`·`/policy`)은 칸 단위로 덮어써 깨진 행을 고친다(프리셋은 현금 칸 유지). `stress.py`·`standard_saved`는 id만 읽고, 용어 카드는 깨진 행이면 상한 줄만 뺀다. 화면: `/my-standard`는 안내 한 줄 + 세 기준 카드, `/coach`는 안내 + 기본값 폼(진단·리밸런싱·리뷰는 저장 전까지 숨김). 음수 현금은 `STORED_CASH_INVALID_KO`.
- 검증: 작성자 확인 — 깨진 행 9종 × 코치 8경로 500 없음, 배우기 4종 × 2경로, 390·770에서 깨진 행 → 고르기/저장 → 다시 열기 정상(`scratchpad\app-fix8\caps\`). pytest 관련 911 passed, vitest 907, tsc·oxlint·build 0. 셸로 저장소에 쓴 호출 0건(리드 실행 기록 검사), 리드가 백엔드 재시작 뒤 openapi에 `stored_invalid` 확인. 남은 점: 저장 행이 있으면 깨진 상태에서도 코치 머리말이 "내가 정한 정책을…"이라 쓴다(내 기준 한 화면 작업에서 다룸; app-standard가 `useStandardState`로 고침). verifier 7회차 → 통과. 임시 8070에서 깨진 행 9종×15경로 500 없음, 422·안내 모두 한국어, 390 `/my-standard`에서 고르기·세부 조정 저장으로 복구, 다시 열어도 정상(`verify-L8\broken092.txt`·`int092\`). 남은 점(낮음): 현금만 깨지면 `presets.stored_invalid=false`라 첫 화면 안내가 없고 기준을 다시 골라도 현금 칸은 그대로(사기 전 확인·배우기는 "내 기준 화면에서 현금을 다시 적어 주세요"라 안내). 위 해결 줄의 `/coach` 화면 설명은 이제 넘김 화면이다(복구 화면은 `/my-standard`).

### [ISSUE-093] 커밋 전 관문의 위생·누출 검사가 걸러야 할 것을 통과시킨다
- 현상(스크래치 임시 git 저장소, 합성 티커): (a) 스테이지한 루트 새 파일 통과 (b) 스테이지된 새 파일·`git mv`한 파일 이름에 든 보유 티커 통과(추적 안 된 파일만 이름을 봄) (c) `*.db.bak`·`.db.backup`·`.db3`·`.sqlite-wal`·`.sqlite-journal`·`.env~`·`.env-local`·`prod.env`·`env.local` 통과(앞의 다섯과 `.env~`는 `.gitignore`에도 없음) (d) 비밀 형태 목록에 scrypt 해시·세션 비밀·터널 토큰·`sk-proj-`·Finnhub 키 줄·개인 도메인 이메일·`yahoo.co.kr` 없음 (e) 바이너리(캡처 PNG)·5MB 넘는 글 파일을 보지 않음 (f) seed 식별자의 밑줄 낱말이 허용 목록이 됨 (g) 요약 표에 tsc 오류 개수가 안 나옴(PowerShell이 `$n개`를 변수로 읽음). 심각도 중간(실제 장부 백업·티커가 커밋에 들어갈 수 있음).
- 원인: `precommit_scan.py`의 `root_strays`·파일 이름 검사가 추적 안 된 파일만 보고, 금지 접미사·비밀 패턴 목록이 좁고, 단어 경계에서 `_`를 경계로 본다(verifier 확인).
- 근거: `verify-L7/neg_scan.py`·`neg_scan.txt`, `scripts/precommit.ps1` 4a.
- 해결: (eval-fix6, 2026-12-04) `backend/scripts/precommit_scan.py`를 다시 썼다. (a) 스테이지로 추가하거나 이름을 바꿔 루트로 옮긴 파일도 실패, (b) 파일 이름 검사가 추적 안 된 파일 + `git diff HEAD --diff-filter=AR`을 본다, (c) DB 확장자 뒤 `.`·`-`·`~`가 오는 사본과 `.env` 변형(`.env.example`만 예외)을 대소문자 무시로 금지, (d) scrypt 해시·`eyJ…` 토큰·`sk-proj-` 등·이름이 KEY/SECRET/TOKEN/PASSWORD/HASH로 끝나는 설정 값·허용 목록 밖 이메일을 비밀 형태로 추가, (e) 이미지·바이너리는 내용을 읽지 않고 "직접 확인" 경고로 알리며 글 파일은 크기 제한 없이 줄 단위로 읽는다, (f) seed 허용 목록을 찾을 때 `_`를 글자로 본다, (g) `precommit.ps1`의 `$n개`를 `${n}개`로 고치고 같은 모양을 막는 시험을 넣었다. 리드가 `.gitignore`에 같은 범위의 DB 사본·env 변형 이름을 넣었다. 일부러 남긴 것: PNG 속 티커 바이트(경고만, 리드가 경고 목록 파일을 직접 연다), URL 속 소문자 티커(대소문자를 무시하면 흔한 낱말과 겹쳐 관문이 늘 실패).
- 검증: 작성자 확인 — `tests/test_precommit_scan.py` 75 passed, verifier 사본 `neg_scan.py` 32건 중 30건 걸림(남은 2건은 위의 의도된 것), 실제 작업 트리 관문 1·2단계 통과. 셸로 저장소에 쓴 호출 0건(리드 실행 기록 검사). verifier 7회차 → 통과(6회차 32건 중 30건, 남은 2건은 의도대로). 새 구멍 9건(스테이지 내용과 작업 트리가 다를 때, 고친 바이너리·UTF-16 경고 없음 등)은 ISSUE-103(`verify-L8\neg_scan8.txt`).

### [ISSUE-094] 오류 문장 시험이 보지 않는 거절 모양이 남았고, 코치 진단 창 이유에 엔진 영어 원문이 붙는다
- 현상(8564b3f 앱 사본 + 원본 시험): 영어 거절을 `DomainError as Refuse` 별칭, `except ValueError as problem: f"…{problem}"`, `{exc}` 검사 대상 밖 파일의 `f"…{exc}"`, 한국어 도우미에 영어 인자, 매개변수 자리표시자(`f"…{reason}"`), services·api 밖의 DomainError로 넣으면 시험 통과. 별도로 `services/coach.py:940·1025`의 `WINDOW_ERROR_KO.format(error=exc)`가 엔진 `_check_returns`의 영어 글을 진단 창 `reason`에 붙인다(거절이 아니라 시험이 보지 않음). 심각도 낮음(지금 사용자 문장에는 해당 없음, 진단 reason만).
- 원인: 수집기가 이름으로만 거절 클래스를 찾고, `EXC_PLACEHOLDER`가 이름 4개만 보며, 원문 금지가 `EXC_CHECKED` 파일에만, 매개변수는 "0"으로 채우고, 범위가 services·api뿐(verifier 확인).
- 근거: `verify-L7/neg086.txt`, 8564b3f `backend/app/services/coach.py:186,940,1025`.
- 해결: (app-fix8, 2026-12-04) `tests/test_error_messages.py`: 범위를 `app/` 전체로, 별칭(`as X`·`X = DomainError`) 추적, 예외를 담은 자리표시자는 이름과 무관하게 `{exc}`로 보아 모든 파일에서 금지(예외는 `EXC_ALLOWED`, 지금 비어 있음), 도우미 인자를 실제로 읽음, 매개변수 자리표시자는 호출처 인자로 다시 읽고 풀리지 않는 것만 `PARAMS_ALLOWED`(6개, 라우트에서 받은 티커·id, 낡은 항목은 실패). `services/coach.py`의 `WINDOW_ERROR_KO.format(error=exc)` 두 곳을 지우고 경우별 문장(`WINDOW_NO_ROWS_KO`·`NON_FINITE_KO`·`WINDOW_FAILED_KO`)으로, `update_policy`의 영어 칸 이름 문장을 `POLICY_MISSING_KO`로 바꿨다.
- 검증: 작성자 확인 — verifier neg086 17경우를 사본에 다시 넣어 17/17 기대대로(`scratchpad\app-fix8\neg094.txt`). verifier 7회차 → 통과. 현재 코드 사본에 25경우를 넣어 24경우 기대대로(놓친 1경우는 api의 `HTTPException` 영어 detail, 지금 쓰는 곳 0). 남은 점(낮음): `services/learn.py:689`가 `replay_trades`의 영어 ValueError를 배우기 단서에 붙임(`verify-L8\neg094.txt`).

### [ISSUE-095] 화면 점검의 공급자 이름·경로 세기가 입력칸 글자와 일부 경로·이름을 보지 않는다
- 현상(스크래치 HTML): `placeholder`·`value`·`title`·`aria-label`에 든 이름·`backend/.env` → 0, `.\scripts\dev-backend.ps1`·`asset_manager.db`·`C:/Users/…`·`/home/…`·`alembic.ini`·`server.log` → 0, GPT-4o·Llama·Mistral·Hugging Face·pypdf·Cloudflare → 0. 심각도 낮음(지금 화면에는 0건).
- 원인: `textContent`만 읽고, 경로 패턴이 역슬래시 드라이브와 일부 확장자만 본다(verifier 확인).
- 근거: `verify-L7/sc_l7attr.txt`·`sc_l7paths.txt`·`sc_l7names.txt`.
- 해결: (app-ia, 2026-12-04) `screen-check.mjs`가 `placeholder`·입력칸의 실제 값·`title`·`aria-label`·`alt` 글자도 센다. 경로 패턴에 `.ps1`·`.db`·`.ini`·`.log`, `C:/`·`/home/`·`/Users/`·`%USERPROFILE%` 꼴을, 이름 목록에 GPT·Llama·Mistral·Hugging Face·pypdf·Cloudflare·LGBM을 더했다("Yahoo Finance"는 출처 표기라 허용 유지). 같은 화면에서 이름 붙은 숫자(`data-figure`)가 두 번 나오면 실패하는 칸도 새로 넣었다(계획 N "숫자 하나는 한 곳에").
- 검증: 작성자 확인 — verifier 페이지 사본 l7attr 이름 4·경로 2, l7paths 경로 8, l7names 이름 7, l7pos 이름 1·경로 2, l7clean 0. verifier 7회차 → 통과. 속성 5종·textarea·option 글자를 셈. 남은 구멍(낮음): 요소 경계에서 붙은 글자, `.md`·`.yml`·`.sh`·`docs/`·`deploy/` 경로, 드라이브 없는 `\Users`, sklearn·PyTorch 등, 뒤에 글자가 붙은 이름(`verify-L8\sc_neg.txt`).

### [ISSUE-096] 코치 입력 거절 문장의 다듬을 곳
- 현상(임시 8030·5190): 깨진·배열 본문 → "입력한 값의 값을 다시 확인해 주세요"("값" 겹침), 사기 전 확인 API `amount_krw=1e300` → "…1e+11 이하의 숫자를…"(과학 표기; 화면은 클라이언트가 먼저 막음), 리뷰 `month=2026-13` → "달은 YYYY-MM 형식이어야 합니다 (2026-13)"(입력 되풀이·영문 형식), 사기 전 확인 금액 칸 아래 "990.00억원", 클라이언트 문장 "목표 금액 (만원): 0 이상의 숫자를 입력하세요"가 서버 문장과 모양이 다름. 심각도 아주 낮음.
- 원인(가설): `validation.py`의 `GENERIC_KO`+`FALLBACK_LABEL_KO` 조합, `_bound`의 `{x:,.10g}`, 리뷰 라우트의 옛 문장.
- 근거: `verify-L7/api090.txt`·`int_pretrade_click.txt`·`int_coach390.txt`.
- 해결: (app-fix8, 2026-12-04) 가설 확인. `api/validation.py`: 이름 없는 칸은 `GENERIC_UNLABELLED_KO`("입력한 내용을 다시 확인해 주세요"), 원화 상한은 `won_ko`("1,000억원 이하로"), nan·inf는 "숫자를 적어 주세요", `_bound`는 과학 표기 없음, `month` 형식 오류는 서비스와 같은 `MONTH_FORMAT_KO`("달은 2026-01처럼 연도-월로 골라 주세요"); `_parse_month`의 `0000-05` 500도 막음. 화면: 금액 칸 아래 `amountReadKo`("990억원", "1억 2,345만 6,789원"), 코치 폼 클라이언트 문장을 서버 문장 모양으로(`plainLabel`·`FORM_*_KO`).
- 검증: 작성자 확인 — API·화면 문장 전후 대조, `pretradePhrases.test.ts`·`coach.test.ts` 통과. verifier 7회차 → 통과. TestClient 17경우 모두 한국어 한 문장, 500 없음(`verify-L8\api096.txt`). 아주 낮음: what-if `weights_pct=1e999`가 옛 모양 "VOO: 비중은 … 숫자여야 합니다", 프리셋 이름 오류가 "기준의 값을 다시 확인해 주세요".

### [ISSUE-097] 사기 전 확인이 이미 손절선 아래인 종목을 "기준 가까움"·"기준 안 0.0%"로 보이고, 같은 종목에 "더 넣을 수 있는 돈"을 앞세운다
- 현상(페르소나 검수, 실제 앱 390px, 2026-12-04): 이미 손절선 아래인 종목을 더 사는 계산에서 (a) 그 줄의 칩이 "기준 가까움"이고 접기 안에만 있음, (b) "손절선 손실 한도"가 여러 종목이 손절선 아래인데 "기준 안 · 0.0%", (c) 머리 문장은 "항목이 있어요"인데 첫 화면에는 비중 1개만, 접기 이름은 "확인하지 못한 것 1개"인데 안에 기준 넘음 4개, (d) 같은 코인을 `/my-standard` 비중 맞추기는 "줄이기 약 100만원", `/pretrade`는 "기준 안에서 더 넣을 수 있는 돈 약 88만원", 종목 화면은 "손절선 아래" 칩 옆에 "다음 추가 매수 가격 · 이미 이하", (e) "지난 가격" 문단에서 1년 고점 대비 하락을 두 번 말하고 접기 안 손절선 줄이 위 문단을 되풀이. 심각도 높음(초보자가 "안전"으로 읽음).
- 원인(가설): `coach.pretrade_check`의 `below_stop` 줄 상태가 warn이고 손절 합산이 이미 아래인 종목을 0으로 세며, `room_krw`가 종목 상한만 보고 자산군 목표·손절선 상태를 보지 않는다. 화면은 `status_from_buy`만 접기 밖에 둔다.
- 근거: `scratchpad\persona-1\out\c-03-result-*.png`·`c-04-detail-*.png`, `persona-2\out\a-04-result-*.png`(실제 값이 찍혀 있어 밖으로 옮기지 않음).
- 해결: (백엔드, risk-097, 2026-12-04) 가설 확인. `pretrade_check`: 손절선 아래 종목 매수 줄은 over/over·effect worse로 `status_from_buy`에 들어감. 손절 합산은 손절선 아래 보유가 있으면 ok·warn 금지 — 나머지만 세어 한도를 넘으면 over, 아니면 unknown(이미 지난 손실은 한도와 비교할 수 없어 warn은 사실이 아닌 말이 됨). "더 넣을 수 있는 돈"은 손절선 아래·비중 맞추기 줄이기 종목(`coach.rebalance_reduces`, 비중 맞추기와 같은 계산)·자산군 목표 초과·코인 전체 상한 초과면 null + 새 필드 `room_withheld`·`room_withheld_ko`. 300개 무작위 장부로 사기 전 확인과 비중 맞추기가 반대말을 하지 않는다는 시험. 판단: 기본 기준에서 주식만 가진 사람은 "자산군 목표 초과"로 대부분 이 줄이 사라진다(비중 맞추기도 같은 말을 하므로 모순은 없음) — eval-097에 손계산·의견 요청. 화면(접기 밖 표시·접기 이름)은 app-fix9.
- 검증: verifier 8회차(2026-12-10) → 부분 통과. 손절선 아래 매수 3,000건 모두 over/over·worse, `room_withheld` 16,103건 일치, 진단·비중 맞추기와 목표 불일치 0. 남은 문제는 ISSUE-112·113·114(`verify-L9\a_pretrade.txt`).

### [ISSUE-098] 홈 "지금 확인할 것"의 "자세히 ›"가 그 항목들을 모아 보는 곳이 아니라 다른 화면으로 간다
- 현상(페르소나 검수): "N종목이 손절선 아래"의 "자세히 ›"는 `/my-standard`(기준 고르기)로, "○○ 화면에서 보기"는 첫 종목 하나만, "이 밖에 3건 더 있어요"는 링크 없음, 배당락 줄의 "자세히 ›"는 강의로 간다(같은 이름, 다른 목적지). 옛 규칙 점검 표가 사라져 손절선 아래 종목을 모아 볼 곳이 없다. "한 종목 최대 비중 넘음" 줄을 보고 홈 목록에서 그 비중을 찾을 수 없다(보유 줄에서 비중을 뺌). 심각도 높음.
- 원인: 계획 N이 규칙 결과 표를 없애며 목록의 목적지를 정하지 않았다(리드 계획 누락).
- 근거: `scratchpad\persona-1\out\home-00-home-*.png`.
- 해결: (app-fix9, 2026-12-04) 여러 종목을 세는 줄은 그 자리에서 "하나씩 보기 (N개)"로 펼쳐 종목마다 이름 붙은 숫자(현재가·손절선, 지금 비중·최대 비중, 날짜)와 "종목 보기 ›". 코치 위반 줄은 "이 밖에 N건"까지 펼침, 링크 글자는 목적지 이름("구성 보기", "흔들림 보기", "기준 바꾸기", "○○ 강의 보기"), 홈 확인 목록의 "자세히 ›" 제거.
- 검증: verifier 8회차 → 통과. 확인 목록에 "자세히 ›" 0개, 펼친 줄마다 이름 붙은 숫자와 목적지 이름(`verify-L9\pages390\home.*`).

### [ISSUE-099] 같은 이름이 화면마다 다른 숫자·다른 이름이 같은 숫자
- 현상(페르소나 검수): 홈 "손절선 아래 N종목"과 배우기 "손절선 아래에 머문 채 들고 있는 종목 M개"(N≠M, 판정·창이 다름), 홈 "지금까지"와 `/portfolio` "평가손익"(뜻이 겹쳐 보임; 실제로는 지금까지 = 평가 + 실현 + 배당), 종목 화면 "20일 평균 가격"과 세부 조정 "짧은 이동평균". 심각도 중간.
- 원인(가설): 계획 N 원칙 2(이름 하나는 뜻 하나)를 숫자 위치 정리에만 적용하고 판정 이름은 점검하지 않음.
- 근거: `scratchpad\persona-1\out\h-00-learn-*.png`·`g-00-portfolio-1.png`·`c-02-std-open-*`.
- 해결: (2026-12-04) 서버(risk-097): 배우기 습관 줄을 "손절선 아래로 내려간 뒤 며칠째 계속 들고 있는 종목"으로. 프론트(app-fix9): 성과 탭 머리에 "지금까지 손익 = 평가손익 + 실현손익 + 배당" 한 줄, 환차손익은 "평가손익 안의 환율 몫"으로 평가손익 아래(근거 `services/portfolio.py` summary·`_fx_pnl_krw`), 세부 조정의 이동평균 칸 이름을 "짧은/긴 평균 가격의 날 수". 새 용어 카드 "지금까지 손익"은 quant-105.
- 검증: verifier 8회차 → 부분 통과. 적힌 네 이름은 고쳐짐. "한 종목 최대 비중"이 화면마다 다른 값(ISSUE-111).

### [ISSUE-100] 쉬운 화면에 남은 전문어·작은 글자·되풀이
- 현상(페르소나 검수): "%포인트"(종목 화면·사기 전 확인), "리밸런싱·허용 오차·표본"(배우기), 설명 없는 ARKK·BRK-B·QQQ(`/portfolio` 비교 곡선), "실매매·모의투자"(`/my-standard` 바닥), 종목 화면 "60일 평균 아래 … (기준 5일)", "1개월 뒤 손절선 아래로 끝날 가능성: 아주 높은 편"과 같은 화면 "예측 우위 없음"의 충돌, 숫자 둘 한 줄 줄바꿈("20일 평균 가격 · 60일 평균 가격", "한 종목 최대 / 비중"), 손익 구성에서 환차손익이 평가손익 안인지 불분명, 비교 차트 x축 "26.11" 세 번, 홈 "▼−18.7% 낮아요"(같은 뜻 세 번), 홈 "지금까지"·"투자원금"에 용어 카드 없음, 배우기 머리말이 사라진 "이번 주" 칸을 말함·"기록 부족 5개"인데 실제 6개·"0번·0.00%" 빈 증거 줄·같은 강의 링크 두 번·습관 칩과 강의 링크 12px. 심각도 중간~낮음.
- 원인: 화면 이동 중 문구 점검을 새 위치에서 다시 하지 않음.
- 근거: `scratchpad\persona-1\out\*`·`persona-2\out\*`의 화면 글자 덤프와 13px 미만 글자 목록.
- 해결: (2026-12-04) 서버(risk-097): 서버 문장의 "%포인트"를 두 값 나란히로, 금지 목록 시험. 프론트(app-fix9): 보유 줄·종목 화면 "평균단가보다 ▼−18.7%"(부호·▲▼는 손익 규칙이라 남기고 "높아요/낮아요"만 뺌), 홈 투자원금·지금까지에 용어 카드, 배우기 머리말·"표본"→"기록"·기록 부족 단서는 습관 이름 나열·빈 증거 줄 숨김·같은 강의 링크 한 번·13px, 종목 화면 20일·60일 평균 한 줄씩·"N거래일째예요 (5거래일 이어지면 알려요)"·예측 우위 없음이면 손절선 가능성 줄을 "(참고만)" 접기 안으로, 비교 곡선 아래 "비교하는 것들" 설명·x축 반복 제거, 화면 칸의 "%포인트·허용 오차" 제거, "실매매·모의투자" → "실제 주문 꺼짐 · 이 앱은 주문을 내지 않아요". 남은 것: 프론트가 서버 문장(below_ma 상세·지난 가격 중복·이동평균 경고)을 정규식으로 다시 읽는 곳 → risk-097이 서버에서 바로 쉬운 말로 내게 함.
- 검증: verifier 8회차 → 부분 통과. 쉬운 화면에 "%포인트" 0, 배우기 문구·빈 증거 줄 고쳐짐. 남은 것 ISSUE-118.

### [ISSUE-101] "내 기준"이 지금 적용 중인 숫자를 거대한 접기 안에만 둔다
- 현상(페르소나 검수): 머리는 "지금: 직접 정함"뿐이고 한 종목 최대 비중·손절선 등 지금 쓰는 숫자는 "세부 조정"(종목 수 × 5칸, 이동평균, 거래일, %포인트, 저장 버튼 두 개) 안에만 있다. 심각도 중간.
- 원인: 세 화면의 폼을 합치며 요약 줄을 두지 않음.
- 근거: `scratchpad\persona-2\out\c-02-std-open-*.png`.
- 해결: (app-fix9, 2026-12-04) "지금: …" 아래 접기 밖에 "지금 쓰는 숫자" 4줄(한 종목 최대 비중·손절선(코인 따로)·코인 전체 최대 비중·견딜 수 있는 하락), 값은 정책·규칙 응답 그대로, 이름은 세부 조정 칸과 같음(시험). 현금 행만 깨지면 첫 화면 안내(`stored_cash_invalid_ko`).
- 검증: verifier 8회차 → 통과. 접기 밖 4줄(`verify-L9\pages390\my-standard.drawn.txt`).

### [ISSUE-102] 화면 점검이 표시 없이 그리는 회사 이름 때문에 실제 장부에서 다시 실패할 수 있다 (091 남은 곳)
- 현상: `data-company-name`·`data-external-text` 표시가 없는 회사 이름이 남음 — `AssetDetail.tsx:149,153`(종목 화면 머리), `FundamentalsSummary.tsx:34`(`/portfolio` 재무 요약 부제), `Import.tsx:474,615`, `TransactionForm.tsx:175`(검색 결과). 이름 목록에 Cloudflare·Gemini·Mistral이 있어 회사 이름에 그 낱말이 든 종목을 가지면 091과 같은 이유로 관문이 실패. 심각도 중간.
- 원인: 091 해결이 회사 소개·뉴스·의원 글에만 표시를 달았다(verifier 확인).
- 근거: 위 코드 위치, 스크래치 `verify-L8\sc_neg2.txt`.
- 해결: (app-fix9, 2026-12-04) `AssetDetail` 머리 두 곳, `FundamentalsSummary` 부제, `Import.tsx` 코인 option·확인 행 이름, `TransactionForm` option, `HoldingsList`의 회사 이름 대체 줄에 `data-company-name`. 나머지는 Grep으로 이미 표시됨을 확인.
- 검증: verifier 8회차 → 부분 통과. 화면 글자는 모두 표시됨, `title`·`aria-label` 속 회사 이름은 여전히 셈(ISSUE-116).

### [ISSUE-103] 커밋 전 누출 검사가 스테이지 내용·고친 바이너리·UTF-16 글을 보지 않는다
- 현상(스크래치 임시 git 저장소, 합성 티커 ZZZ): (N1) 티커를 스테이지한 뒤 작업 트리에서만 지우면 통과, 커밋에는 들어감. (N2·N4·N5) 이미 추적 중인 PNG·UTF-16·NUL이 든 파일을 고치면 경고도 없음(새 바이너리만 경고). (N3) 새 UTF-16 글 파일(Windows PowerShell 5.1의 `>` 출력)은 경고만. (N6·N7) 소문자 JSON `"session_secret"`, `KEY = 값` 통과. (N10·N11) `AIza…`·`xoxb-…` 통과. `dump.sql`은 금지 파일 아님. 심각도 중간(N1·N2·N4), 나머지 낮음.
- 원인: 추가된 줄을 `git diff HEAD`(작업 트리)에서 읽고, 바이너리 판정이 NUL 바이트라 UTF-16을 바이너리로 보며, 고친 바이너리는 diff에 `+++` 줄이 없어 목록에 오르지 않는다(verifier 확인, `precommit_scan.py:271-346`).
- 근거: 스크래치 `verify-L8\neg_scan8.py`·`neg_scan8.txt`.
- 해결: (eval-fix6, 2026-12-04) 원인 확인. 추가된 줄을 인덱스(`git diff --cached HEAD`, 커밋되는 것)와 작업 트리 둘 다에서 읽고 인덱스에만 있는 줄에 "[스테이지된 내용]" 꼬리표. 바뀐 바이너리는 두 diff의 `--numstat -z`의 `-  -` 경로로 모아 "직접 확인" 경고(새/바뀐 개수 따로), UTF-16(BOM FF FE·FE FF)은 디코드해 검사하고 이름을 알림. Google API 키·Slack 토큰, 다른 철자의 비밀 설정(`_SECRET_SETTING_LOOSE`: 16자 이상·공백 없음·문자+숫자 섞인 덩어리만, 코드 상수·낱말 제외)을 추가. `.sql` 덤프를 금지 파일로(추적 중인 .sql 0, 마이그레이션은 Alembic .py). 리드가 `.gitignore`에 `*.sql`·`*.sql.*`를 넣음.
- 검증: 작성자 확인 — `tests/test_precommit_scan.py` 102 passed, verifier `neg_scan8.py` 사본 52건 중 50건 걸림(남은 2건은 의도된 것), 실제 작업 트리 관문 1·2단계 통과(오탐 0, 바뀐 아이콘 PNG 4개 "직접 확인" 경고 — 리드가 열어 로고뿐임을 확인). 셸로 저장소에 쓴 호출 0건(리드 실행 기록 검사). verifier 8회차 → 통과. 52건 중 50건(남은 2건 의도됨, `verify-L9\neg_scan9.txt`). 절 구조 검사의 빈틈은 ISSUE-119.

### [ISSUE-104] 숫자가 계획 N의 "한 곳"보다 많은 화면에 보인다
- 현상(seed 사본, 390): S&P500 "같은 돈"이 홈 한 줄 외에 `/portfolio` 성과 비교 범례 끝값으로. 총 자산이 범례 "내 자산 N만"과 `/review` "끝 자산"으로 다시 나옴. 비중이 8화면(홈 확인 줄·종목 화면·구성 탭 두 번·흔들림 탭·내 기준 두 곳·사기 전 확인·배우기·투자자 비교)인데 계획은 구성 + 종목 화면. 화면 점검의 같은 숫자 검사는 `data-figure`를 단 요소만 세어 구성 탭의 두 번을 0으로 냄. 심각도 중간.
- 원인(가설): 비교 그래프·습관 증거·흔들림 몫을 옮기며 범례와 문장 속 숫자를 같은 숫자로 보지 않았다.
- 근거: 스크래치 `verify-L8\pages390\*.open.txt`, `count8.txt`.
- 해결: (app-fix9, 2026-12-04) 비교 곡선의 선 끝·범례 금액을 빼고 이름만(금액은 툴팁), 선 이름 "내 자산" → "총 자산". `/review` 이번 달 "끝 자산"은 "홈의 총 자산 ›" 링크. 구성 탭 "한 곳에 몰림"은 숫자 없이 "가장 큰 종목은 맨 위의 ○○", 막대에 `data-figure="비중 N위"`. 비중이 계산 입력인 곳(흔들림 몫·비중 맞추기·바꿔 보기)은 이름 "지금 비중" + `data-figure-echo`. 홈 S&P500 줄·종목 화면 비중에 `data-figure`.
- 검증: verifier 8회차 → 통과. 총 자산·투자원금·지금까지·S&P500 같은 돈은 홈에만, 구성 탭의 비중 두 번 없어짐(`verify-L9\bc_words.txt`).

### [ISSUE-105] 강의·서버 문장이 사라졌거나 이름이 바뀐 화면을 가리킨다
- 현상: "내 자산 자세히"(`crypto_specifics.py:75`, `etf_and_index.py:76`, `reading_company_numbers.py:74`; 지금 이름 "내 돈 자세히"), "이번 주 목록의 '미국 휴장' 항목"(`crypto_specifics.py:85`), "손절 시 손실액"(`earnings_week.py:86,195`, `position_sizing.py:13`; 화면은 "손절 시 손실"), "'손절 시 손실액' 한도"(`crypto_specifics.py:79`; 칸은 "한 종목 손절선까지 손실 한도"), "리밸런싱 허용 오차"(`rebalancing_bands.py:69`; 칸은 "비중 맞추기 허용 차이"), "배우기 화면"·"공부 페이지" 섞임, `/pretrade` 서버 문장 `strategy/coach.py:183,188` "내 규칙 점검과 같은 기준"(사라진 화면 이름, 기준 저장 전에도 보임; `testing/ownStandardWords.ts`의 허용 이유가 사라짐), `lib/learn.ts:109` '내 규칙에 걸림'. 심각도 중간.
- 원인: 화면을 옮기며 옛 화면 이름을 backend/app 전체에서 찾지 않았다(실수 기록 2026-11-27 유형 재발).
- 근거: 위 위치, 스크래치 `verify-L8\pages390\pretrade_symbol_VOO_amount_1000000.open.txt:120`.
- 해결: (2026-12-04) 콘텐츠(quant-105): 강의 16편·용어 카드에서 옛 화면 이름을 새 이름으로("'내 돈 자세히' 구성 탭", 홈 "지금 확인할 것", 종목 화면 "기준으로 보면" 카드, "배우기", "거래 내역"), 칸 인용을 실제 칸 이름으로, 18편 모두 1,800자 안. `test_learn_content.py`의 `OLD_SCREEN_NAMES` 금지 목록과 용어 카드 같은 검사, `OWNED_STANDARD_RE`의 "내 규칙 점검" 예외 제거. 개념어 "규칙 점검"(D-027)·"허용 오차"(리밸런싱 개념)는 화면을 가리키지 않는 곳에만 남김. 서버(risk-097): 사기 전 확인 문장 "내 규칙 점검과 같은 기준" → "종목 화면의 손절선과 같은 기준". 프론트(`lib/learn.ts` 등)는 app-fix9.
- 검증: verifier 8회차 → 부분 통과. 화면에 나갈 옛 이름 0건, 시험은 강의·용어 카드만 막음(ISSUE-115).

### [ISSUE-106] 원칙 2(이름 하나는 뜻 하나)가 남은 곳: "총자산"·"투자금"
- 현상: 종목 화면 `RuleCard.tsx:181` "총자산의 N%", `lib/rules.ts:138` "총자산의 N%를 더 잃어요", 강의 position_sizing·diversification_basics·crypto_specifics·rebalancing_bands의 "총자산"·"투자금". 용어 카드 '투자원금'의 별칭이 "투자금"(`glossary.py:1069`)인데 '비중'·'한 종목 최대 비중' 설명(`glossary.py:1158,1174`, `lib/terms.ts:57,64`)은 "투자금"을 지금 가치로 씀. `terms.ts:64` "내가 정해 둔"은 기준 저장 전에도 보임. 심각도 낮음~중간(ISSUE-099와 같은 뿌리).
- 원인(가설): 원칙 2를 코치 응답 이름에만 적용했다.
- 근거: 위 위치.
- 해결: (2026-12-04) 콘텐츠(quant-105): 강의의 "총자산"·"투자금"을 "총 자산(가진 종목의 지금 가치)"·"넣은 돈/투자원금"으로, 용어 카드 '투자원금'의 별칭에서 "투자금"을 빼고 '비중'·'한 종목 최대 비중' 설명을 "총 자산"으로, "내 기준으로"·"내가 적어 두는"을 중립으로. 금지 목록에 "총자산"·"투자금", `find_term("투자금")`·`find_term("총자산")`는 None. 프론트(`RuleCard.tsx`·`lib/rules.ts`·`lib/terms.ts`)는 app-fix9.
- 검증: verifier 8회차 → 부분 통과. "총자산"·"투자금" 0건, 서버 문장 시험은 막지 못함(ISSUE-115).

### [ISSUE-107] 화면 삭제 뒤 남은 고아 코드
- 현상: 쓰는 곳 없음 — `homeIcons.tsx`의 RulesIcon·CoachIcon·InboxIcon·PriceTagIcon, `standard.ts`의 PRESET_ORDER, `rules.ts`의 RuleStatus, 훅 useCoachPatterns·useQuote·useGurus. 시험만 씀 — rulesAttention·stopInUse·analysisPath·latestPair·PRETRADE_INTRO_KO. 심각도 낮음.
- 원인: Coach·Rules·Welcome 화면 삭제 뒤 정리를 하지 않음.
- 근거: 스크래치 `verify-L8\unused_exports.txt`.
- 해결: (app-fix9, 2026-12-04) 아이콘 5개(LearnIcon 포함), PRESET_ORDER·RuleStatus·PRETRADE_INTRO_KO, 훅 useCoachPatterns·useQuote·useGurus, 시험만 쓰던 rulesAttention·stopInUse·latestPair와 그로 인해 고아가 된 reviewGroupPhrase·stopDistancePhrase를 그 시험과 함께 삭제. analysisPath는 홈이 쓰게 되어 남김.
- 검증: verifier 8회차 → 통과. 적힌 항목 모두 삭제. 시험만 쓰는 export가 남음(낮음, `verify-L9\unused_exports9.txt`).

### [ISSUE-108] 차트 시리즈 파랑이 손실 파랑과 거의 같다
- 현상: 홈 자산 추이의 "총 자산" 선과 흔들림 몫 막대가 `--series-1`(#2a78d6, 다크 #3987e5)인데 `--loss`(#1b64da, 다크 #449bff)와 거의 같은 파랑이고, 홈에서는 파랑 손실 숫자 바로 아래에 있다. 색 하나는 한 가지 뜻 규칙 위반. 심각도 낮음.
- 원인(가설): 계획 N이 차트를 손익 숫자 옆(홈)으로 옮겼다.
- 근거: 스크래치 `verify-L8\pages390\home@390.png`, `src/index.css:41,44,70,73`.
- 해결: (app-fix9, 2026-12-04) `--series-1`을 보라로(라이트 #8e44ad, 다크 #c56bd0). dataviz 검증기로 손실 파랑 대비 정상 시각 ΔE 16.8·19.4, 적록색약 ΔE ≥ 8.1, 강조·주의·상승·series-2 대비 ΔE ≥ 15, 카드 대비 3:1 이상. `brand.test.ts`에 OKLab ΔE 시험. 남은 점: 다크 `--loss-mark` 대비 색약 ΔE 6.1(경고 구간; 손익은 부호·▲▼ 병기).
- 검증: verifier 8회차 → 통과. 독립 OKLab 계산이 기록과 같음(`verify-L9\d108_colors.txt`).

### [ISSUE-109] 기본 기준에서 현금을 적으면 현금이 "기준 넘음", 주식이 "목표보다 적음"으로 나온다
- 현상(eval-097 손계산, 2026-12-04): 기본 기준(보통)은 `AM_STRATEGY_BUDGET_*`에서 주식 80·코인 20·현금 0이다. 주식만 가진 사람이 현금을 조금이라도 적으면 `held_class_targets`가 현금 목표 0을 남겨 주식 100·현금 0이 되고, 현금 줄은 넘음, 주식 줄은 −N로 둘 다 기준 밖이 된다(예: 5종목 100만원 + 현금 25만원 → 주식 80.8 대 100). 사회초년생에게는 "현금을 적었더니 기준 밖"으로 읽힌다. 계획 N 전부터 있던 동작(현금 목표 0)이고 이번 변경으로 생긴 것은 아니다. 심각도 중간.
- 원인(가설): 성향 프리셋과 기본 정책이 현금 목표를 0으로 둔다(비상금·대기 자금을 생각하지 않음).
- 근거: `backend/tests/test_coach_math.py`의 `TestStocksOnlyUnderTheDefaultStandard`(MIXED + 현금 25만원 사례), `app/config.py`, `strategy/coach.py`의 `PRESETS`.
- 해결: (risk-097, 2026-12-10) 순수 함수 `coach.class_basis`(`ClassBasis`: 몫의 분모와 목표를 함께)를 사기 전 확인·진단 `class_drift`·비중 맞추기·배우기가 모두 쓴다. 현금을 적지 않았거나 현금 목표 0이면 현금 줄 없이 투자한 돈 안에서 견주고, 비중 맞추기는 적은 현금을 그대로 두며(`cash_kept`) 매수 합 ≤ 매도 대금(`risk.py`는 그대로, `coach.rebalance_plan` 안에서). 종목별 목표 비중도 투자한 돈 안의 몫. 합성 60만+60만: 비중 맞추기 주문 6건(36만원 매수) → 0건, 진단 위반 2 → 0, 배우기 뚜렷함 → 걸린 것 없음. 처음 확인: 미정. 추가로 확인된 것(리드, 2026-12-10, 합성 주식 6종목 60만원 + 현금 60만원, 기본 기준): `construct_targets`의 목표 합이 1.0이고 현금 목표가 0이라, 비중 맞추기가 적어 둔 현금을 전부 주식에 넣는 목표를 만든다 → 심각도를 높음으로 올림. 방향(리드 결정, 구현 전): 현금 목표 0은 "현금 0%를 원함"이 아니라 "현금 목표를 정하지 않음"으로 본다. 이때 자산군 줄은 투자한 돈 안에서만 견주고 현금 줄을 내지 않으며, 비중 맞추기는 적은 현금을 그대로 두고 투자한 돈 안에서만 맞춘다(한 종목 최대 비중의 분모는 지금처럼 현금 포함).
- 검증: verifier 9회차 통과 — 장부 260개(API)·12,000개(엔진)에서 자산군 줄이 사기 전 확인·진단·비중 맞추기·배우기에서 같고 살 돈 ≤ 판 돈.

### [ISSUE-110] 배우기 "목표 비중에서 벗어남"이 D-042의 다시 맞춘 목표를 쓰지 않는다
- 현상(리드, 2026-12-10, 커밋 9d86177, 합성 주식 6종목·기본 기준 저장·현금 미기록): 사기 전 확인·비중 맞추기·진단은 주식 목표 100·코인 목표 없음(기준 안)인데, 배우기는 "주식 100.0% (목표 80.0%) · 코인 0.0% (목표 20.0%)"에 증거 세기 `strong`(뚜렷함). 코인을 안 가진 사람은 기준을 저장하는 순간 배우기에서 늘 "뚜렷함"이 된다. 심각도 중간.
- 원인: `app/strategy/skills.py`의 `class_drift_evidence`가 목표를 직접 계산하고 `coach.held_class_targets`를 부르지 않는다. D-042를 적용할 때 리드가 쓰는 곳 목록(사기 전 확인·진단·비중 맞추기)에 배우기를 넣지 않았다.
- 근거: `app/strategy/skills.py:757-770`, 스크래치 없는 읽기 전용 계산(위 현상의 값).
- 해결: (risk-097, 2026-12-10) `class_drift_evidence`가 `coach.class_basis`를 쓴다(ISSUE-109와 같은 기준). 줄은 가진 자산군만 적고, 견줄 것이 없으면 `insufficient`. 네 곳에 같은 무작위 장부를 넣는 시험.
- 검증: verifier 9회차 통과 — 같은 장부에서 배우기 습관이 진단과 같은 목표·판정.

### [ISSUE-111] "조심스럽게"를 고르면 한 종목 최대 비중이 화면마다 10%와 20%로 다르다
- 현상(verifier 8회차, seed 사본, 390px): 기준을 "조심스럽게"(10%)로 저장하면 (a) VOO 종목 화면의 같은 카드에 "내 기준의 한 종목 최대 비중은 10%예요"와 "지금 비중 31.3%예요. 최대 비중 20%보다 많아요"가 함께 나옴. (b) 홈에서 AAPL이 "최대 비중 넘음" 줄(지금 19.1% · 최대 10%)에 있으면서 "가까운 종목 1개: AAPL. 더 사면 넘을 수 있어요"에도 있음. (c) 추가 매수 보류도 20%로 판단. 심각도 높음(버튼 하나로 생기고 이미 넘은 종목을 "가까움"으로 말함).
- 원인: `services/rules.py:150`이 `RiskLimits.from_settings`(20%)만 쓰고 저장된 기준으로 좁히는 `policy.limits(...)`를 부르지 않는다(verifier·리드 확인). 배우기 주간 항목도 이 점검을 읽는다.
- 근거: `verify-L9\pages390\home@390.png`·`assets_VOO.open.txt:118,121`·`api_rules_check.json`.
- 해결: (risk-097, 2026-12-10) 새 `services/limits.py`의 `effective_limits(db, settings)`가 저장된 기준으로 좁힌 한도를 돌려주고(깨졌으면 안전 한도 + 로그), 규칙 점검·용어 예시·배우기가 이것을 쓴다. 모의투자·백테스트·전략 채점은 그대로. 세 성향마다 다섯 곳의 최대 비중이 같고 이미 넘은 종목은 "가까움"에 없다는 시험.
- 검증: verifier 9회차 통과 — 세 성향·7개 상태에서 최대 비중이 같음. 남은 곳 하나(용어 예시의 SPY)는 ISSUE-131.

### [ISSUE-112] "기준 안에서 더 넣을 수 있는 돈"만큼 사면 다른 기준을 넘고, 비중 맞추기와 엇갈리는 장부가 있다
- 현상(합성): (a) 주식 77%·코인 23%, 종목 상한 20%·코인 상한 30%에서 YYY(8%)에 "더 넣을 수 있는 돈 150"을 보이는데 150을 사면 코인 전체 33.0%로 기준을 넘음. 무작위 장부에서 코인 종목의 그 금액만큼 사면 코인 상한을 넘는 비율은 "조심스럽게" 2,035/3,237, "보통" 1,234/7,973. (b) 비중 맞추기는 AAA "늘리기"인데 사기 전 확인은 "주식 비중이 이미 목표를 넘어…"로 보류(2,948개 중 350개). (c) 자산군은 허용 범위 밖인데 종목별 차이가 작아 비중 맞추기는 모두 "그대로"(4,000 장부에서 40회). 심각도 (a) 중간~높음, (b)(c) 낮음~중간.
- 원인: `room_krw`가 종목 상한만 보고 코인 상한과 자산군 허용 범위를 함께 보지 않는다. 비중 맞추기의 허용 차이는 종목 단위, 진단은 자산군 단위다(verifier 확인).
- 근거: `strategy/coach.py:2744`, `frontend/src/lib/pretrade.ts:71-75`, `verify-L9\a_hand.txt`·`a_risk_better.txt`·`a_pretrade.txt`.
- 해결: (risk-097, 2026-12-10) `room_krw`는 종목 최대 비중·코인 전체 최대 비중·자산군 허용 범위 중 가장 작은 금액이고 어느 것인지 `room_limit`·`room_limit_ko`로 준다(손절 합산 한도는 기본 15% 대 8% 구조 때문에 넣지 않음, 이유 기록). 무작위 1,500 장부에서 room만큼 사도 새로 넘는 항목 0, 1% 더 사면 하나가 넘음. 비중 맞추기 메모 `REBALANCE_NOTHING_TO_REDUCE_KO`·`REBALANCE_WITHIN_CLASS_KO`로 (b)(c)를 말로 밝힘.
- 검증: verifier 9회차 — 더 넣을 수 있는 돈만큼 사도 비중 기준을 새로 넘지 않음(734번 중 0). 비중 맞추기와의 엇갈림은 ISSUE-126·132로 남음.

### [ISSUE-113] 처음 사는 자산군에서 목표에 가까워지는 매수를 "이 매수로 허용 범위를 벗어나요"라고 말한다
- 현상(합성, 기본 기준, 현금 미기록): (a) 주식만 100만원인 사람이 코인을 1만원 사면 "주식은 지금 100.0%, 사면 99.0%… 이 매수로 허용 범위를 벗어나요" 등 기준 넘음 2개. 25만원을 사면 두 줄 모두 기준 안. (b) 코인만 50만원인 사람이 주식을 5만원 사면 "기준에 가까워져요"와 "허용 범위를 벗어나요"가 함께 나옴. 심각도 중간.
- 원인: 사기 전 거리는 다시 맞추기 전 목표로, 산 뒤 거리는 다시 맞춘 목표로 재어 서로 다른 기준의 거리를 비교한다. 새 자산군의 사기 전 거리는 0으로 둔다(D-042 4 보완의 결과, verifier 확인).
- 근거: `strategy/coach.py:2946-2974`, `verify-L9\a_pretrade.txt` A6.
- 해결: (risk-097, 리드 결정, 2026-12-10) effect는 사기 전·산 뒤 거리를 같은 산 뒤 목표로 잰다. `status_before`는 오늘 기준 그대로. 다시 맞춰진 목표 때문에만 밖이 된 줄은 better이고 `status_from_buy`에서 빠지며 문장은 `PRETRADE_RETARGET_OUT_BETTER_KO`.
- 검증: verifier 9회차 통과 — 가까워지는 매수를 "벗어나요"라고 하지 않음. 목표를 지나친 경우의 문장은 ISSUE-130.

### [ISSUE-114] 손절선 아래 종목을 더 사는데 "손절선 손실 한도"는 "기준에 가까워져요"라고 한다
- 현상: (a) 나머지 종목만으로 이미 한도를 넘은 장부에서 손절선 아래 종목을 사면 그 줄이 over→over·better(seed 사본 NVDA 50만원). 같은 화면 위에는 "손절선 아래에서 더 사면 … 잃는 돈도 커져요". (b) 접기 밖 "가진 종목이 모두 손절선까지 내려가면 평가액의 5.2%를 잃게 돼요"와 홈의 같은 값은 손절선 아래 6종목을 뺀 값인데 그 자리에서는 말하지 않음. 심각도 중간.
- 원인: 세지 않은 매수 손실은 분자에서 빠지고 분모(평가액)만 커져 비율이 줄며, effect가 그 부분 합계로 정해진다(verifier 확인).
- 근거: `strategy/coach.py:3037-3065`, `verify-L9\a_risk_better.txt`, `pages390\pretrade_symbol_NVDA_amount_500000.open.txt`.
- 해결: (risk-097, 2026-12-10) 늘어나는 손실을 세지 못하면 손절 합산 effect = unknown(over 상태는 유지). 손절선 아래 종목을 뺀 합계 문장은 모두 "손절선 아래 N종목은 빼고"로 시작하고, 그 수를 규칙 점검·진단·사기 전 확인 응답의 `total_risk_left_out`으로 준다. 화면 문구는 app-fix9.
- 검증: verifier 9회차 부분 통과 — "가까워져요"는 사라짐. 묶음 위치는 ISSUE-128.

### [ISSUE-115] 옛 화면 이름 금지 시험이 서버 문장과 프론트 문자열을 거의 막지 못한다
- 현상(사본에 넣기): 옛 이름 14개는 강의·용어 카드에서 모두 걸리지만, `strategy/rules.py`에서는 14개 모두, `services/learn.py`와 사기 전 확인 손절 줄에서는 14개를 한 문장에 넣어도 통과. 프론트는 "총자산·투자금·내 규칙 점검"만 걸리고 나머지 12개 통과. 강의·용어 카드는 "%포인트"를 막지 않음. 심각도 중간(같은 실수가 세 번 재발한 자리).
- 원인: `OLD_SCREEN_NAMES`가 강의·용어 카드 시험에만 쓰이고, `lib/sourceWords.test.ts`는 세 낱말만, `test_coach_api.py:2081`은 일부 문장만 본다(verifier 확인).
- 근거: `verify-L9\c_inject_backend.log`·`c_inject2.txt`·`c_inject_frontend.txt`.
- 해결: (eval-fix6, 2026-12-10) 옛 이름 17개를 `frontend/src/lib/oldScreenWords.json` 한 곳에(옛 이름 → 지금 이름; Docker 빌드가 `frontend/`만 복사하므로 여기에 둠, 시험만 읽음). `tests/old_words.py`·`test_old_words.py`가 `backend/app`의 모든 문자열 상수를 ast로, `sourceWords.test.ts`가 `src` 전체를(JSX 줄바꿈으로 나뉜 이름 포함) 같은 목록으로 막는다. "%포인트" 예외는 강의 3편만(이유 기재, 낡은 예외는 실패). 한계: 변수나 join으로 나눠 만든 이름은 못 잡음.
- 검증: 작성자 확인 — 실제 소스 다섯 자리에 낱말 17개를 여러 모양으로 넣어 모두 걸림, 지금 문장에서 걸린 것 0, 시험 네 파일 1055 passed. verifier 9회차 통과 — 목록 18개를 서버·프론트에 실제로 넣어 흔한 모양은 모두 잡힘. 남은 모양은 ISSUE-133.

### [ISSUE-116] 화면 점검이 title·aria-label 속 회사 이름을 공급자 이름으로 센다 (102 남은 곳)
- 현상: `<a title="CLOUDFLARE INC">`와 `<input aria-label="Cloudflare Inc 가져오기">`가 각각 1건으로 실패. 실제 자리는 `GuruOverlap.tsx:63`과 `Import.tsx:610,626-651`. 지금 화면에서는 실패 0건. 심각도 낮음~중간.
- 원인: 표시가 안쪽 span에만 있고, 점검은 표시된 요소와 그 안쪽의 속성만 뺀다(verifier 확인, `screen-check.mjs:471-476`).
- 근거: `verify-L9\sc_d102.txt`.
- 해결: (app-fix9, 2026-12-10) 속성만 빼는 표시 `data-external-attr="title|aria-label|alt"`를 `screen-check.mjs`에 넣고 `GuruOverlap` 칩, `Import` 확인 행·사진, `CongressTrades` "원문" 링크에 달았다(요소 전체를 빼면 우리 글자까지 점검에서 빠지므로).
- 검증: 관문 `-Screens` 통과. verifier 9회차 통과 — 정적 화면 7개에서 표시한 속성만 빠지고 나머지는 계속 셈.

### [ISSUE-117] 기준을 고르지 않은 사람에게 용어 카드가 "내 기준의", 홈이 "적어 둔"이라고 쓴다
- 현상(기준 저장 전, seed 사본): "한 종목 최대 비중" 용어 카드의 내 예시 "내 기준의 한 종목 최대 비중은 20%예요", 홈 확인 목록 "적어 둔 견딜 수 있는 하락 20%보다 커요". 심각도 낮음~중간.
- 원인: `services/glossary.py:50`의 `CAP_KO`와 `strategy/coach.py:2096`이 저장 여부를 보지 않는다(verifier 확인).
- 근거: `verify-L9\pages390_default\home.open.txt:108` 외.
- 해결: (risk-097, 2026-12-10) 용어 예시 "지금 점검 기준의 한 종목 최대 비중은 N%예요", 진단 "견딜 수 있는 하락 기준 N%보다 커요"(저장 여부와 무관한 중립 문장). 같이 바꾼 서버 옛말: "벤치마크"→"비교 대상", "코인 합산 상한"→"코인 전체 최대 비중", "1회 주문 상한"→"한 번에 살 수 있는 최대 금액".
- 검증: verifier 9회차 통과 — 기준을 고르지 않은 상태의 화면 11개에서 "내 기준은·내가 정한" 0건.

### [ISSUE-118] 쉬운 화면에 남은 작은 어긋남 (100 남은 곳)
- 현상: (a) 홈 "고점에서 내려옴" 종목의 숫자가 "60일 평균 가격". (b) 종목 화면 "추가 매수 2번 했어요" 아래 "추가 매수 1번 모두 했어요". (c) 종목 화면 손절선 설명·원화 손절선 등 12px. (d) 사기 전 확인 접기 안 "상한 10%" 옆 "최대 10%", `/review` "벤치마크". (e) 강의 3편(diversification_basics·position_sizing·rebalancing_bands)의 "%포인트". (f) 홈 "지금까지 손익" 용어 카드의 "자세히 배우기"가 배당락일 강의로 감. 심각도 낮음.
- 원인: 화면별 문구 점검에서 빠짐. (a)는 `lib/home.ts:218-230`(verifier 확인).
- 근거: `verify-L9\pages390\*`·`msft_triggers.txt`·`bc_words.txt`.
- 해결: (a)~(d) app-fix9, 2026-12-10: 홈 펼친 줄은 걸린 조건마다 한 줄(고점은 서버 문장 그대로), 추가 매수는 "지금까지 2번 더 샀어요"와 "기준에 정한 1번을 다 채웠어요"로 구분(서버의 실제 횟수와 기준 횟수를 같은 말로 적은 화면 문제), 정보 글자 12px 이하를 13px로 하고 `lib/textSize.test.ts`로 고정(차트 축·안쪽 표시 11px는 예외), "상한"→"최대"·"벤치마크"→"비교 대상". 남은 서버 문장("벤치마크"·"상한")은 risk-097, (e)(f) 강의·용어는 콘텐츠 담당.
- 검증: 작성자 확인 — vitest 896 passed, tsc·oxlint·build 0. verifier 9회차 통과 — 5개 화면(390px)에서 13px 미만 글자는 ▲▼ 기호뿐. 시험이 못 보는 모양은 ISSUE-133.

### [ISSUE-119] ISSUES.md 절 구조 검사가 모양이 틀린 머리와 스테이지 내용을 보지 않는다
- 현상(스크래치 저장소): 통과한 것 — 대괄호 없는 머리, `##` 머리, 빈칸 두 개, 다른 하이픈(U+2011), UTF-16으로 다시 쓴 파일, BOM 바로 뒤 첫 절, 깨진 절을 스테이지한 뒤 작업 트리만 고친 경우, 빈 파일. 심각도 낮음.
- 원인: `_ISSUE_HEAD`에 맞지 않는 머리는 절로 세지 않고, 작업 트리 파일만 UTF-8로 읽으며, 절이 0개여도 통과한다(verifier 확인).
- 근거: `precommit_scan.py:235-286,318-322`, `verify-L9\neg_scan9.txt` I8~I14·I18.
- 해결: (eval-fix6, 2026-12-10) 모양이 틀린 머리를 줄 번호와 함께 실패로, BOM·UTF-16도 풀어서 검사, 절 0개와 파일 삭제는 실패, 스테이지된 내용도 검사. 039·040 예외는 "원인 두 줄"만 허용하도록 좁힘.
- 검증: 작성자 확인 — verifier 사본의 I1~I18 모두 기대대로, 지금 파일 위반 0. verifier 9회차 통과 — 지난번 빠져나간 반례 8개를 모두 잡고 올바른 절은 통과(남은 모양은 ISSUE-133).

### [ISSUE-120] 기업 재무의 매출이 모든 기간에서 비고 영업이익률도 사라졌다
- 현상(리드가 390px 실제 화면에서 발견, 2026-12-10): 종목 화면 재무 표의 매출 칸이 해마다 "–", 영업이익률 "–"(영업이익·순이익은 나옴). 화면 점검은 "–"를 문제로 세지 않아 0건이었다. 심각도 높음(보유 주식 전부에 해당).
- 원인: Yahoo 손익계산서에서 "Total Revenue" 행이 없어지고 "Operating Revenue"만 온다. `yfinance_provider.py:74`의 `_ROW_REVENUE`는 "Total Revenue" 하나만 읽는다.
- 근거: 2026-12-10 실제 응답(AAPL·MSFT·NVDA의 연간·분기 모두 "Operating Revenue"·"Cost Of Revenue"·"Reconciled Cost Of Revenue"만 있음). 회계연도 2025 값은 AAPL 416.2·MSFT 281.7(십억 달러). 같은 날 원본 응답에서 `TotalRevenue`·`DilutedEPS`·`BasicEPS`·평균 주식 수·`EBITDA`가 값 없이 옴(data-120).
- 해결: (data-120, 2026-12-10) "Total Revenue"가 없으면 "Operating Revenue"를 같은 응답의 대조(매출총이익+매출원가, 영업이익+총비용, 4개 분기 합 대 `info.totalRevenue`)가 할 수 있는 것 모두 0.1% 안일 때만 쓰고, 아니면 그 표의 매출을 비운다(은행·보험·리츠는 비움). 저장 JSON에 `payload_version`(2)을 넣어 옛 캐시는 다음 조회 때 한 번만 다시 받는다. 매출이 모두 비거나 EPS 행이 없으면 로그 경고.
- 검증: 작성자 확인 — 실제 응답 7종목 대조(AAPL·MSFT·TSLA·NVDA 0.000%), 관련 시험 476건. 리드가 8001을 다시 띄워 보유 주식 전부에서 연간 매출·영업이익률이 돌아온 것을 확인(개수만). verifier 9회차 통과 — 실제 응답 4종목 오차 0.0000%, 은행·보험·리츠는 비움, 옛 캐시는 동시 요청 24개에서도 종목당 1번만 다시 받음.

### [ISSUE-121] "내 기준" 요약의 손절선이 실제로 쓰는 기준의 절반만 말한다
- 현상(리드가 390px 실제 화면에서 발견, 2026-12-10): "지금 쓰는 숫자"의 손절선은 "평균단가보다 35% 아래"뿐이고 성향 카드도 평균단가 대비만 적는다. 실제 손절선은 평균단가 기준과 최근 고점 대비 기준 중 높은 쪽이라, 평균단가보다 21% 낮은 종목이 종목 화면·사기 전 확인에서 "이미 손절선 아래"로 나온다. 기준 화면만 보면 이유를 알 수 없다. 심각도 중간.
- 원인: ISSUE-101의 요약 4줄을 정할 때 손절선이 두 기준(`StopBasis`)이라는 것을 리드가 브리핑에 적지 않았다.
- 근거: 스크래치 `lead-look2\my-standard@390.png`·`pretrade-…@390.png`(실제 값이라 밖으로 옮기지 않음), `strategy/rules.py`의 `StopBasis`.
- 해결: (app-fix9·risk-097, 2026-12-10) "지금 쓰는 숫자"에 두 기준을 한 줄씩(코인 값이 다르면 괄호)과 "두 가격 중 높은 쪽이에요" 한 줄. 성향 카드와 사기 전 확인의 "이미 손절선 아래" 문장에도 고점 기준을 밝힌다(`PresetOut.trailing_drop_pct`·`crypto_trailing_drop_pct`).
- 검증: verifier 9회차 통과 — 화면의 두 기준 설명과 실제 손절선(높은 쪽)이 NVDA·BTC(seed) 손계산과 맞음.

### [ISSUE-122] EPS·PER이 손익계산서 계산값이 아니라 Yahoo 대체값이 됐다
- 현상(data-120, 2026-12-10): 손익계산서에 "Diluted EPS" 행이 없어 조사한 7종목 모두 EPS·PER이 `trailingEps`·`trailingPE` 대체값이다. ISSUE-058에서 이 값이 주가를 따라 2~4% 움직인 적이 있다. 화면에는 대체값이라는 표시가 없다. 심각도 낮음~중간.
- 원인: Yahoo가 EPS·평균 주식 수 행을 값 없이 보냄(원본 응답에서 확인).
- 근거: 스크래치 `data-120\`의 응답 저장본.
- 해결: (data-120, 2026-12-10) 계산할 방법이 없어 값은 공급처 값 그대로 두고, 출처를 payload(`eps_source`, `payload_version` 3)에 저장해 notes 코드 `eps_from_provider`로 알린다. 매출을 한 기간도 확인하지 못하면 `revenue_not_confirmed`. 화면 문구는 app-fix9(`lib/fundamentals.ts`), 모르는 코드가 와도 그대로 그려짐.
- 검증: 작성자 확인 — 저장한 실제 응답 7종목의 notes가 조건대로, 관련 시험 497건. verifier 9회차 통과 — 안내 코드 조건이 맞음. 새 분기 직후의 기간 섞임은 ISSUE-129.

### [ISSUE-123] 현금을 적으면 홈은 "최대 비중 넘음", 사기 전 확인은 "더 넣을 수 있는 돈"이라고 한다
- 현상(eval-097 손계산, 2026-12-10, 합성, 최대 비중 20%): AAA 25만 / 보유 100만 + 현금 50만에서 규칙 점검(홈·배우기 주간 항목의 출처)은 25.0% 넘음, 사기 전 확인은 16.7% 기준 안에 "5만원 더". 또 "가까움"이 규칙 점검은 최대까지 2%p 이내, 사기 전 확인은 최대의 90% 초과라 "조심스럽게"(10%)에서 8.5%인 종목이 홈에서만 가까움. 현금을 적지 않으면 넘음 판정은 같다. 심각도 중간~높음.
- 원인: `services/rules.py`의 종목 비중 분모는 현금 제외, 코치·사기 전 확인·배우기 습관은 현금 포함이다. "가까움" 문턱도 두 곳에 따로 있다(eval-097 확인).
- 근거: 스크래치 `eval110\denominator.py`.
- 해결: (risk-097, 2026-12-10) 새 `strategy/caps.py`에 비중 계산(`holding_shares`)·가까움 문턱(`NEAR_LIMIT` 0.9)·판정(`limit_status`)을 모아 규칙 점검·코치·사기 전 확인·배우기(습관·주간)·과거 폭락이 함께 쓴다. 규칙 점검도 적은 현금을 분모에 넣고(깨졌으면 현금 없이, 500 없음), 주간 항목은 규칙 점검의 `cap_status`만 읽는다. 현금을 적은 사람에게는 문장이 "현금까지 넣은 전체의 N%"로 분모를 밝힌다. 남은 것(낮음): 종목별 손절 시 손실·손절 합산은 현금 제외 기준인데 문장은 "전체의 N%"라고만 한다 — 다음 작업.
- 검증: 작성자 확인 — 무작위 장부 400개(세 성향 × 현금 세 가지, 경계 포함)에서 네 곳의 판정이 같고, 넘은 종목에 더 넣을 수 있는 돈이 나오지 않음. verifier 9회차 통과 — 홈·종목 화면·사기 전 확인·배우기의 판정과 가까움이 같음. "추가 매수 보류" 줄은 ISSUE-127.

### [ISSUE-124] "투자한 돈"이 넣은 돈과 지금 가치 두 뜻으로 읽힌다
- 현상(리드, 2026-12-10): ISSUE-109를 고치며 "투자한 돈 안에서"가 서버 문장 8곳·강의·용어 카드·화면에 새로 들어갔다. 뜻은 "가진 종목의 지금 가치(현금 제외)"인데 "투자원금(넣은 돈)"으로도 읽힌다. 두 뜻이라 없앤 "투자금"(ISSUE-106)과 같은 문제. 심각도 낮음~중간.
- 원인: 리드가 브리핑에 "투자한 돈 안에서"라고 적었고 팀원들이 그대로 화면 문장에 썼다.
- 근거: `strategy/coach.py:131,137,141,145,157,207,2365`, `strategy/skills.py:113,115`, `learn/content/rebalancing_bands.py:84,99`, `learn/glossary.py:1195`, `frontend/src/lib/coach.ts:94`, `lib/analysis.ts:124,155`.
- 해결: (2026-12-10) 서버(risk-097)·강의와 용어 카드(quant-105)·화면(app-fix9)에서 모두 "가진 종목 안에서" / "가진 종목의 지금 가치"로 바꾸고, `oldScreenWords.json`에 넣어 양쪽 시험이 막는다.
- 검증: 리드가 backend/app·frontend/src 전체를 다시 찾아 금지 목록 말고는 0건. verifier 9회차 통과 — 그려진 화면 글 154개에서 0건, 시험이 다시 들어오는 것을 막음.

### [ISSUE-125] 이번 묶음(109~124) 뒤에 남은 작은 어긋남
- 현상(2026-12-10): (a) 손절 시 손실·손절 합산 문장의 "전체의 N%"는 현금을 뺀 기준인데 비중 문장의 "전체"(현금 포함)와 같은 말을 쓴다. 사기 전 확인의 "사면 AAA 비중이 전체의 N%가 돼요"와 홈의 자산군 목표 문장도 분모를 밝히지 않는다(현금을 적은 사람만 해당). (b) 같은 손절선 기준을 사기 전 확인은 "최근 고점 기준", 규칙 점검은 "고점 기준"이라 부른다. (c) "내 기준" 성향 카드가 같은 숫자를 문장과 표로 두 번 말해 카드가 길다(고점 기준을 더하며 줄이 늘어남). (d) 용어 예시 "가장 큰 종목 {symbol}이"의 조사가 고정. 심각도 낮음.
- 원인: 판정을 먼저 맞추고 문구 정리를 뒤로 미룸(리드 결정, 커밋을 막을 정도는 아님).
- 근거: `strategy/rules.py`·`strategy/coach.py`의 손절 문장, `coach.STOP_BASIS_NAMES_KO`·`rules.STOP_BASIS_LABELS_KO`, 스크래치 `lead-look3\my-standard@390.png`, `services/glossary.py:50`.
- 해결: (risk-097, 2026-12-11) 서버 문장 (a)(b)(d): 현금을 적은 사람의 손절 손실은 "현금을 뺀 가진 종목의 N%", 손절선 기준 이름은 모두 "최근 고점 기준", 용어 예시는 "가장 큰 종목은 AAA, …"로 조사가 종목 이름에 붙지 않게 했다. 화면 쪽 (a)와 (c)는 app-fix9 진행 중.
- 검증: 작성자 확인 — 담당 시험 통과. verifier 확인 대기.

### [ISSUE-126] 비중 맞추기를 모두 따라도 최대 비중·코인 전체 최대 비중을 넘긴 채 끝난다
- 현상(verifier 9회차, 2026-12-11, seed 장부, "조심스럽게", 현금 없음): 홈은 "MSFT 13.3% · 최대 10%"로 기준 넘음인데 비중 맞추기는 "MSFT 그대로 · 지금 비중 13.3% · 기준대로면 10.0% · 최대 비중에 맞춤"이다. 코인 합은 모두 맞춘 뒤에도 16.3%로 최대 10%를 넘는다. "보통"에서도 VOO 20.4%(최대 20%)가 넘음인데 할 일이 하나도 없다. 안내 "최대 비중 때문에 전체의 46.6%는 현금으로 남습니다"도 같은 화면의 남는 돈(약 39%)과 다르다. 심각도 중간~높음.
- 원인: 허용 오차 5를 종목마다 똑같이 적용해, 최대 비중을 5보다 적게 넘은 종목과 여러 종목에 나뉜 코인 초과분은 주문이 되지 않는다. 남은 넘침을 알리는 안내가 없고, 현금으로 남는다는 문장은 주문이 아니라 목표 비중으로 계산한다.
- 근거: `verify-L10\c9_table.txt`, `a9_after.txt`(무작위 장부 3,000개, 모든 주문을 따른 뒤 한 종목 최대 비중을 아직 넘는 장부: 조심 1,670/3,000·보통 1,569/2,744·과감 2,120/2,765, 코인은 조심 1,508/1,889), `strategy/coach.py`의 `rebalance_plan`.
- 해결: (risk-097, 2026-12-11) 최대 비중은 목표가 아니라 한도이므로 `coach.rebalance_plan`이 넘은 만큼은 허용 오차 없이 한도까지 줄이고, 코인 합이 넘으면 목표보다 많은 코인들이 차이에 비례해 나눠 줄인다. 모의투자가 쓰는 `risk.py`는 그대로다. 현금으로 남는 몫은 주문을 따른 뒤의 장부에서 계산하고(`rebalance_notes`), 현금을 적지 않은 사람에게는 적지 않으면 어느 종목이 계속 많다고 나오는지 알린다. 한도가 목표보다 먼저라 자산군이 아직 밖에 남으면 이유를 적는다. 주문 줄에 `note_ko`.
- 검증: 작성자 확인 — 무작위 장부 3,000개씩 여섯 묶음에서 주문을 모두 따른 뒤 한 종목·코인 최대 비중을 넘는 장부 0, 밖인데 안내가 없는 장부 0. eval-097 손계산 진행 중, verifier 확인 대기.

### [ISSUE-127] 최대 비중 안인 종목에 "추가 매수 보류: 한 종목 최대 비중"이 뜨고, 사기 전 확인은 더 넣을 돈을 준다
- 현상(verifier 9회차, 2026-12-11, seed 장부, "조심스럽게", 현금 2,000만원): MSFT 종목 화면은 "현금까지 넣은 전체의 8.6%예요. 최대 비중은 10%예요" 아래 "추가 매수 보류: 한 종목 최대 비중"이고, 사기 전 확인은 "더 넣을 수 있는 돈: 770,715원"이다. "보통"의 AAPL 19.3%도 같다. 심각도 중간.
- 원인: 규칙 점검은 지금 비중에 주문 한 번의 최대치(5%)를 더한 값이 최대 비중을 넘는지 본다. 최대 비중이 10%면 5%를 넘는 종목은 모두 보류가 된다.
- 근거: `strategy/rules.py:620` `blocked_reasons`, `frontend/src/lib/rules.ts:249`, `verify-L10\c9_table.txt`.
- 해결: (risk-097, 2026-12-11) 비중 때문에 보류하는 것은 이미 최대 비중에 닿았거나 넘었을 때만이고, 장부가 있을 때 남은 자리가 주문 한 번보다 작으면 금액만 그만큼 줄인다.
- 검증: 작성자 확인 — seed 장부의 세 기준에서 잘못된 보류가 모두 사라짐. verifier 확인 대기.

### [ISSUE-128] 세지 않은 손절 합산 줄이 "이 매수로 더 멀어지지는 않는 것" 묶음에 들어간다 (114 남은 곳)
- 현상(verifier 9회차, 2026-12-11, seed 장부, "조심스럽게", NVDA 30만원): 손절선 손실 한도 줄은 "이 매수로 늘어나는 손실을 따로 세지 않았어요"인데 "이미 기준 밖이던 것" 묶음에 들어가고, 묶음 설명은 "이 매수로 더 멀어지지는 않는 것이에요"이다. 심각도 낮음~중간.
- 원인: `coach.pretrade_check`가 `effect != "worse"`이면 이미 밖으로 세어 `unknown`도 들어간다.
- 근거: `verify-L10\pages\careful-none\pretrade_symbol_NVDA_amount_300000.open.txt`, `frontend/src/lib/pretrade.ts:244`.
- 해결: (risk-097, 2026-12-11) `effect == "unknown"`은 `already_outside`에 세지 않는다. 화면의 묶음(`groupChecks`)은 이 줄을 "확인하지 못한 것"에 넣는다(app-fix9가 시험으로 고정 예정).
- 검증: 작성자 확인 — 담당 시험 통과. verifier 확인 대기.

### [ISSUE-129] 새 분기가 발표된 직후 EPS·PER과 PSR·이익률의 "최근 12개월"이 서로 다른 기간이다
- 현상(verifier 9회차, 2026-12-11, 실제 응답 NVDA): 분기 표의 최신은 2026-07-31인데 공급처의 EPS 9.52·PER 13.95는 2026-10-25까지의 12개월이다. PSR 10.59(공급처 8.86)·순이익률·성장률은 한 분기 전 기준이고 화면은 모두 "최근 12개월"이라 부른다. 심각도 낮음~중간.
- 원인: Yahoo의 요약 값이 손익계산서보다 먼저 바뀐다. EPS만 공급처 값으로 대체해(ISSUE-122) 두 기간이 섞인다.
- 근거: `verify-L10\d9_fund.txt`. 4개 분기 매출 합이 공급처 매출보다 16.3% 작다.
- 해결: (data-120, 2026-12-11) 공급처 `mostRecentQuarter`가 분기 표 최신 열보다 새 분기이고 같은 응답에 어긋나는 값이 없으면 `provider_quarter_end`에 남기고 notes에 `eps_newer_period`를 낸다. 믿을 수 없으면 비운다. 숫자는 바꾸지 않음. `payload_version` 4. 화면 문구는 app-fix9 예정. 이익 성장률·ROE도 공급처 기간이라 화면이 같은 날짜로 함께 밝힌다.
- 검증: 작성자 확인 — 실제 응답 7종목 중 NVDA에만 코드가 나옴, 관련 시험 613건. verifier 확인 대기.

### [ISSUE-130] 처음 사는 자산군의 매수가 목표를 지나쳐도 "아직 허용 범위 밖이지만 가까워져요"라고 한다 (113 남은 곳)
- 현상(verifier 9회차, 2026-12-11, 합성, 주식만 보유, 기본 기준): ETH를 사면 "코인은 지금 0.0%, 사면 28.6%로 목표 20.0%보다 많아요 … 아직 허용 범위 밖이지만, 이 매수로 그 목표에 가까워져요". 0%에서 목표를 지나 위로 벗어난 것이다. 심각도 낮음~중간.
- 원인: 다시 맞춘 목표까지의 거리만 비교해 목표의 어느 쪽에 있는지를 보지 않는다.
- 근거: `verify-L10\a9_api_21.txt`(16건), `strategy/coach.py:312`.
- 해결: (risk-097, 2026-12-11) 산 뒤 목표의 반대쪽 허용 범위 밖으로 나가면 거리가 줄어도 나빠짐(worse)이고 "이 매수로 목표를 지나쳐 허용 범위를 벗어나요"라고 적는다.
- 검증: 작성자 확인 — 무작위 260장부에서 지나쳤는데 "가까워져요" 16 → 0. verifier 확인 대기.

### [ISSUE-131] 용어 카드 예시가 지수 ETF(SPY)에도 한 종목 최대 비중 20%를 말한다 (111 남은 곳)
- 현상(verifier 9회차, 2026-12-11, 합성 장부): 가장 큰 종목이 SPY면 용어 예시는 "전체의 48%예요. 지금 점검 기준의 한 종목 최대 비중은 20%예요"이고, 규칙 점검·사기 전 확인은 지수 ETF 최대 80%로 기준 안이라고 한다. 심각도 낮음~중간.
- 원인: `services/glossary.py:167`이 종목과 상관없이 `max_position_weight`를 쓴다.
- 근거: `verify-L10\a9_api_21.txt`(36건).
- 해결: (risk-097, 2026-12-11) 용어 예시가 `limits.symbol_cap(종목)`을 쓰고 지수 ETF면 "지수 ETF 최대 비중"이라고 적는다. 같은 문제가 있던 배우기 "한 번에 크게 걸기"도 종목별 최대 비중으로 센다.
- 검증: 작성자 확인 — 260장부에서 잘못 말하는 예시 36 → 0. verifier 확인 대기.

### [ISSUE-132] 비중 맞추기와 사기 전 확인이 엇갈리는 드문 장부가 남아 있다 (112 남은 곳)
- 현상(verifier 9회차, 2026-12-11, 합성): (a) 비중 맞추기 "늘리기" 107줄 중 16줄은 사기 전 확인에서 "이미 손절선 아래라 계산하지 않아요"인 종목인데 안내가 없다. (b) 현금 목표가 양수이고 현금이 이미 목표보다 적은데 "더 넣을 수 있는 돈"이 나온다(17,220번 중 386번). (c) 주문 한 번의 최대치 5% 때문에 사는 쪽만 잘려, 맞춘 뒤 자산군이 허용 범위를 벗어난다(12,000개 중 122개). 심각도 낮음.
- 원인: 비중 맞추기는 손절선을 보지 않고, 더 넣을 수 있는 돈은 이미 밖인 현금 줄을 보지 않는다.
- 근거: `verify-L10\a9_api_21.txt`, `a9_engine.txt`.
- 해결: (risk-097, 2026-12-11) (a) 손절선 아래 종목의 늘리기 줄에 안내(`note_ko`). (b) 현금이 이미 목표 범위 아래면 `room_withheld = "cash_under"`로 금액을 내지 않는다. (c) 주문 한 번의 최대 금액 때문에 자산군이 밖에 남으면 "다음에 이어서 맞추면 돼요"라고 적는다. 남은 것(낮음): 이미 밖인 다른 자산군을 더 밀어내는 매수에도 더 넣을 수 있는 돈이 나온다.
- 검증: 작성자 확인 — 담당 시험 통과. verifier 확인 대기.

### [ISSUE-133] 문구·글자 크기·이슈 구조 시험이 보지 못하는 모양 (115·118·119 남은 곳)
- 현상(verifier 9회차, 2026-12-11, 커밋 사본에 넣어 확인): 옛 낱말은 파이썬 `"".join([...])`, 프론트 `'총' + '자산'`, 낱말 중간의 태그, 문자열 안 ` // ` 뒤에서 통과한다. 작은 글자는 `text-[0.75rem]`·`style={{fontSize: 12}}`·`.ts` 파일의 class가 통과한다. 이슈 구조는 `### 이슈 3` 머리와 내용이 빈 "- 검증:"이 통과한다. 지금 실제로 쓰인 곳은 없다. 심각도 낮음.
- 원인: 소스 글자를 모양으로 찾는 검사의 한계.
- 근거: `verify-L10\e9_inject2.log`·`neg_scan10.log`, `lib/textSize.test.ts`(tsx만 읽음).
- 해결: (eval-fix6, 2026-12-11) `screen-check.mjs`가 그려진 글자·속성에서 옛 낱말과 13px 미만 글자를 세고(예외는 소스 시험과 같은 목록), 다 뜨지 않은 화면은 한 번 더 열어 그래도 안 뜨면 실패한다(기본 대기 15초 → 30초, 늦게 뜬 화면은 이름을 찍음). `precommit_scan.py`는 모양이 다른 이슈 머리와 내용이 빈 줄을 실패로 본다. 남은 한계: canvas 글자, CSS로 넣은 글자, 눌러야 생기는 화면, 첫 편 말고 다른 강의 화면(백엔드 시험이 봄).
- 검증: 작성자 확인 — 정적 페이지에서 옛 낱말 16가지·작은 글자 12가지를 모두 잡고 올바른 페이지는 통과, 실제 앱 75회 0건, `test_precommit_scan.py` 180 passed. verifier 확인 대기.

### [ISSUE-134] 공급처 EPS가 실적 발표 없이 하루 사이에 3~5% 움직인다 (122 남은 곳)
- 현상(data-120, 2026-12-11): 분기 표 날짜는 그대로인데 `trailingEps`가 AAPL 8.93 → 8.66, MSFT 19.13 → 18.4, NVDA 9.52 → 9.0으로 바뀌었다. PER은 거의 그대로다(AAPL 39.45 → 39.43). 화면은 이 EPS를 "최근 12개월 주당 순이익"으로 보인다. 심각도 중간.
- 원인: `trailingPE`는 약 2거래일 전 종가 ÷ 공시 희석 EPS이고, `trailingEps`는 오늘 주가 ÷ 그 오래된 PER이다. 그래서 새 실적이 없어도 주가를 따라 움직인다.
- 근거: PER × 공시 EPS가 과거 종가와 맞는다(AAPL 39.4261 × 8.98 = 354.05 = 12-08 종가, NVDA·JPM도 0.03% 안, MSFT 0.2%). 실제 응답 두 번(전날·당일)의 비교, ISSUE-058·122의 같은 관찰.
- 해결: (data-120, 2026-12-11) EPS = 최근 4개 분기 보통주 순이익 ÷ 평균 기본 주식 수(같은 응답의 `totalRevenue ÷ revenuePerShare`), PER = 주가 ÷ 이 EPS. 주식 수·순이익·`trailingEps`·주당 매출 검산 중 하나라도 어긋나면 둘 다 비우고 notes `eps_not_confirmed`로 이유를 알린다(TSLA·BRK-B. ADR은 통화 불일치 코드). 계산한 값에는 `eps_from_net_income`. `payload_version` 6. 공급처가 주식 수를 주지 않으면 이유 없이 비어 있다. 남은 한계: 희석을 세지 않아 공시 희석 EPS보다 보통 0.5% 안쪽으로 높고, 드물게 더 벌어진다. 화면 문구는 app-fix9 예정.
- 검증: 작성자 확인 — 공시 희석 EPS와의 차이 AAPL +0.39%·MSFT +0.28%·NVDA +0.34%·JPM +0.06%·O −0.38%(전에는 −1.4~−4.4%), 저장한 사흘 응답에서 값이 그대로. verifier 확인 대기.

### [ISSUE-135] 종목 화면의 뉴스가 열 때마다 13초 넘게 걸린다
- 현상(eval-fix6, 2026-12-11, 실제 앱): `/api/news` 요청을 따로 두 번 재도 모두 13초가 넘는다. 화면 점검이 15초 안에 다 뜨지 않은 화면으로 잡았다. 심각도 낮음~중간(뉴스 칸만 늦고 나머지는 먼저 나옴).
- 원인: GDELT가 요청을 12초 붙잡은 뒤 429를 주거나 19초 만에 답하는데, 화면 요청이 그 답을 기다렸고 실패를 기억하지 않아 열 때마다 되풀이했다.
- 근거: 빈 스크래치 DB의 실측(첫 방문 13.21초, 두 번째 19.42초, 회사 이름 조회는 0.8초), `backend/app/services/news.py`의 `_fetch_gdelt`, 스크래치 `eval-133\`.
- 해결: (data-120, 2026-12-11) 저장된 뉴스를 바로 돌려주고 새로 받는 일은 배경에서 한다. 보여 줄 것이 없을 때만 최대 5초 기다린다. 실패한 종목은 1시간, 출처 장애면 모든 종목이 10분 동안 그 출처에 묻지 않고, 출처마다 한 번에 하나씩만 받는다. 실패 기억은 프로세스 메모리에 있다. 응답의 `refreshing`이 참이면 화면이 잠시 뒤 다시 묻는다. GDELT tone만 받고 volume이 막히면 tone은 저장하고, 예측 피처는 둘 다 있는 날만 쓴다(없는 volume을 0으로 읽지 않게). 남은 한계: GDELT가 계속 막으면 화면만 빨라지고 새 데이터는 들어오지 않는다.
- 검증: 작성자 확인 — 첫 방문 5.01초, 두 번째 0.01초, 관련 시험 800건. 저장된 뉴스가 있는 경우는 시험으로만 확인했다. verifier 확인 대기.

### [ISSUE-136] 비중 맞추기를 따르고 남은 돈을 현금에 적으면 다시 줄이라고 한다 (126 남은 곳)
- 현상(eval-097, 2026-12-11, 합성, 기본 기준, AAA 80만·코인 XXX 20만): 1회 AAA −60만, 2회 XXX −12만, 3회 XXX −2만 4천. 처음에 목표에 맞던 코인이 계속 줄어든다. 무작위 장부에서 두 번째에도 주문이 나온 장부는 조심 1,284/1,998·보통 1,131/1,982·과감 474/1,975. 또 주문 때문에 새로 허용 범위 밖으로 나간 자산군을 안내가 말하지 않는다(현금 목표 없음 208/208). 심각도 중간.
- 원인: 현금 목표가 없으면 목표의 분모가 가진 종목이라, 최대 비중 때문에 한쪽을 줄이면 다른 쪽 목표 금액도 줄어든다. 자산군 안내는 다른 안내가 하나라도 있으면 나오지 않는다(`if outside and not out`).
- 근거: 스크래치 `eval-r10\again.py`·`explore.py`, `strategy/coach.py`의 `rebalance_plan`·`rebalance_notes`.
- 해결(risk-097, 2026-12-15): 현금 목표가 없으면 최대 비중 초과분을 먼저 줄이고, 남는 종목을 기준으로 목표를 다시 계산해 살 것이 없을 때까지 되풀이한다. 목표 때문에 줄이는 금액은 실제로 늘리는 금액까지만이다. 밖에 남은 자산군은 항상 이름과 이유를 적고, 안내는 겹치는 줄을 합쳤다. 현금 목표가 있는 경우는 예전 방식 그대로다.
- 검증: risk-097 측정(무작위 2,000장부, 1회 최대 금액에 걸리지 않은 것): 두 번째 주문이 나온 장부 조심 1,284·보통 1,133·과감 525 → 모두 0, 되돌리는 주문 0, 최대 비중을 넘긴 장부 0. 손계산(eval-097, 2026-12-15): 주문 금액은 모두 일치, 남은 것은 138. verifier 10회차(2026-12-21) 통과: 손계산 8장부 주문·문장 일치, 무작위 11,000장부에서 현금을 적은 장부와 현금 목표 없는 장부의 두 번째 목록은 1회 최대에 걸린 매수 이어짐 말고 0(허용 오차 0의 수백 원 찌꺼기 2건은 ISSUE-140), 한도 초과·되돌림 0.

### [ISSUE-137] 코인 전체가 최대 비중을 넘었는데 종목 화면은 추가 매수를 보류하지 않는다 (127 남은 곳)
- 현상(eval-097, 2026-12-11, 합성, 코인 합 35%·최대 30%, XXX 18%): 규칙 점검은 보류 이유가 없고 사기 전 확인은 더 넣을 수 있는 돈을 주지 않는다. 심각도 낮음~중간.
- 원인: `rules.blocked_reasons`가 한 종목 최대 비중만 보고 코인 전체 최대 비중은 보지 않는다.
- 근거: 스크래치 `eval-r10\again.py`.
- 해결(risk-097, 2026-12-15): 코인 합이 코인 전체 최대 비중에 닿거나 넘으면 보류 이유 `max_crypto_weight`("코인 전체 최대 비중")를 낸다. 한도는 `services/limits.crypto_cap_pct`가 저장한 기준에서 읽고, 모의투자가 쓰는 `risk.py`는 그대로다.
- 검증: risk-097 시험(`test_rules.py`·`test_coach_api.py`) 통과, 손계산(eval-097, 코인 합 299,999는 보류 없음·300,000부터 보류) 통과. verifier 10회차(2026-12-21) 통과: 같은 장부 API 262장부에서 코인 합 ≥ 코인 전체 최대 비중일 때만 `max_crypto_weight`, 기준 안인데 보류 0, `risk.py` 변경 없음. 다만 추가 매수 금액 줄이기는 API에 닿지 않음(ISSUE-141).

### [ISSUE-138] 비중 맞추기 안내의 이유가 틀리고, 현금 목표가 있으면 방금 한 일을 되돌리라고 한다 (136·137 남은 곳)
- 현상(eval-097, 2026-12-15, 합성): (a) 같은 자산군에 자리가 남은 종목이 있는데도 "최대 비중까지만 담을 수 있어서"라고 한다(이 이유가 나온 장부의 55~75%). (b) 코인 합의 남은 자리가 1만 원인데 규칙 점검은 추가 매수 5만 원을 낸다. (c) 직접 적은 종목 목표보다 많이 남아도 안내가 없다. (d) 현금 목표가 있고 현금을 적은 장부에서 첫 번째에 줄인 종목을 두 번째에 늘리라고 한다(5,935개 중 19개, 처음 현금 0원이면 51/5,985). 심각도 중간.
- 원인: (a) `_outside_ko`가 한 종목만 한도에 닿아도 그 이유를 고른다. (b) `blocked_reasons`가 금액을 한 종목 자리로만 줄인다. (c) 살 것이 없으면 한도까지만 줄이는 규칙인데 남는 종목을 말하지 않는다. (d) 136의 "남는 종목으로 다시 계산"이 현금 목표가 없는 경로에만 있다.
- 근거: `tests/test_coach_math.py`의 strict xfail 2개, 스크래치 `eval-r10\second.py`·`words.py`.
- 해결(risk-097, 2026-12-15): (a) 이유를 여섯 가지로 나누고 "최대 비중까지만"은 그 자산군에 자리가 남은 종목이 하나도 없을 때만 쓴다(`_outside_why`). (b) 규칙 점검의 추가 매수 금액은 종목 자리와 코인 전체 자리 중 작은 값이다. (c) 직접 적은 목표보다 많게 남는 종목을 이름과 이유로 한 줄 적는다(`_own_target_ko`). (d) 두 경로를 `_settle` 하나로 합쳐 멈춘 장부와의 차이만 주문으로 낸다. 현금 목표까지 모자란 만큼만 더 팔고, 살 돈이 모자라면 필요한 금액에 비례해 나눈다. 남은 예외: 현금 목표가 있는데 현금을 적지 않은 장부는 현금을 적으면 할 일이 새로 나온다. 첫 안내 줄이 그렇게 적는다(D-042 10).
- 검증: risk-097 자체 측정(무작위 1,000장부씩)에서 현금을 적은 장부의 2회차 주문·되돌림 0, 예외 장부는 2회차 주문이 남음(1회 최대 100%: 조심 580·보통 461·과감 154). eval-097 독립 측정(2026-12-15, 조건마다 6,000장부)도 같음: 현금을 적은 장부와 현금 목표 없는 장부의 2회차 주문·되돌림·한도 초과·빌림 0, 손계산 금액 모두 일치. 사실과 다른 문장은 139로. verifier 10회차(2026-12-21): (a)(c)(d) 통과 — 자리가 남은 종목이 있는데 "최대 비중까지만" 0, 직접 적은 목표보다 많게 남는 종목 줄 사실, 현금을 적은 장부의 두 번째 목록·되돌림 0, 현금 미입력 예외는 첫 줄이 적음. (b)는 순수 함수(`rules.blocked_reasons`)에만 있고 `services/rules.check_all`이 book을 넘기지 않아 API의 `add_cap_krw`가 늘 비어 있음(ISSUE-141, 화면은 이 필드를 읽지 않음).

### [ISSUE-139] 비중 맞추기 안내 문장이 어떤 장부에서는 사실이 아니고, 코인 목표 0%가 종목 목표 0%와 다르게 움직인다 (138 남은 곳)
- 현상(eval-097, 2026-12-15, 합성): (a) "나머지는 다음에 이어서 맞추면 돼요"라고 한 목록의 약 10%(현금 목표 없음·1회 최대 5%, 1,825개 중 182개)는 다음 목록에 살 것이 없다. (b) 코인 합이 실제로 늘어나는데 "코인 전체를 늘리는 게 아니라"라고 한다(6,000장부에 6~39건). (c) 최대 비중에 아직 닿지 않은 종목을 "닿은 종목"이라 하고, 차이가 3을 넘는데 "크지 않아"라고 하며, 코인 전체 한도가 막은 것을 종목 한도처럼 말한다. (d) 코인 목표를 0%로 적어도 코인이 남는다(1,000장부 중 560~720). 금액은 모두 손계산과 같다. 심각도 중간.
- 원인: (a) 이번 주문을 따른 뒤의 장부로 다음 목록을 만들어 보지 않고 최대 금액에 걸렸는지만 본다. 판 돈에서 남은 돈은 다음에 "건드리지 않는 현금"이 된다. (b) 사는 종목과 파는 종목이 함께 있는지만 보고 합을 비교하지 않는다. (c) 이유를 나눈 조건과 문장의 낱말이 어긋난다. (d) `_settle`의 전부 팔기가 종목 목표 0%만 본다.
- 근거: `tests/test_coach_math.py::TestWhatTheListPromises`의 strict xfail 2개, 스크래치 `eval-r11\small.py`·`out2.txt`.
- 해결(risk-097, `strategy/coach.py`): (a) "나머지는 다음에 이어서…"는 따른 뒤의 장부로 다음 목록을 실제로 만들어 잘린 종목을 살 때만 말한다. (b) "전체를 늘리는 게 아니라"는 그 자산군의 매수 합 ≤ 매도 합일 때만 말한다. (c) 자산군이 밖에 남는 이유를 코드별로 나눴다(`REBALANCE_OUTSIDE_WHY_KO`: `max_order`·`max_order_only`·`cap`·`cap_coins`·`cap_rest`·`no_use`·`no_use_after`·`no_money`·`no_money_after`·`small`). 직접 적은 목표보다 많게 남는 종목의 이유 `no_use`는 "지금 더 줄이면 그 돈이 현금으로만 남아서, 여기까지만 계산했어요"이다(옛 "넣을 종목이 없어서"는 1회 최대 금액에 걸려 아직 모자란 종목이 있을 때 사실이 아니었다). 한쪽 자산군 종목을 모두 0%로 적고 다른 자산군이 모자랄 때도 이유를 붙이고, 현금이 다시 맞춘 목표에 딱 찼을 때는 "남은 돈"이라 부르지 않는다. 이름이 셋을 넘으면 "AAA 등 N개"이다. (d) `_settle`이 사용자가 적은 자산군 목표 0%를 "갖지 않겠다"로 읽어 허용 범위 밖이면 전부 줄이고, 그 줄에 이유(`own_zero`·`stock_zero`·`crypto_zero`)를 적는다. `preset_policy`는 적어 둔 현금 목표를 먼저 빼고 나머지를 성향의 주식:코인 비율로 나눠(코인 소수 첫째 자리, 주식 = 100 − 현금 − 코인) 적지 않은 0%가 생기지 않는다(보통 + 현금 10 → 72/18/10, D-042 13). 화면(app-fix9): 줄 이유를 "계산했어요"로 끝맺고, 현금을 안 적었으면 그 안내를 줄 위에 두며 "현금 적는 칸 열기" 버튼이 세부 조정을 열어 현금 칸에 초점을 준다.
- 검증: eval-097(독립) — 손계산 시험 `test_coach_math.py`·`test_coach.py`·`test_skills_math.py` 987 passed, xfail 0(옛 xfail 장부는 새 문장이 사실이라 일반 시험 `test_a_typed_target_kept_while_more_selling_would_only_sit_as_cash`로 바꿈). 무작위 장부(현금 조건 6 × 1회 최대 5%/제한 없음 × 2,500): 새 `no_use` 문장 1,962번 나와 거짓 0, 0% 자산군인데 이유가 빠진 장부 0, 다시 맞춘 목표에 딱 찬 현금을 "남은 돈"이라 한 것 0, 두 번째 목록·거꾸로 된 주문·한도 초과·빌림·현금 목표 아래 매수·약속 위반 0(현금 목표가 있는데 현금을 안 적은 장부만 알려진 예외 800/1,081). 남은 하찮은 한 장부: 최대 비중까지 150원 남은 종목에 "다른 종목에 더 넣으라고 하지는 않아서"가 붙음(사실상 "최대 비중까지만"이 맞음). 리드 — test_coach 434·test_rules 83·test_coach_api 202 passed, ruff 통과. verifier 10회차(2026-12-21) 통과: 거짓 "다음에 이어서" 0, `no_money`·`no_money_after`·`small`·`cap` 문장 거짓 0, 0% 자산군은 이유와 함께 전부 줄임, `preset_policy` 현금 우선 분배 문서와 같음(72/18/10·81/9/10·63/27/10), `no_use` 문장은 1회 최대에 잘린 종목이 모자란 경우(설계대로)와 알려진 예외 말고 거짓 0, 실제 화면 "현금 적는 칸 열기" 동작 확인. 허용 오차 0의 찌꺼기 문장은 ISSUE-140, 현금 목표 100% 성향은 ISSUE-142.

### [ISSUE-140] 허용 오차 0이면 소수점 찌꺼기로 비중 맞추기 안내가 사실과 다르다
- 현상(verifier 10회차, 2026-12-21, 합성): 허용 오차 0인 장부에서 0.05%p 미만 차이로 "자산군이 허용 범위 밖에 남는다" 109건, 1회 최대에 잘린 매수가 없는데 "한 번에 살 수 있는 최대 금액까지만 계산해서예요" 59건, 남는 돈 몫 문장 없이 "맞춘 뒤에는 남은 돈을…"만 3건, 수백 원짜리 두 번째 목록 2건(무작위 11,000장부). 재현: CCC 29.47·XRP 2.07·AAA 7.34·ETH 5.09·SPY 2.63·BTC 10.50·BBB 85.89(백만 원, BBB 목표 0%), 최대 비중 20·코인 전체 10·허용 오차 0·90/10/0·현금 안 적음·1회 최대 100%. 허용 오차 2·5·10에서는 나오지 않는다. 심각도 낮음~중간(허용 오차 0은 세부 조정에서 고를 수 있음).
- 원인(가설): `_outside_why`·자산군 밖 판정·두 번째 목록 판정이 부동소수 차이를 허용하지 않아, 찌꺼기 수준의 위·아래를 둘 다 참으로 본다.
- 근거: 스크래치 `verify-r10\h_5780.py`·`r_books2.py`, `strategy/coach.py`의 `_outside_why`·`rebalance_notes`.
- 해결: 미정(risk-engineer, 판정에 1원 또는 0.01%p 수준의 허용 오차를 두는 방향). 이번 커밋에는 넣지 않고 다음 묶음에서 고친다.
- 검증: 미확인.

### [ISSUE-141] 규칙 점검의 추가 매수 금액 줄이기가 API에 닿지 않는다 (138(b) 남은 곳)
- 현상(verifier 10회차, 2026-12-21): `GET /api/rules/check`의 `add_cap_krw`가 어떤 장부에서도 null이다. 종목 자리·코인 전체 자리 중 작은 값으로 금액을 줄이는 계산(ISSUE-127·138(b))은 순수 함수 시험에서만 돈다. 화면은 이 필드를 읽지 않아 보이는 오류는 없다. 심각도 낮음(문서와 실제 불일치).
- 원인: `services/rules.py`의 `check_all`이 `LimitState`를 book 없이 만들어 `blocked_reasons`의 금액 줄이기가 늘 None이다. 순수 함수 시험만 있고 서비스가 그 입력을 넘기는지 보는 API 시험이 없었다.
- 근거: `services/rules.py` `check_all`, 스크래치 `verify-r10\r10_api.py`(금액 ≤ 자리 단언이 한 번도 걸리지 않음).
- 해결: 이번 커밋에서는 문서를 실제에 맞춤(CLAUDE.md 규칙 점검 문단, D-042 11, ISSUE-138 검증 줄에 "순수 함수만"). 서비스가 book을 넘기게 하는 코드 수정은 다음 묶음(risk-engineer, 넘긴 뒤 API 시험 하나로 확인).
- 검증: 미확인.

### [ISSUE-142] 현금 목표 100%로 성향을 고르면 가진 것을 전부 줄이라고 한다
- 현상(verifier 10회차, 2026-12-21, 합성): 현금 목표 100을 적어 둔 채 성향(조심/보통/과감)을 고르면 `preset_policy`가 0/0/100을 만들고, 비중 맞추기가 주식·코인 0%를 "갖지 않겠다"로 읽어 전부 줄이기(`stock_zero`·`crypto_zero`)를 낸다. 성향 문장의 "주식:코인 비율"과 맞지 않는다. 심각도 낮음(사용자가 직접 적은 가장자리).
- 원인: D-042 13의 "현금 목표를 먼저 뺀다"가 100에서 나머지 0을 만든다.
- 근거: `strategy/coach.py` `preset_policy`, 스크래치 verify-r10 in-process 확인.
- 해결: 미정(risk-engineer: 성향 저장 때 현금 목표 100을 거부하거나 안내 한 줄). 다음 묶음.
- 검증: 미확인.
