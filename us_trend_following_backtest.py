import warnings
from datetime import datetime

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yfinance as yf

warnings.filterwarnings('ignore')


class TimeSeriesMomentumStrategy:
  """
  Time Series Momentum Strategy with Multiple Time Frames

  핵심 아이디어:
  1. 여러 시간대(1개월, 3개월, 6개월, 12개월)의 모멘텀을 결합
  2. Volatility Scaling으로 리스크 조절
  3. Cross-sectional ranking으로 상대적 강도 측정
  """

  def __init__(self, lookback_periods=[21, 63, 126, 252],
      vol_window=63, target_vol=0.15, max_weight=0.1):
    """
    Parameters:
    - lookback_periods: 모멘텀 계산 기간 (일수)
    - vol_window: 변동성 계산 윈도우
    - target_vol: 목표 변동성 (연율화)
    - max_weight: 개별 자산 최대 비중
    """
    self.lookback_periods = lookback_periods
    self.vol_window = vol_window
    self.target_vol = target_vol
    self.max_weight = max_weight

  def download_data(self, tickers, start_date='2020-01-01', end_date=None):
    """주가 데이터 다운로드 및 검증"""
    if end_date is None:
      end_date = datetime.now().strftime('%Y-%m-%d')

    print(f"Downloading data for {len(tickers)} tickers...")

    # 데이터 다운로드
    try:
      raw_data = yf.download(tickers, start=start_date, end=end_date,
                             progress=True)

      # Adj Close 데이터 추출
      if len(tickers) == 1:
        # 단일 종목인 경우
        data = raw_data['Adj Close'].to_frame()
        data.columns = tickers
      else:
        # 여러 종목인 경우
        if 'Adj Close' in raw_data.columns.levels[0]:
          data = raw_data['Adj Close']
        else:
          data = raw_data['Close']

    except Exception as e:
      print(f"Error downloading data: {e}")
      return pd.DataFrame()

    # 데이터 검증 및 정리
    print(f"Raw data shape: {data.shape}")

    # 유효한 데이터가 있는 종목만 필터링
    if data.empty:
      print("No data downloaded!")
      return pd.DataFrame()

    # 각 종목별로 데이터 유효성 확인
    valid_tickers = []
    min_required_days = max(self.lookback_periods) + 50  # 최소 필요 데이터 수

    for ticker in data.columns:
      ticker_data = data[ticker].dropna()
      if len(ticker_data) >= min_required_days:
        valid_tickers.append(ticker)
      else:
        print(f"Removing {ticker}: insufficient data ({len(ticker_data)} days)")

    if not valid_tickers:
      print("No tickers have sufficient data!")
      return pd.DataFrame()

    # 유효한 종목들만 선택
    data = data[valid_tickers]

    # 전체적으로 결측치가 많은 날짜 제거
    data = data.dropna(
      thresh=int(len(valid_tickers) * 0.7))  # 70% 이상 데이터가 있는 날짜만

    print(f"Final data shape: {data.shape}")
    print(f"Valid tickers: {len(valid_tickers)}")
    if not data.empty:
      print(f"Date range: {data.index[0]} to {data.index[-1]}")
    else:
      print("No valid data after cleaning!")

    return data

  def calculate_momentum(self, prices):
    """Multiple Time Frame 모멘텀 점수 계산"""
    momentum_scores = pd.DataFrame(index=prices.index, columns=prices.columns)

    for period in self.lookback_periods:
      if len(prices) < period:
        continue

      # 로그 수익률 계산
      returns = np.log(prices / prices.shift(period))

      # 기간별 가중치 (짧은 기간일수록 높은 가중치)
      weight = 1.0 / period

      if momentum_scores.isna().all().all():
        momentum_scores = returns * weight
      else:
        momentum_scores = momentum_scores.add(returns * weight, fill_value=0)

    return momentum_scores.dropna()

  def calculate_volatility(self, prices):
    """연율화 변동성 계산"""
    returns = prices.pct_change().dropna()
    vol = returns.rolling(
      window=min(self.vol_window, len(returns))).std() * np.sqrt(252)
    return vol

  def calculate_volatility_scaled_weights(self, momentum_scores, volatilities):
    """변동성 조정 가중치 계산"""
    # 1. 모멘텀 순위 계산 (cross-sectional ranking)
    momentum_ranks = momentum_scores.rank(axis=1, pct=True)

    # 2. 상위/하위 30% 선택
    long_signals = momentum_ranks >= 0.7  # 상위 30%
    short_signals = momentum_ranks <= 0.3  # 하위 30%

    # 3. Volatility Scaling
    vol_adjusted_weights = pd.DataFrame(0, index=momentum_scores.index,
                                        columns=momentum_scores.columns)

    for date in momentum_scores.index:
      if date not in volatilities.index:
        continue

      current_vols = volatilities.loc[date]
      current_long = long_signals.loc[date]
      current_short = short_signals.loc[date]

      # Long positions
      long_assets = current_long[current_long].index
      if len(long_assets) > 0:
        long_vol_weights = self.target_vol / current_vols[long_assets]
        # 무한대나 NaN 값 처리
        long_vol_weights = long_vol_weights.replace([np.inf, -np.inf],
                                                    0).fillna(0)
        if long_vol_weights.sum() > 0:
          # 정규화 (합이 1이 되도록)
          long_vol_weights = long_vol_weights / long_vol_weights.sum()
          # 최대 비중 제한
          long_vol_weights = np.minimum(long_vol_weights, self.max_weight)
          vol_adjusted_weights.loc[date, long_assets] = long_vol_weights

      # Short positions (음수로 표시)
      short_assets = current_short[current_short].index
      if len(short_assets) > 0:
        short_vol_weights = self.target_vol / current_vols[short_assets]
        # 무한대나 NaN 값 처리
        short_vol_weights = short_vol_weights.replace([np.inf, -np.inf],
                                                      0).fillna(0)
        if short_vol_weights.sum() > 0:
          short_vol_weights = short_vol_weights / short_vol_weights.sum()
          short_vol_weights = np.minimum(short_vol_weights, self.max_weight)
          vol_adjusted_weights.loc[date, short_assets] = -short_vol_weights

    return vol_adjusted_weights

  def backtest_strategy(self, prices):
    """백테스트 실행"""
    if prices.empty:
      print("Error: No price data provided!")
      return None

    print("Calculating momentum scores...")
    momentum_scores = self.calculate_momentum(prices)

    if momentum_scores.empty:
      print("Error: Could not calculate momentum scores!")
      return None

    print("Calculating volatilities...")
    volatilities = self.calculate_volatility(prices)

    if volatilities.empty:
      print("Error: Could not calculate volatilities!")
      return None

    print("Calculating portfolio weights...")
    weights = self.calculate_volatility_scaled_weights(momentum_scores,
                                                       volatilities)

    if weights.empty:
      print("Error: Could not calculate portfolio weights!")
      return None

    print("Calculating portfolio returns...")
    # 일일 수익률 계산
    daily_returns = prices.pct_change()

    # 포트폴리오 수익률 계산 (t-1 가중치 × t 수익률)
    portfolio_returns = (weights.shift(1) * daily_returns).sum(axis=1)
    portfolio_returns = portfolio_returns.dropna()

    if portfolio_returns.empty:
      print("Error: Could not calculate portfolio returns!")
      return None

    # 누적 수익률
    cumulative_returns = (1 + portfolio_returns).cumprod()

    return {
      'portfolio_returns': portfolio_returns,
      'cumulative_returns': cumulative_returns,
      'weights': weights,
      'momentum_scores': momentum_scores
    }

  def calculate_performance_metrics(self, portfolio_returns):
    """성과 지표 계산"""
    # 기본 통계
    total_return = (1 + portfolio_returns).prod() - 1
    annual_return = (1 + portfolio_returns.mean()) ** 252 - 1
    annual_vol = portfolio_returns.std() * np.sqrt(252)
    sharpe_ratio = annual_return / annual_vol if annual_vol > 0 else 0

    # 최대 낙폭 (Maximum Drawdown)
    cumulative = (1 + portfolio_returns).cumprod()
    rolling_max = cumulative.expanding().max()
    drawdown = (cumulative - rolling_max) / rolling_max
    max_drawdown = drawdown.min()

    # Calmar Ratio
    calmar_ratio = annual_return / abs(max_drawdown) if max_drawdown != 0 else 0

    # Win Rate
    win_rate = (portfolio_returns > 0).mean()

    metrics = {
      'Total Return': f"{total_return:.2%}",
      'Annual Return': f"{annual_return:.2%}",
      'Annual Volatility': f"{annual_vol:.2%}",
      'Sharpe Ratio': f"{sharpe_ratio:.3f}",
      'Max Drawdown': f"{max_drawdown:.2%}",
      'Calmar Ratio': f"{calmar_ratio:.3f}",
      'Win Rate': f"{win_rate:.2%}",
      'Trading Days': len(portfolio_returns)
    }

    return metrics

  def plot_results(self, results, benchmark_ticker='QQQ'):
    """결과 시각화"""
    portfolio_returns = results['portfolio_returns']
    cumulative_returns = results['cumulative_returns']
    weights = results['weights']

    # 벤치마크 데이터 (QQQ - 나스닥100 ETF)
    try:
      benchmark_data = yf.download(benchmark_ticker,
                                   start=portfolio_returns.index[0],
                                   end=portfolio_returns.index[-1],
                                   progress=False)['Adj Close']
      benchmark_returns = benchmark_data.pct_change().dropna()
      benchmark_cumulative = (1 + benchmark_returns).cumprod()
    except:
      print(
        f"Warning: Could not download benchmark data for {benchmark_ticker}")
      benchmark_cumulative = pd.Series(index=portfolio_returns.index, data=1.0)

    # 날짜 정렬
    common_dates = portfolio_returns.index.intersection(
      benchmark_cumulative.index)
    if len(common_dates) > 0:
      portfolio_cum_aligned = cumulative_returns.loc[common_dates]
      benchmark_cum_aligned = benchmark_cumulative.loc[common_dates]
    else:
      portfolio_cum_aligned = cumulative_returns
      benchmark_cum_aligned = pd.Series(index=portfolio_returns.index, data=1.0)

    fig, axes = plt.subplots(2, 2, figsize=(15, 12))

    # 1. 누적 수익률 비교
    axes[0, 0].plot(portfolio_cum_aligned.index, portfolio_cum_aligned.values,
                    label='Time Series Momentum', linewidth=2)
    axes[0, 0].plot(benchmark_cum_aligned.index, benchmark_cum_aligned.values,
                    label=f'{benchmark_ticker} (Benchmark)', linewidth=2,
                    alpha=0.7)
    axes[0, 0].set_title('Cumulative Returns Comparison')
    axes[0, 0].legend()
    axes[0, 0].grid(True, alpha=0.3)

    # 2. 월별 수익률 히트맵
    monthly_returns = portfolio_returns.resample('M').apply(
      lambda x: (1 + x).prod() - 1)

    if len(monthly_returns) > 12:
      monthly_data = monthly_returns.iloc[-24:] if len(
        monthly_returns) >= 24 else monthly_returns
      monthly_matrix = monthly_data.values.reshape(-1, 1)

      im = axes[0, 1].imshow(monthly_matrix.T, cmap='RdYlGn', aspect='auto')
      axes[0, 1].set_title('Monthly Returns Heatmap')
      axes[0, 1].set_xticks(range(len(monthly_data)))
      axes[0, 1].set_xticklabels(
          [d.strftime('%Y-%m') for d in monthly_data.index], rotation=45)
      axes[0, 1].set_yticks([])
      plt.colorbar(im, ax=axes[0, 1])
    else:
      axes[0, 1].text(0.5, 0.5, 'Insufficient data\nfor heatmap',
                      ha='center', va='center', transform=axes[0, 1].transAxes)
      axes[0, 1].set_title('Monthly Returns Heatmap')

    # 3. 드로우다운
    cumulative = (1 + portfolio_returns).cumprod()
    rolling_max = cumulative.expanding().max()
    drawdown = (cumulative - rolling_max) / rolling_max

    axes[1, 0].fill_between(drawdown.index, drawdown.values, 0,
                            color='red', alpha=0.3)
    axes[1, 0].plot(drawdown.index, drawdown.values, color='red', linewidth=1)
    axes[1, 0].set_title('Drawdown')
    axes[1, 0].grid(True, alpha=0.3)
    axes[1, 0].set_ylabel('Drawdown (%)')

    # 4. 포지션 분포 (최근 데이터)
    if not weights.empty:
      recent_weights = weights.iloc[-1].dropna()

      # 포지션이 있는 경우에만 표시
      if len(recent_weights) > 0:
        long_positions = recent_weights[recent_weights > 0]
        short_positions = recent_weights[recent_weights < 0]

        all_positions = pd.concat(
            [long_positions, short_positions]).sort_values()

        if len(all_positions) > 0:
          colors = ['green' if x > 0 else 'red' for x in all_positions.values]

          axes[1, 1].barh(range(len(all_positions)), all_positions.values,
                          color=colors, alpha=0.7)
          axes[1, 1].set_yticks(range(len(all_positions)))
          axes[1, 1].set_yticklabels(all_positions.index)
          axes[1, 1].set_title('Current Portfolio Positions')
          axes[1, 1].set_xlabel('Weight')
          axes[1, 1].grid(True, alpha=0.3)
        else:
          axes[1, 1].text(0.5, 0.5, 'No current positions',
                          ha='center', va='center',
                          transform=axes[1, 1].transAxes)
          axes[1, 1].set_title('Current Portfolio Positions')
      else:
        axes[1, 1].text(0.5, 0.5, 'No current positions',
                        ha='center', va='center',
                        transform=axes[1, 1].transAxes)
        axes[1, 1].set_title('Current Portfolio Positions')

    plt.tight_layout()
    plt.show()


# 실행 예시
if __name__ == "__main__":
  # 전략 인스턴스 생성
  strategy = TimeSeriesMomentumStrategy(
      lookback_periods=[21, 63, 126, 252],  # 1M, 3M, 6M, 12M
      vol_window=63,  # 3개월 변동성 윈도우
      target_vol=0.15,  # 15% 목표 변동성
      max_weight=0.1  # 개별 종목 최대 10% 비중
  )

  # 현재 확실히 거래 중인 나스닥100 주요 종목들 (검증된 리스트)
  tickers = [
    # 메가캡 기술주 (확실한 종목들)
    'AAPL', 'MSFT', 'NVDA', 'GOOGL', 'GOOG', 'AMZN', 'META', 'TSLA', 'AVGO',
    'COST',

    # 대형 기술 (검증된 종목들)
    'NFLX', 'ADBE', 'CRM', 'ORCL', 'CSCO', 'INTC', 'AMD', 'QCOM', 'TXN', 'INTU',
    'PLTR', 'PANW', 'CRWD', 'SNPS', 'CDNS', 'FTNT', 'DDOG', 'ZS',

    # 클라우드 & 소프트웨어 (검증된 종목들)
    'WDAY', 'OKTA', 'NET', 'SNOW', 'ZM', 'DOCU', 'VEEV',

    # 바이오테크 & 헬스케어 (검증된 종목들)
    'AMGN', 'GILD', 'REGN', 'VRTX', 'BIIB', 'ILMN', 'MRNA', 'DXCM', 'INCY',
    'BMRN',

    # 소비재 & 서비스 (검증된 종목들)
    'PEP', 'SBUX', 'MDLZ', 'NTES', 'JD', 'BIDU', 'MELI', 'LULU', 'ROST', 'DLTR',

    # 통신 & 미디어 (검증된 종목들)
    'CHTR', 'CMCSA', 'TMUS', 'EA', 'NDAQ', 'VRSK', 'FAST',

    # 반도체 (검증된 종목들)
    'MRVL', 'LRCX', 'KLAC', 'AMAT', 'MU', 'ADI', 'MCHP', 'ON', 'SWKS', 'NXPI',

    # 기타 산업 (검증된 종목들)
    'ISRG', 'HON', 'ADP', 'PAYX', 'CPRT', 'PCAR', 'CTAS', 'ORLY', 'VRSN',
    'EBAY',

    # 추가 안정 종목들 (검증된 종목들)
    'ABNB', 'UBER', 'DASH', 'PYPL', 'TTWO', 'MNST'
  ]

  print("=== Time Series Momentum Strategy Backtest ===")

  # 테스트 모드: 작은 종목 세트로 먼저 테스트
  test_mode = True  # True로 설정하면 소수 종목으로 테스트

  if test_mode:
    # 확실히 작동하는 주요 종목들만 (테스트용)
    tickers = [
      'AAPL', 'MSFT', 'NVDA', 'GOOGL', 'AMZN', 'META', 'TSLA', 'NFLX', 'ADBE',
      'CRM',
      'ORCL', 'CSCO', 'INTC', 'AMD', 'QCOM', 'COST', 'PEP', 'AVGO', 'TXN',
      'INTU'
    ]
    print(f"🧪 TEST MODE: Using {len(tickers)} verified stocks")
  else:
    # 전체 나스닥100 종목들 (검증된 리스트)
    print(f"🚀 FULL MODE: Using {len(tickers)} NASDAQ-100 stocks")

  print(f"Lookback periods: {strategy.lookback_periods} days")
  print(f"Target volatility: {strategy.target_vol:.1%}")

  # 데이터 다운로드 및 백테스트
  try:
    print("\n1. Downloading data...")
    prices = strategy.download_data(tickers, start_date='2020-01-01')

    if prices.empty:
      print("❌ Failed to download sufficient data.")
      if test_mode:
        print("Even test mode failed. Please check:")
        print("  - Internet connection")
        print("  - yfinance library version: pip install --upgrade yfinance")
      else:
        print("Try setting test_mode = True in the code for debugging")
    else:
      print(
        f"✅ Data download successful: {prices.shape[1]} stocks, {len(prices)} days")

      print("\n2. Running backtest...")
      results = strategy.backtest_strategy(prices)

      if results is None:
        print("❌ Backtest failed. Check data quality and parameters.")
      else:
        print("✅ Backtest completed successfully!")

        # 성과 지표 출력
        print("\n=== Performance Metrics ===")
        metrics = strategy.calculate_performance_metrics(
            results['portfolio_returns'])
        for key, value in metrics.items():
          print(f"{key}: {value}")

        # 결과 시각화
        print("\n3. Generating charts...")
        strategy.plot_results(results)

        # 최근 포지션 출력
        print("\n=== Current Portfolio Positions ===")
        current_weights = results['weights'].iloc[-1].dropna()

        if not current_weights.empty:
          current_weights = current_weights.sort_values(ascending=False)

          print("Long Positions:")
          long_pos = current_weights[current_weights > 0]
          if not long_pos.empty:
            for ticker, weight in long_pos.items():
              print(f"  {ticker}: {weight:.2%}")
          else:
            print("  No long positions")

          print("\nShort Positions:")
          short_pos = current_weights[current_weights < 0]
          if not short_pos.empty:
            for ticker, weight in short_pos.items():
              print(f"  {ticker}: {weight:.2%}")
          else:
            print("  No short positions")
        else:
          print("No current positions")

        if test_mode:
          print(
            "\n💡 Test successful! Set test_mode = False to run with full universe")

  except Exception as e:
    print(f"❌ Error occurred: {e}")
    print("\nTroubleshooting steps:")
    print("1. Update yfinance: pip install --upgrade yfinance")
    print("2. Check internet connection")
    print("3. Try with test_mode = True")
    print("4. Restart Python kernel/session")
    import traceback

    traceback.print_exc()
