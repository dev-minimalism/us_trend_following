# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

A NASDAQ large-cap momentum strategy: two standalone backtest scripts plus a long-running bot that sends monthly portfolio signals over Telegram. Prices come from `yfinance`. Code comments and some user-facing strings are in Korean.

## Commands

```bash
pip install -r requirements.txt   # note: a raw `pip freeze` that includes unrelated system packages (koji, fedora_messaging, ...); the real deps are yfinance, pandas, numpy, matplotlib, seaborn, pytz, python-telegram-bot

# Live signal bot (runs forever, checks every 4h; Ctrl+C to stop)
export US_TREND_FOLLOW_TELEGRAM_BOT_TOKEN=...
export US_TREND_FOLLOW_CHAT_ID=...
python us_trend_following.py

# Backtests (print to stdout; *_full also writes reports/charts to report/)
python us_trend_following_backtest_full.py
python us_trend_following_backtest.py
```

There are no tests, linter, or build step. Run everything from the repo root: `logger/logger.py` opens `./log/us_trend_follow.log` with a relative path when it is imported, before `ensure_log_directory()` runs, and the strategies create `report/` relative to the working directory.

## Architecture

- **`us_trend_following_backtest_full.py` → `SimpleMomentumStrategy`**: the strategy the live bot is based on. Momentum score = mean of 63-day and 252-day returns. On each `resample(rebalance_freq)` date (monthly by default) it picks the top 30% by score and gives them equal weight until the next rebalance. Returns are computed as `weights.shift(1) * daily_returns` (no look-ahead) and compared against an equal-weight buy-and-hold of the same universe. Covers 2015–2024 and writes a text report and PNG charts into `report/` (gitignored).
- **`us_trend_following_backtest.py` → `TimeSeriesMomentumStrategy`**: a separate, earlier experiment. It uses multi-timeframe momentum (21/63/126/252 days), volatility scaling to a 15% target vol, a 10% per-name cap, and both long and short positions. The live bot does not use it. A hardcoded `test_mode = True` in `__main__` switches it to a 20-ticker subset.
- **`us_trend_following.py` → `SimpleMomentumSignals`**: the live bot. It reimplements the `_full` scoring and selection on its own (it does not import the backtest) for the latest day only. `monitor_signals()` is an asyncio loop that sends a heartbeat every 4h. On a Friday that falls in the last ~8 days of the month it downloads ~450 days of data, sends the top-30% portfolio to Telegram, and writes `report/monthly_signals_*.txt`. `last_signal_date` and `current_portfolio` live only in memory, so a restart forgets that this month's signal was already sent.
- **Shared modules** (used only by the live bot): `config/config.py` reads the Telegram env vars, `logger/logger.py` sets up a module-level rotating root logger, and `message/telegram_message.py` exposes the async `send_telegram_message()`, which logs failures instead of raising.

## Keeping things in sync

- The 27-ticker universe and the parameters (63 / 252 / top 30%) are hardcoded in both `us_trend_following.py` and the `__main__` block of `us_trend_following_backtest_full.py`. A change to one has to be copied to the other, or the live signals will no longer match what was backtested.
- The two schedules are not the same: the backtest rebalances on calendar month-end resample dates, while the live bot fires on a late-month Friday.

## Style

2-space indentation throughout, and the backtest scripts use `print` rather than the logger.
