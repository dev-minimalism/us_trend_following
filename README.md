# US Trend Following 

[![Python](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![yfinance](https://img.shields.io/badge/yfinance-410093)](https://pypi.org/project/yfinance/)
[![Telegram](https://img.shields.io/badge/Telegram-Bot-26A5E4?logo=telegram&logoColor=white)](https://core.telegram.org/bots)

나스닥 대형주를 대상으로 한 **단순 롱온리 모멘텀 전략**의 백테스트 도구와, 매월 포트폴리오 신호를 텔레그램으로 보내주는 봇입니다. 주가 데이터는 [yfinance](https://github.com/ranaroussi/yfinance)로 가져옵니다.

> ⚠️ 이 프로젝트는 학습·연구 목적입니다. 생성되는 신호는 투자 권유가 아니며, 이를 이용한 투자 결과에 대한 책임은 본인에게 있습니다.

## 전략

| 항목 | 내용 |
|---|---|
| 유니버스 | 나스닥 대형주 27종목 (AAPL, MSFT, NVDA, GOOGL, AMZN, META, …) |
| 모멘텀 점수 | (3개월 수익률 + 12개월 수익률) / 2 — 각각 63, 252 거래일 |
| 종목 선택 | 모멘텀 점수 상위 30% |
| 비중 | 동일 비중 |
| 리밸런싱 | 월 1회 |
| 포지션 | 롱온리 |

## 구성

| 파일 | 설명 |
|---|---|
| `us_trend_following_backtest_full.py` | 위 전략의 백테스트 (2015–2024). 동일 비중 Buy & Hold와 비교한 리포트와 차트를 `report/`에 저장합니다. |
| `us_trend_following.py` | 실시간 신호 봇. 4시간마다 상태를 확인하고, 월말 금요일에 최신 포트폴리오를 텔레그램으로 보냅니다. |
| `us_trend_following_backtest.py` | 별도 실험용 전략. 다중 기간(1/3/6/12개월) 모멘텀, 변동성 스케일링(목표 15%), 롱/숏을 사용합니다. 실시간 봇은 이 전략을 쓰지 않습니다. |
| `config/`, `logger/`, `message/` | 텔레그램 설정, 로깅, 메시지 전송 모듈 (실시간 봇에서 사용) |

## 설치

Python 3.12 기준입니다.

```bash
git clone https://github.com/dev-minimalism/us-trend-following.git
cd us-trend-following
python -m venv .venv
source .venv/bin/activate
pip install yfinance pandas numpy matplotlib seaborn pytz python-telegram-bot
```

`requirements.txt`로도 설치할 수 있지만, 이 프로젝트와 무관한 패키지가 일부 포함되어 있습니다.

## 사용법

모든 스크립트는 저장소 루트에서 실행해야 합니다 (`log/`, `report/` 경로가 상대 경로).

### 백테스트

```bash
python us_trend_following_backtest_full.py
```

연수익률, 샤프 비율, 최대 낙폭(MDD), 칼마 비율, 승률, 연도별 수익률을 출력하고 `report/`에 텍스트 리포트와 PNG 차트를 저장합니다.

### 실시간 신호 봇

텔레그램 봇 토큰과 채팅 ID를 환경 변수로 지정한 뒤 실행합니다.

```bash
export US_TREND_FOLLOW_TELEGRAM_BOT_TOKEN="<봇 토큰>"
export US_TREND_FOLLOW_CHAT_ID="<채팅 ID>"
python us_trend_following.py
```

- 시작 시와 4시간마다 heartbeat 메시지를 보냅니다.
- 매월 마지막 주 금요일에 약 450일치 데이터를 내려받아 상위 30% 종목과 권장 비중을 보내고, `report/monthly_signals_*.txt`로 저장합니다.
- 로그는 `log/us_trend_follow.log`에 기록됩니다.
- `Ctrl+C`로 종료합니다.

## 참고 사항

- 백테스트는 거래 비용, 슬리피지, 세금을 반영하지 않습니다.
- 유니버스가 현재 살아남은 대형주로 구성되어 있어 생존 편향이 있습니다.
- 백테스트는 달력상 월말에 리밸런싱하고, 실시간 봇은 월말 금요일에 신호를 보내므로 시점이 약간 다릅니다.
- 봇이 이번 달 신호를 보냈다는 기록은 메모리에만 있어, 월말에 재시작하면 신호가 다시 전송될 수 있습니다.

## 라이선스

[MIT](LICENSE)
