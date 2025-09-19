import asyncio
import os
import warnings
import numpy as np
import pandas as pd
from datetime import datetime, time, timedelta
import pytz
import yfinance as yf
from logger.logger import logger
from message.telegram_message import send_telegram_message

warnings.simplefilter(action='ignore', category=FutureWarning)

class SimpleMomentumSignals:
  """
  Simple Long-Only Momentum Strategy - Real-time Signal Generator

  백테스트에서 검증된 동일한 전략 사용:
  1. 3개월 + 12개월 모멘텀 점수
  2. 상위 30% 종목 선택
  3. 월 1회 신호 생성 (매월 마지막 영업일)
  4. 텔레그램 알림 발송
  """

  def __init__(self, short_momentum=63, long_momentum=252, top_pct=0.3):
    """
    Parameters:
    - short_momentum: 단기 모멘텀 기간 (3개월)
    - long_momentum: 장기 모멘텀 기간 (12개월)
    - top_pct: 상위 몇 %만 선택 (30%)
    """
    self.short_momentum = short_momentum
    self.long_momentum = long_momentum
    self.top_pct = top_pct

    # 확실히 안정적인 나스닥 대형주들 (백테스트와 동일)
    self.tickers = [
      # 메가캡 기술주 (가장 안정적)
      'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META', 'TSLA', 'NVDA', 'NFLX', 'ADBE',
      # 대형 기술주
      'CRM', 'ORCL', 'CSCO', 'INTC', 'AMD', 'QCOM', 'AVGO', 'TXN', 'INTU',
      # 기타 안정적인 대형주
      'COST', 'PEP', 'AMGN', 'GILD', 'ISRG', 'LRCX', 'MU', 'DXCM', 'BIIB'
    ]

    # report 폴더 생성
    self.report_dir = "report"
    if not os.path.exists(self.report_dir):
      os.makedirs(self.report_dir)
      logger.info(f"Created report directory: {self.report_dir}")

    # 마지막 신호 기록
    self.last_signal_date = None
    self.current_portfolio = []

  def is_us_market_open(self):
    """미국 주식 시장이 열렸는지 확인"""
    korea_tz = pytz.timezone('Asia/Seoul')
    us_eastern_tz = pytz.timezone('US/Eastern')

    korea_now = datetime.now(korea_tz)
    us_now = korea_now.astimezone(us_eastern_tz)

    # 주말 확인
    if us_now.weekday() in [5, 6]:
      korea_time_str = korea_now.strftime('%Y-%m-%d %H:%M:%S KST')
      us_time_str = us_now.strftime('%Y-%m-%d %H:%M:%S EST')
      time_info = f"Korea: {korea_time_str}, US: {us_time_str}, Market: WEEKEND"
      return False, time_info, "WEEKEND"

    premarket_start = time(4, 0)
    market_open = time(9, 30)
    market_close = time(16, 0)
    afterhours_end = time(20, 0)

    current_time = us_now.time()

    if premarket_start <= current_time < market_open:
      market_status = "PREMARKET"
      is_trading = True
    elif market_open <= current_time <= market_close:
      market_status = "REGULAR"
      is_trading = True
    elif market_close < current_time <= afterhours_end:
      market_status = "AFTERHOURS"
      is_trading = True
    else:
      market_status = "CLOSED"
      is_trading = False

    korea_time_str = korea_now.strftime('%Y-%m-%d %H:%M:%S KST')
    us_time_str = us_now.strftime('%Y-%m-%d %H:%M:%S EST')
    time_info = f"Korea: {korea_time_str}, US: {us_time_str}, Market: {market_status}"

    return is_trading, time_info, market_status

  def is_month_end_signal_time(self):
    """월말 신호 생성 시점인지 확인"""
    today = datetime.now().date()

    # 이번 달 마지막 영업일인지 확인
    # 간단한 로직: 월말 5일 이내 + 금요일이면 신호 생성
    day_of_month = today.day
    weekday = today.weekday()  # 0=월요일, 4=금요일

    # 매월 마지막 주 금요일에 신호 생성
    if weekday == 4:  # 금요일
      # 이번 달의 마지막 날짜 계산
      if today.month == 12:
        next_month_first = datetime(today.year + 1, 1, 1).date()
      else:
        next_month_first = datetime(today.year, today.month + 1, 1).date()

      last_day_of_month = (next_month_first - timedelta(days=1)).day

      # 월말 7일 이내면 신호 생성
      if day_of_month >= last_day_of_month - 7:
        return True

    return False

  def download_current_data(self):
    """현재 시점의 데이터 다운로드"""
    try:
      # 충분한 과거 데이터 다운로드 (1년 + 여유분)
      end_date = datetime.now()
      start_date = end_date - timedelta(days=450)

      logger.info(f"Downloading data for {len(self.tickers)} tickers...")

      # 개별 다운로드로 안정성 확보
      data_dict = {}
      failed_tickers = []

      for ticker in self.tickers:
        try:
          ticker_data = yf.download(ticker,
                                    start=start_date.strftime('%Y-%m-%d'),
                                    end=end_date.strftime('%Y-%m-%d'),
                                    progress=False)
          if not ticker_data.empty:
            if 'Adj Close' in ticker_data.columns:
              data_dict[ticker] = ticker_data['Adj Close']
            elif 'Close' in ticker_data.columns:
              data_dict[ticker] = ticker_data['Close']
            else:
              failed_tickers.append(ticker)
          else:
            failed_tickers.append(ticker)
        except Exception as e:
          logger.error(f"Failed to download {ticker}: {e}")
          failed_tickers.append(ticker)

      if failed_tickers:
        logger.warning(f"Failed to download: {failed_tickers}")

      if data_dict:
        data = pd.DataFrame(data_dict)

        # 데이터 유효성 확인
        min_required_days = max(self.short_momentum, self.long_momentum) + 10
        valid_tickers = []

        for ticker in data.columns:
          ticker_data = data[ticker].dropna()
          if len(ticker_data) >= min_required_days:
            valid_tickers.append(ticker)

        if valid_tickers:
          data = data[valid_tickers]
          data = data.dropna(thresh=int(len(valid_tickers) * 0.7))
          logger.info(f"Data ready: {len(valid_tickers)} stocks, {len(data)} days")
          return data
        else:
          logger.error("No valid tickers after filtering")
          return pd.DataFrame()
      else:
        logger.error("No data downloaded")
        return pd.DataFrame()

    except Exception as e:
      logger.error(f"Error downloading data: {e}")
      return pd.DataFrame()

  def calculate_momentum_scores(self, prices):
    """모멘텀 점수 계산 (백테스트와 동일한 로직)"""
    # 3개월 수익률
    short_returns = (prices / prices.shift(self.short_momentum) - 1)

    # 12개월 수익률
    long_returns = (prices / prices.shift(self.long_momentum) - 1)

    # 단순 평균 (동일 가중치)
    momentum_scores = (short_returns + long_returns) / 2

    return momentum_scores.dropna()

  def generate_portfolio_signals(self, prices):
    """포트폴리오 신호 생성"""
    momentum_scores = self.calculate_momentum_scores(prices)

    if momentum_scores.empty:
      logger.error("Could not calculate momentum scores")
      return []

    # 최신 날짜의 모멘텀 점수
    latest_scores = momentum_scores.iloc[-1].dropna()

    if len(latest_scores) == 0:
      logger.error("No valid momentum scores")
      return []

    # 상위 30% 선택
    n_select = max(1, int(len(latest_scores) * self.top_pct))
    top_stocks = latest_scores.nlargest(n_select)

    # 신호 생성
    signals = []
    for ticker, score in top_stocks.items():
      current_price = prices[ticker].iloc[-1]
      momentum_rank = latest_scores.rank(pct=True)[ticker]

      signals.append({
        'ticker': ticker,
        'signal': 'BUY',
        'momentum_score': score,
        'momentum_rank': momentum_rank,
        'current_price': current_price,
        'weight': 1.0 / len(top_stocks)  # 동일 비중
      })

    return signals

  async def send_monthly_signals(self, signals, market_status):
    """월간 포트폴리오 신호 텔레그램 발송"""
    if not signals:
      error_msg = "❌ No signals generated this month"
      await send_telegram_message(error_msg)
      logger.error("No signals to send")
      return

    # 메인 메시지 생성
    signal_date = datetime.now().strftime('%Y-%m-%d')

    main_message = (
      f"📊 MONTHLY MOMENTUM PORTFOLIO UPDATE\n"
      f"📅 Date: {signal_date} ({market_status})\n"
      f"🎯 Strategy: Simple Long-Only Momentum\n"
      f"📈 Selected: {len(signals)} stocks (top {self.top_pct:.0%})\n"
      f"⚖️ Weight: {100/len(signals):.1f}% each stock\n\n"
    )

    # 개별 종목 신호
    for i, signal in enumerate(signals, 1):
      main_message += (
        f"{i}. {signal['ticker']}: ${signal['current_price']:.2f}\n"
        f"   📊 Momentum Rank: {signal['momentum_rank']:.1%}\n"
        f"   💰 Suggested Weight: {signal['weight']:.1%}\n\n"
      )

    main_message += "💡 이것은 투자 권유가 아닌 전략 신호입니다."

    try:
      await send_telegram_message(main_message)
      logger.info(f"Monthly signals sent: {len(signals)} stocks")

      # 현재 포트폴리오 업데이트
      self.current_portfolio = [s['ticker'] for s in signals]

    except Exception as e:
      logger.error(f"Failed to send monthly signals: {e}")

  def save_signal_report(self, signals, prices):
    """신호 리포트를 파일로 저장"""
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = os.path.join(self.report_dir, f"monthly_signals_{timestamp}.txt")

    with open(filename, 'w', encoding='utf-8') as f:
      f.write("=" * 60 + "\n")
      f.write("Simple Momentum Strategy - Monthly Signals\n")
      f.write("=" * 60 + "\n")
      f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
      f.write(f"Strategy: Long-Only Momentum (3M + 12M)\n")
      f.write(f"Universe: {len(self.tickers)} NASDAQ stocks\n")
      f.write(f"Selection: Top {self.top_pct:.0%} momentum\n\n")

      if signals:
        f.write("SELECTED PORTFOLIO\n")
        f.write("-" * 60 + "\n")
        f.write(f"{'Rank':<6} {'Ticker':<8} {'Price':<10} {'Weight':<10} {'Mom.Rank':<12}\n")
        f.write("-" * 60 + "\n")

        for i, signal in enumerate(signals, 1):
          f.write(f"{i:<6} {signal['ticker']:<8} ${signal['current_price']:<9.2f} "
                  f"{signal['weight']:<9.1%} {signal['momentum_rank']:<12.1%}\n")

        f.write(f"\nTotal Stocks: {len(signals)}\n")
        f.write(f"Equal Weight: {100/len(signals):.1f}% each\n")

        # 이전 포트폴리오와 비교 (있다면)
        if self.current_portfolio:
          new_stocks = [s['ticker'] for s in signals]
          added = set(new_stocks) - set(self.current_portfolio)
          removed = set(self.current_portfolio) - set(new_stocks)

          if added or removed:
            f.write(f"\nPORTFOLIO CHANGES\n")
            f.write("-" * 30 + "\n")
            if added:
              f.write(f"Added: {', '.join(added)}\n")
            if removed:
              f.write(f"Removed: {', '.join(removed)}\n")
      else:
        f.write("NO SIGNALS GENERATED\n")

      f.write("\n" + "=" * 60 + "\n")

    logger.info(f"Signal report saved: {filename}")

  async def send_heartbeat(self, counter, market_status, next_signal_date=None):
    """정기적인 heartbeat 메시지"""

    status_emojis = {
      "PREMARKET": "🟡",
      "REGULAR": "✅",
      "AFTERHOURS": "🟠",
      "WEEKEND": "🏖️",
      "CLOSED": "💤"
    }

    emoji = status_emojis.get(market_status, "⚪")

    heartbeat_msg = (
      f"{emoji} Momentum Bot Heartbeat #{counter}\n"
      f"📊 Strategy: Simple Long-Only Momentum\n"
      f"🏪 Market: {market_status}\n"
      f"📈 Current Portfolio: {len(self.current_portfolio)} stocks\n"
    )

    if next_signal_date:
      heartbeat_msg += f"📅 Next Signal: {next_signal_date}\n"

    heartbeat_msg += f"⏰ Check Interval: 4 hours"

    try:
      await send_telegram_message(heartbeat_msg)
      logger.info(f"Heartbeat #{counter} sent - Status: {market_status}")
    except Exception as e:
      logger.error(f"Failed to send heartbeat #{counter}: {e}")

  async def monitor_signals(self):
    """메인 모니터링 루프"""

    check_interval = 14400  # 4시간마다 체크
    heartbeat_counter = 0

    # 시작 메시지
    is_trading, time_info, market_status = self.is_us_market_open()
    start_message = (
      f"🚀 Simple Momentum Signal Bot Started!\n"
      f"📊 Strategy: Long-Only Momentum (3M + 12M)\n"
      f"🎯 Universe: {len(self.tickers)} NASDAQ stocks\n"
      f"📅 Signal Frequency: Monthly (month-end)\n"
      f"⏰ Check Interval: 4 hours\n"
      f"{time_info}"
    )

    logger.info("Simple Momentum signal monitoring started")
    await send_telegram_message(start_message)

    while True:
      try:
        heartbeat_counter += 1

        # 시장 상태 확인
        is_trading, time_info, market_status = self.is_us_market_open()
        logger.info(f"Status check #{heartbeat_counter}: {time_info}")

        # 월말 신호 시점 확인
        if self.is_month_end_signal_time():
          current_date = datetime.now().date()

          # 이번 달에 이미 신호를 보냈는지 확인
          if (self.last_signal_date is None or
              self.last_signal_date.month != current_date.month or
              self.last_signal_date.year != current_date.year):

            logger.info("Month-end signal time detected - Generating signals...")

            # 데이터 다운로드
            prices = self.download_current_data()

            if not prices.empty:
              # 신호 생성
              signals = self.generate_portfolio_signals(prices)

              if signals:
                # 텔레그램 발송
                await self.send_monthly_signals(signals, market_status)

                # 리포트 저장
                self.save_signal_report(signals, prices)

                # 마지막 신호 날짜 업데이트
                self.last_signal_date = current_date

                logger.info(f"Monthly signals completed: {len(signals)} stocks")
              else:
                error_msg = "❌ Failed to generate monthly signals"
                await send_telegram_message(error_msg)
                logger.error("Signal generation failed")
            else:
              error_msg = "❌ Failed to download data for signal generation"
              await send_telegram_message(error_msg)
              logger.error("Data download failed")
          else:
            logger.info("Signals already sent this month")

        # 다음 신호 예정일 계산
        today = datetime.now().date()
        if today.month == 12:
          next_month = datetime(today.year + 1, 1, 1).date()
        else:
          next_month = datetime(today.year, today.month + 1, 1).date()

        # 다음 달 마지막 금요일 찾기 (대략적)
        next_signal_estimate = next_month.replace(day=28)
        while next_signal_estimate.weekday() != 4:  # 금요일 찾기
          next_signal_estimate += timedelta(days=1)
          if next_signal_estimate.month != next_month.month:
            next_signal_estimate -= timedelta(days=7)
            break

        # Heartbeat 전송
        await self.send_heartbeat(heartbeat_counter, market_status,
                                  next_signal_estimate.strftime('%Y-%m-%d'))

      except Exception as e:
        logger.error(f"Error in monitoring loop #{heartbeat_counter}: {e}")
        error_message = f"❌ Monitoring Error #{heartbeat_counter}: {str(e)[:100]}"
        try:
          await send_telegram_message(error_message)
        except:
          pass

      # 다음 체크까지 대기
      next_check_time = (datetime.now() + timedelta(seconds=check_interval)).strftime('%H:%M:%S')
      logger.info(f"Waiting 4 hours... (Next check: {next_check_time})")
      await asyncio.sleep(check_interval)


def ensure_log_directory():
  """로그 디렉토리 생성"""
  log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'log')
  if not os.path.exists(log_dir):
    os.makedirs(log_dir)
    print(f"Created log directory: {log_dir}")
  return log_dir


async def main():
  """메인 실행 함수"""
  # 로그 디렉토리 확인
  ensure_log_directory()

  # 전략 인스턴스 생성 (백테스트와 동일한 파라미터)
  strategy = SimpleMomentumSignals(
      short_momentum=63,    # 3개월
      long_momentum=252,    # 12개월
      top_pct=0.3          # 상위 30%
  )

  logger.info("=== Simple Momentum Signal Bot ===")
  logger.info(f"Universe: {len(strategy.tickers)} NASDAQ stocks")
  logger.info(f"Strategy: Top {strategy.top_pct:.0%} momentum, equal weight")
  logger.info(f"Signal Frequency: Monthly (month-end)")

  # 모니터링 시작
  await strategy.monitor_signals()


if __name__ == '__main__':
  try:
    logger.info("Starting Simple Momentum Signal Bot")
    asyncio.run(main())
  except KeyboardInterrupt:
    logger.info("Signal bot stopped by user")
  except Exception as e:
    logger.error(f"Critical error: {e}")
    print("Critical error occurred. Check logs for details.")
