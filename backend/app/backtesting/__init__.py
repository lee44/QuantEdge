"""Offline backtesting components; this package never talks to a broker."""

from app.backtesting.engine import BacktestConfig, BacktestResult, BacktestEngine

__all__ = ["BacktestConfig", "BacktestResult", "BacktestEngine"]
