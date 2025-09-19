import os
import warnings
from datetime import datetime

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yfinance as yf

warnings.filterwarnings('ignore')


class SimpleMomentumStrategy:
  """
  Simple Long-Only Momentum Strategy

  핵심 아이디어:
  1. 복잡한 Long/Short 제거 → Long-Only
  2. 단순한 모멘텀 신호 (3개월, 12개월)
  3. 월 1회 리밸런싱으로 거래비용 절약
  4. 상위 20-30% 종목만 동일비중 투자
  """

  def __init__(self, short_momentum=63, long_momentum=252,
      top_pct=0.3, rebalance_freq='M'):
    """
    Parameters:
    - short_momentum: 단기 모멘텀 기간 (3개월)
    - long_momentum: 장기 모멘텀 기간 (12개월)
    - top_pct: 상위 몇 %만 선택 (30%)
    - rebalance_freq: 리밸런싱 주기 ('M'=월, 'W'=주)
    """
    self.short_momentum = short_momentum
    self.long_momentum = long_momentum
    self.top_pct = top_pct
    self.rebalance_freq = rebalance_freq

    # report 폴더 생성
    self.report_dir = "report"
    if not os.path.exists(self.report_dir):
      os.makedirs(self.report_dir)
      print(f"📁 Created report directory: {self.report_dir}")

  def download_data(self, tickers, start_date='2015-01-01',
      end_date='2024-12-31'):
    """주가 데이터 다운로드"""
    print(
      f"Downloading data for {len(tickers)} tickers ({start_date} to {end_date})")

    try:
      # 데이터 다운로드
      raw_data = yf.download(tickers, start=start_date, end=end_date,
                             progress=True)

      # 데이터 구조 확인 및 처리
      if raw_data.empty:
        print("❌ No data downloaded")
        return pd.DataFrame()

      # 다양한 데이터 구조에 대응
      if isinstance(raw_data.columns, pd.MultiIndex):
        # MultiIndex인 경우 (여러 종목)
        if 'Adj Close' in raw_data.columns.get_level_values(0):
          data = raw_data['Adj Close']
        elif 'Close' in raw_data.columns.get_level_values(0):
          data = raw_data['Close']
        else:
          print("❌ No price data found in downloaded data")
          return pd.DataFrame()
      else:
        # 단일 인덱스인 경우 (단일 종목이거나 다른 구조)
        if len(tickers) == 1:
          # 단일 종목인 경우
          if 'Adj Close' in raw_data.columns:
            data = raw_data[['Adj Close']].copy()
            data.columns = tickers
          elif 'Close' in raw_data.columns:
            data = raw_data[['Close']].copy()
            data.columns = tickers
          else:
            print("❌ No price data found for single ticker")
            return pd.DataFrame()
        else:
          # 예상치 못한 구조
          print(f"❌ Unexpected data structure: {raw_data.columns}")
          return pd.DataFrame()

    except Exception as e:
      print(f"Error downloading data: {e}")
      # 개별 다운로드 시도
      print("Trying individual ticker download...")
      return self._download_individual_tickers(tickers, start_date, end_date)

    # 데이터 정리
    print(f"Raw data shape: {data.shape}")
    min_required_days = max(self.short_momentum, self.long_momentum) + 50
    valid_tickers = []

    for ticker in data.columns:
      ticker_data = data[ticker].dropna()
      if len(ticker_data) >= min_required_days:
        valid_tickers.append(ticker)
      else:
        print(f"Removing {ticker}: insufficient data ({len(ticker_data)} days)")

    if valid_tickers:
      data = data[valid_tickers]
      # 70% 이상 데이터가 있는 날짜만 유지
      data = data.dropna(thresh=int(len(valid_tickers) * 0.7))
      print(f"✅ Final data: {data.shape[1]} stocks, {len(data)} days")

      if len(data) > 0:
        print(f"Date range: {data.index[0]} to {data.index[-1]}")
      else:
        print("❌ No valid data after cleaning!")
        return pd.DataFrame()
    else:
      print("❌ No valid tickers found!")
      return pd.DataFrame()

    return data

  def _download_individual_tickers(self, tickers, start_date, end_date):
    """개별 종목 다운로드 (fallback)"""
    print("Downloading tickers individually...")
    data_dict = {}

    for ticker in tickers:
      try:
        ticker_data = yf.download(ticker, start=start_date, end=end_date,
                                  progress=False)
        if not ticker_data.empty:
          if 'Adj Close' in ticker_data.columns:
            data_dict[ticker] = ticker_data['Adj Close']
          elif 'Close' in ticker_data.columns:
            data_dict[ticker] = ticker_data['Close']
          print(f"✅ {ticker}: {len(ticker_data)} days")
        else:
          print(f"❌ {ticker}: No data")
      except Exception as e:
        print(f"❌ {ticker}: {e}")

    if data_dict:
      data = pd.DataFrame(data_dict)
      print(f"Individual download completed: {len(data_dict)} stocks")
      return data
    else:
      print("❌ Individual download failed")
      return pd.DataFrame()

  def calculate_simple_momentum(self, prices):
    """단순 모멘텀 점수 계산"""
    # 3개월 수익률
    short_returns = (prices / prices.shift(self.short_momentum) - 1)

    # 12개월 수익률
    long_returns = (prices / prices.shift(self.long_momentum) - 1)

    # 단순 평균 (동일 가중치)
    momentum_scores = (short_returns + long_returns) / 2

    return momentum_scores.dropna()

  def calculate_equal_weight_portfolio(self, momentum_scores):
    """상위 종목 동일비중 포트폴리오"""

    # 리밸런싱 날짜 (월말 기준)
    rebalance_dates = momentum_scores.resample(self.rebalance_freq).last().index

    weights = pd.DataFrame(0, index=momentum_scores.index,
                           columns=momentum_scores.columns)

    for date in rebalance_dates:
      if date not in momentum_scores.index:
        continue

      # 현재 날짜의 모멘텀 점수
      current_scores = momentum_scores.loc[date].dropna()

      if len(current_scores) == 0:
        continue

      # 상위 30% 선택
      n_select = max(1, int(len(current_scores) * self.top_pct))
      top_stocks = current_scores.nlargest(n_select).index

      # 다음 리밸런싱까지 동일 비중으로 설정
      next_rebalance_idx = rebalance_dates.get_loc(date) + 1
      if next_rebalance_idx < len(rebalance_dates):
        end_date = rebalance_dates[next_rebalance_idx]
      else:
        end_date = momentum_scores.index[-1]

      # 해당 기간에 동일 비중 할당
      period_mask = (momentum_scores.index >= date) & (
            momentum_scores.index <= end_date)
      equal_weight = 1.0 / len(top_stocks)

      for stock in top_stocks:
        weights.loc[period_mask, stock] = equal_weight

    return weights

  def backtest_strategy(self, prices):
    """백테스트 실행"""
    if prices.empty:
      print("❌ No price data provided!")
      return None

    print("Calculating momentum scores...")
    momentum_scores = self.calculate_simple_momentum(prices)

    if momentum_scores.empty:
      print("❌ Could not calculate momentum scores!")
      return None

    print("Calculating portfolio weights...")
    weights = self.calculate_equal_weight_portfolio(momentum_scores)

    print("Calculating returns...")
    daily_returns = prices.pct_change()

    # 포트폴리오 수익률
    portfolio_returns = (weights.shift(1) * daily_returns).sum(axis=1)
    portfolio_returns = portfolio_returns.dropna()

    # Buy & Hold 벤치마크 (동일비중)
    buy_hold_returns = daily_returns.mean(axis=1).dropna()

    if portfolio_returns.empty:
      print("❌ Could not calculate portfolio returns!")
      return None

    return {
      'portfolio_returns': portfolio_returns,
      'buy_hold_returns': buy_hold_returns,
      'weights': weights,
      'momentum_scores': momentum_scores,
      'prices': prices
    }

  def calculate_performance_metrics(self, returns, label="Strategy"):
    """성과 지표 계산"""
    total_return = (1 + returns).prod() - 1
    annual_return = (1 + returns.mean()) ** 252 - 1
    annual_vol = returns.std() * np.sqrt(252)
    sharpe_ratio = annual_return / annual_vol if annual_vol > 0 else 0

    # 최대 낙폭
    cumulative = (1 + returns).cumprod()
    rolling_max = cumulative.expanding().max()
    drawdown = (cumulative - rolling_max) / rolling_max
    max_drawdown = drawdown.min()

    # 기타 지표
    calmar_ratio = annual_return / abs(max_drawdown) if max_drawdown != 0 else 0
    win_rate = (returns > 0).mean()

    # 연도별 수익률
    yearly_returns = returns.resample('Y').apply(lambda x: (1 + x).prod() - 1)

    return {
      'label': label,
      'total_return': total_return,
      'annual_return': annual_return,
      'annual_vol': annual_vol,
      'sharpe_ratio': sharpe_ratio,
      'max_drawdown': max_drawdown,
      'calmar_ratio': calmar_ratio,
      'win_rate': win_rate,
      'yearly_returns': yearly_returns,
      'trading_days': len(returns)
    }

  def analyze_individual_stocks(self, results):
    """개별 종목 성과 분석"""
    prices = results['prices']
    weights = results['weights']
    portfolio_returns = results['portfolio_returns']

    stock_analysis = {}
    daily_returns = prices.pct_change().dropna()

    for ticker in prices.columns:
      # 기본 수익률 정보
      ticker_returns = daily_returns[ticker].dropna()
      ticker_prices = prices[ticker].dropna()
      ticker_weights = weights[ticker]

      # 선택된 기간 분석
      selected_days = (ticker_weights > 0).sum()
      total_days = len(ticker_weights)
      selection_rate = selected_days / total_days if total_days > 0 else 0

      # 개별 종목 성과 지표
      total_return = (
            ticker_prices.iloc[-1] / ticker_prices.iloc[0] - 1) if len(
        ticker_prices) > 0 else 0
      annual_return = (1 + ticker_returns.mean()) ** 252 - 1 if len(
        ticker_returns) > 0 else 0
      volatility = ticker_returns.std() * np.sqrt(252) if len(
        ticker_returns) > 0 else 0
      sharpe = annual_return / volatility if volatility > 0 else 0

      # 최대 낙폭
      ticker_cumulative = (1 + ticker_returns).cumprod()
      if len(ticker_cumulative) > 0:
        rolling_max = ticker_cumulative.expanding().max()
        drawdown = (ticker_cumulative - rolling_max) / rolling_max
        max_drawdown = drawdown.min()
      else:
        max_drawdown = 0

      # 포트폴리오 기여도 계산
      if len(ticker_weights) > 0 and len(ticker_returns) > 0:
        # 공통 날짜 찾기
        common_dates = ticker_weights.index.intersection(ticker_returns.index)
        if len(common_dates) > 0:
          aligned_weights = ticker_weights.loc[common_dates]
          aligned_returns = ticker_returns.loc[common_dates]

          # 기여도 = 가중치 * 수익률
          contribution = (aligned_weights.shift(1) * aligned_returns).dropna()
          total_contribution = contribution.sum()

          # 전체 포트폴리오 수익률 대비 비중
          portfolio_total_return = portfolio_returns.sum() if len(
            portfolio_returns) > 0 else 0
          contribution_pct = (
                total_contribution / portfolio_total_return * 100) if portfolio_total_return != 0 else 0
        else:
          total_contribution = 0
          contribution_pct = 0
      else:
        total_contribution = 0
        contribution_pct = 0

      # 평균 가중치 (선택되었을 때)
      avg_weight_when_selected = ticker_weights[
        ticker_weights > 0].mean() if selected_days > 0 else 0

      stock_analysis[ticker] = {
        'total_return': total_return,
        'annual_return': annual_return,
        'volatility': volatility,
        'sharpe_ratio': sharpe,
        'max_drawdown': max_drawdown,
        'selection_days': selected_days,
        'selection_rate': selection_rate,
        'avg_weight': avg_weight_when_selected,
        'contribution': total_contribution,
        'contribution_pct': contribution_pct
      }

    return pd.DataFrame(stock_analysis).T

  def generate_comparison_report(self, results):
    """비교 리포트 생성 (종목별 분석 포함)"""

    # 파일명에 타임스탬프 추가
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = os.path.join(self.report_dir,
                            f"simple_momentum_report_{timestamp}.txt")

    # 성과 계산
    strategy_metrics = self.calculate_performance_metrics(
        results['portfolio_returns'], "Momentum Strategy")
    buyhold_metrics = self.calculate_performance_metrics(
        results['buy_hold_returns'], "Buy & Hold")

    # 개별 종목 분석
    stock_analysis = self.analyze_individual_stocks(results)

    with open(filename, 'w', encoding='utf-8') as f:
      f.write("=" * 80 + "\n")
      f.write("Simple Long-Only Momentum Strategy Report\n")
      f.write("=" * 80 + "\n")
      f.write(
        f"Report Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
      f.write(
        f"Period: {results['portfolio_returns'].index[0].strftime('%Y-%m-%d')} to {results['portfolio_returns'].index[-1].strftime('%Y-%m-%d')}\n\n")

      # 전략 설정
      f.write("STRATEGY PARAMETERS\n")
      f.write("-" * 40 + "\n")
      f.write(f"Short Momentum: {self.short_momentum} days (3 months)\n")
      f.write(f"Long Momentum: {self.long_momentum} days (12 months)\n")
      f.write(f"Top Selection: {self.top_pct:.0%} of universe\n")
      f.write(f"Rebalancing: {self.rebalance_freq} (Monthly)\n")
      f.write(f"Strategy Type: Long-Only Equal Weight\n")
      f.write(f"Total Stocks in Universe: {len(stock_analysis)}\n\n")

      # 성과 비교
      f.write("PERFORMANCE COMPARISON\n")
      f.write("-" * 80 + "\n")
      f.write(
        f"{'Metric':<20} {'Momentum Strategy':<20} {'Buy & Hold':<20} {'Difference':<15}\n")
      f.write("-" * 80 + "\n")

      metrics_to_compare = [
        ('Total Return', 'total_return', '{:.2%}'),
        ('Annual Return', 'annual_return', '{:.2%}'),
        ('Annual Volatility', 'annual_vol', '{:.2%}'),
        ('Sharpe Ratio', 'sharpe_ratio', '{:.3f}'),
        ('Max Drawdown', 'max_drawdown', '{:.2%}'),
        ('Win Rate', 'win_rate', '{:.2%}')
      ]

      for name, key, fmt in metrics_to_compare:
        strategy_val = strategy_metrics[key]
        buyhold_val = buyhold_metrics[key]
        diff = strategy_val - buyhold_val

        f.write(
          f"{name:<20} {fmt.format(strategy_val):<20} {fmt.format(buyhold_val):<20} {fmt.format(diff):<15}\n")

      f.write("\n")

      # 연도별 비교
      f.write("YEARLY PERFORMANCE COMPARISON\n")
      f.write("-" * 60 + "\n")
      f.write(
        f"{'Year':<8} {'Strategy':<15} {'Buy & Hold':<15} {'Difference':<15}\n")
      f.write("-" * 60 + "\n")

      for year in strategy_metrics['yearly_returns'].index:
        strategy_year = strategy_metrics['yearly_returns'].loc[year]
        buyhold_year = buyhold_metrics['yearly_returns'].loc[year] if year in \
                                                                      buyhold_metrics[
                                                                        'yearly_returns'].index else 0
        diff = strategy_year - buyhold_year

        f.write(
          f"{year.year:<8} {strategy_year:<15.2%} {buyhold_year:<15.2%} {diff:<15.2%}\n")

      f.write("\n")

      # 개별 종목 성과 분석
      f.write("INDIVIDUAL STOCK PERFORMANCE ANALYSIS\n")
      f.write("=" * 80 + "\n")

      # 성과순으로 정렬
      stock_analysis_sorted = stock_analysis.sort_values('contribution_pct',
                                                         ascending=False)

      f.write("Top Performers (by Contribution to Portfolio)\n")
      f.write("-" * 80 + "\n")
      f.write(
        f"{'Ticker':<8} {'Total Ret':<10} {'Annual Ret':<11} {'Sharpe':<8} {'Max DD':<8} {'Selection':<10} {'Contrib %':<10}\n")
      f.write("-" * 80 + "\n")

      # 상위 15개 종목
      for ticker in stock_analysis_sorted.head(15).index:
        row = stock_analysis_sorted.loc[ticker]
        f.write(
          f"{ticker:<8} {row['total_return']:<10.1%} {row['annual_return']:<11.1%} "
          f"{row['sharpe_ratio']:<8.2f} {row['max_drawdown']:<8.1%} "
          f"{row['selection_rate']:<10.1%} {row['contribution_pct']:<10.1f}%\n")

      f.write("\n")

      # 선택 빈도순 분석
      stock_selection_sorted = stock_analysis.sort_values('selection_rate',
                                                          ascending=False)

      f.write("Most Frequently Selected Stocks\n")
      f.write("-" * 80 + "\n")
      f.write(
        f"{'Ticker':<8} {'Selection Rate':<15} {'Avg Weight':<12} {'Days Selected':<12} {'Annual Ret':<12}\n")
      f.write("-" * 80 + "\n")

      for ticker in stock_selection_sorted.head(10).index:
        row = stock_selection_sorted.loc[ticker]
        f.write(
          f"{ticker:<8} {row['selection_rate']:<15.1%} {row['avg_weight']:<12.1%} "
          f"{row['selection_days']:<12.0f} {row['annual_return']:<12.1%}\n")

      f.write("\n")

      # 개별 종목 상세 통계
      f.write("COMPLETE STOCK STATISTICS\n")
      f.write("-" * 120 + "\n")
      f.write(
        f"{'Ticker':<8} {'Total Ret':<10} {'Annual Ret':<11} {'Volatility':<11} {'Sharpe':<8} "
        f"{'Max DD':<8} {'Select Rate':<12} {'Contrib %':<10}\n")
      f.write("-" * 120 + "\n")

      # 알파벳순으로 모든 종목 출력
      for ticker in sorted(stock_analysis.index):
        row = stock_analysis.loc[ticker]
        f.write(
          f"{ticker:<8} {row['total_return']:<10.1%} {row['annual_return']:<11.1%} "
          f"{row['volatility']:<11.1%} {row['sharpe_ratio']:<8.2f} {row['max_drawdown']:<8.1%} "
          f"{row['selection_rate']:<12.1%} {row['contribution_pct']:<10.1f}%\n")

      f.write("\n")

      # 전략 효과성 분석
      f.write("STRATEGY EFFECTIVENESS ANALYSIS\n")
      f.write("-" * 60 + "\n")

      # 선택 빈도와 성과의 상관관계
      selection_performance_corr = stock_analysis['selection_rate'].corr(
          stock_analysis['annual_return'])
      f.write(
        f"Selection Frequency vs Performance Correlation: {selection_performance_corr:.3f}\n")

      # 가장 도움이 된 종목 vs 가장 해가 된 종목
      best_contributor = stock_analysis_sorted.iloc[0]
      worst_contributor = stock_analysis_sorted.iloc[-1]

      f.write(
        f"\nBest Contributor: {stock_analysis_sorted.index[0]} ({best_contributor['contribution_pct']:.1f}%)\n")
      f.write(
        f"Worst Contributor: {stock_analysis_sorted.index[-1]} ({worst_contributor['contribution_pct']:.1f}%)\n")

      # 선택 다양성
      avg_selection_rate = stock_analysis['selection_rate'].mean()
      f.write(f"\nAverage Selection Rate: {avg_selection_rate:.1%}\n")
      f.write(
        f"Selection Diversity (std): {stock_analysis['selection_rate'].std():.1%}\n")

      f.write("\n" + "=" * 80 + "\n")
      f.write("END OF REPORT\n")
      f.write("=" * 80 + "\n")

    print(f"✅ Comprehensive report with stock analysis saved to: {filename}")
    return strategy_metrics, buyhold_metrics

  def plot_comparison(self, results):
    """전략 vs Buy&Hold 비교 차트"""
    portfolio_returns = results['portfolio_returns']
    buyhold_returns = results['buy_hold_returns']

    # 공통 날짜
    common_dates = portfolio_returns.index.intersection(buyhold_returns.index)
    portfolio_aligned = portfolio_returns.loc[common_dates]
    buyhold_aligned = buyhold_returns.loc[common_dates]

    # 누적 수익률
    portfolio_cumulative = (1 + portfolio_aligned).cumprod()
    buyhold_cumulative = (1 + buyhold_aligned).cumprod()

    fig, axes = plt.subplots(2, 2, figsize=(15, 10))

    # 1. 누적 수익률 비교
    axes[0, 0].plot(portfolio_cumulative.index, portfolio_cumulative.values,
                    label='Momentum Strategy', linewidth=2, color='blue')
    axes[0, 0].plot(buyhold_cumulative.index, buyhold_cumulative.values,
                    label='Buy & Hold', linewidth=2, color='orange')
    axes[0, 0].set_title('Cumulative Returns Comparison')
    axes[0, 0].legend()
    axes[0, 0].grid(True, alpha=0.3)

    # 2. 연도별 수익률 비교
    yearly_strategy = portfolio_aligned.resample('Y').apply(
      lambda x: (1 + x).prod() - 1)
    yearly_buyhold = buyhold_aligned.resample('Y').apply(
      lambda x: (1 + x).prod() - 1)

    years = yearly_strategy.index.year
    x_pos = np.arange(len(years))

    axes[0, 1].bar(x_pos - 0.2, yearly_strategy.values, 0.4, label='Strategy',
                   alpha=0.8, color='blue')
    axes[0, 1].bar(x_pos + 0.2, yearly_buyhold.values, 0.4, label='Buy & Hold',
                   alpha=0.8, color='orange')
    axes[0, 1].set_xlabel('Year')
    axes[0, 1].set_ylabel('Annual Return')
    axes[0, 1].set_title('Annual Returns Comparison')
    axes[0, 1].set_xticks(x_pos)
    axes[0, 1].set_xticklabels(years)
    axes[0, 1].legend()
    axes[0, 1].grid(True, alpha=0.3)

    # 3. 드로우다운 비교
    portfolio_cum = (1 + portfolio_aligned).cumprod()
    portfolio_dd = (portfolio_cum / portfolio_cum.expanding().max() - 1)

    buyhold_cum = (1 + buyhold_aligned).cumprod()
    buyhold_dd = (buyhold_cum / buyhold_cum.expanding().max() - 1)

    axes[1, 0].fill_between(portfolio_dd.index, portfolio_dd.values, 0,
                            alpha=0.3, color='blue', label='Strategy DD')
    axes[1, 0].fill_between(buyhold_dd.index, buyhold_dd.values, 0,
                            alpha=0.3, color='orange', label='Buy&Hold DD')
    axes[1, 0].set_title('Drawdown Comparison')
    axes[1, 0].legend()
    axes[1, 0].grid(True, alpha=0.3)

    # 4. 월별 수익률 분포
    monthly_strategy = portfolio_aligned.resample('M').apply(
      lambda x: (1 + x).prod() - 1)
    monthly_buyhold = buyhold_aligned.resample('M').apply(
      lambda x: (1 + x).prod() - 1)

    axes[1, 1].hist(monthly_strategy.values, bins=20, alpha=0.7,
                    label='Strategy', color='blue')
    axes[1, 1].hist(monthly_buyhold.values, bins=20, alpha=0.7,
                    label='Buy & Hold', color='orange')
    axes[1, 1].set_xlabel('Monthly Return')
    axes[1, 1].set_ylabel('Frequency')
    axes[1, 1].set_title('Monthly Returns Distribution')
    axes[1, 1].legend()
    axes[1, 1].grid(True, alpha=0.3)

    plt.tight_layout()

    # 차트를 report 폴더에 저장
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    chart_filename = os.path.join(self.report_dir,
                                  f"momentum_strategy_chart_{timestamp}.png")
    plt.savefig(chart_filename, dpi=300, bbox_inches='tight')
    print(f"✅ Chart saved to: {chart_filename}")

    plt.show()


if __name__ == "__main__":
  # 단순 전략 인스턴스 생성
  strategy = SimpleMomentumStrategy(
      short_momentum=63,  # 3개월
      long_momentum=252,  # 12개월
      top_pct=0.3,  # 상위 30%
      rebalance_freq='M'  # 월 1회
  )

  print("=== Simple Long-Only Momentum Strategy ===")

  # 확실히 안정적인 대형주들만 선택 (데이터 문제 최소화)
  tickers = [
    # 메가캡 기술주 (가장 안정적)
    'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META', 'TSLA', 'NVDA', 'NFLX', 'ADBE',
    # 대형 기술주
    'CRM', 'ORCL', 'CSCO', 'INTC', 'AMD', 'QCOM', 'AVGO', 'TXN', 'INTU',
    # 기타 안정적인 대형주
    'COST', 'PEP', 'AMGN', 'GILD', 'ISRG', 'LRCX', 'MU', 'DXCM', 'BIIB'
  ]

  print(f"Universe: {len(tickers)} NASDAQ large-caps")
  print(f"Strategy: Long-only, top {strategy.top_pct:.0%} momentum stocks")
  print(f"Rebalancing: Monthly")
  print(f"Period: 2015-2024")
  print(f"Results will be saved to: {strategy.report_dir}/")

  try:
    print("\n1. Downloading data...")
    prices = strategy.download_data(tickers)

    if prices.empty:
      print("❌ Failed to download data")
      print("\nTrying with smaller, more reliable ticker set...")
      # 더 작은 세트로 재시도
      safe_tickers = ['AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META', 'TSLA', 'NVDA',
                      'NFLX']
      prices = strategy.download_data(safe_tickers)

    if prices.empty:
      print("❌ All download attempts failed")
      print("Please check:")
      print("  - Internet connection")
      print("  - yfinance library: pip install --upgrade yfinance")
      exit()
    else:
      print("\n2. Running simple backtest...")
      results = strategy.backtest_strategy(prices)

      if results is None:
        print("❌ Backtest failed")
      else:
        print("✅ Backtest completed!")

        # 성과 비교
        print("\n3. Generating performance comparison...")
        strategy_metrics, buyhold_metrics = strategy.generate_comparison_report(
          results)

        # 콘솔 출력
        print(f"\n=== QUICK COMPARISON ===")
        print(f"{'Metric':<20} {'Strategy':<15} {'Buy & Hold':<15}")
        print("-" * 50)
        print(
          f"{'Total Return':<20} {strategy_metrics['total_return']:<15.2%} {buyhold_metrics['total_return']:<15.2%}")
        print(
          f"{'Annual Return':<20} {strategy_metrics['annual_return']:<15.2%} {buyhold_metrics['annual_return']:<15.2%}")
        print(
          f"{'Sharpe Ratio':<20} {strategy_metrics['sharpe_ratio']:<15.3f} {buyhold_metrics['sharpe_ratio']:<15.3f}")
        print(
          f"{'Max Drawdown':<20} {strategy_metrics['max_drawdown']:<15.2%} {buyhold_metrics['max_drawdown']:<15.2%}")

        # 차트 생성
        print("\n4. Generating comparison charts...")
        strategy.plot_comparison(results)

        # 결론
        if strategy_metrics['annual_return'] > buyhold_metrics['annual_return']:
          print(
            f"\n✅ Strategy OUTPERFORMS Buy & Hold by {(strategy_metrics['annual_return'] - buyhold_metrics['annual_return']):.2%} annually")
        else:
          print(
            f"\n❌ Strategy UNDERPERFORMS Buy & Hold by {(buyhold_metrics['annual_return'] - strategy_metrics['annual_return']):.2%} annually")

        print(f"\n📁 All results saved to: {strategy.report_dir}/")

  except Exception as e:
    print(f"❌ Error: {e}")
    print("\nTroubleshooting steps:")
    print("1. Update yfinance: pip install --upgrade yfinance")
    print("2. Check internet connection")
    print("3. Try running with fewer tickers")
    import traceback

    traceback.print_exc()
