"""Kronos forecast input, calendar, and output boundary checks."""

from datetime import UTC, datetime, timedelta
from io import BytesIO
import json
from unittest.mock import patch

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import app, settings
from app.services import kronos_forecast


def _history() -> list[dict[str, object]]:
    """Build fresh, chronological daily bars without external market data.

    Returns:
        Deterministic test candles.
    """
    end = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return [
        {"t": (end - timedelta(days=39 - index)).isoformat(), "o": 100, "h": 102, "l": 99, "c": 101, "v": 1000}
        for index in range(40)
    ]


def test_calendar_uses_alpaca_sessions_including_holiday_gap() -> None:
    """Use supplied market sessions instead of guessing from weekdays."""
    payload = b'[{"date":"2026-12-24"},{"date":"2026-12-28"},{"date":"2026-12-29"}]'
    with patch("app.services.kronos_forecast.urlopen", return_value=BytesIO(payload)) as open_url:
        sessions = kronos_forecast.alpaca_future_sessions(datetime(2026, 12, 23, tzinfo=UTC).date(), 2, "key", "secret")
    assert [session.date().isoformat() for session in sessions] == ["2026-12-24", "2026-12-28"]
    assert open_url.call_args.args[0].full_url.startswith("https://paper-api.alpaca.markets/v2/calendar?")


def test_calendar_supports_thirty_future_sessions() -> None:
    """Request enough calendar days for a 30-session forecast."""
    after = datetime(2026, 12, 23, tzinfo=UTC).date()
    dates = [{"date": (after + timedelta(days=index)).isoformat()} for index in range(1, 61) if (after + timedelta(days=index)).weekday() < 5]
    with patch("app.services.kronos_forecast.urlopen", return_value=BytesIO(json.dumps(dates).encode())) as open_url:
        sessions = kronos_forecast.alpaca_future_sessions(after, 30, "key", "secret")
    assert len(sessions) == 30
    assert "end=2027-02-21" in open_url.call_args.args[0].full_url


def test_hourly_calendar_uses_session_hours_and_early_close() -> None:
    """Skip observed hours and never forecast outside Alpaca's session times."""
    payload = b'[{"date":"2030-01-02","open":"09:30","close":"13:00"},{"date":"2030-01-03","open":"09:30","close":"16:00"}]'
    after = datetime(2030, 1, 2, 16, 0, tzinfo=UTC)
    with patch("app.services.kronos_forecast.urlopen", return_value=BytesIO(payload)):
        stamps = kronos_forecast.alpaca_future_hours(after, 2, "key", "secret")
    assert stamps == [datetime(2030, 1, 2, 17, 0, tzinfo=UTC), datetime(2030, 1, 3, 15, 0, tzinfo=UTC)]
    assert all(stamp > after for stamp in stamps)


def test_hourly_calendar_skips_current_incomplete_hour(monkeypatch: pytest.MonkeyPatch) -> None:
    """Forecast only future hourly starts after the request time.

    Args:
        monkeypatch: Test replacement fixture.
    """
    class FrozenDateTime(datetime):
        """Hold the request time inside a trading session."""

        @classmethod
        def now(cls, tz=None):
            """Return a fixed UTC instant.

            Args:
                tz: Requested output timezone.
            Returns:
                Current test instant in that timezone.
            """
            instant = datetime(2030, 1, 2, 16, 30, tzinfo=UTC)
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    payload = b'[{"date":"2030-01-02","open":"09:30","close":"13:00"},{"date":"2030-01-03","open":"09:30","close":"16:00"}]'
    monkeypatch.setattr(kronos_forecast, "datetime", FrozenDateTime)
    with patch("app.services.kronos_forecast.urlopen", return_value=BytesIO(payload)):
        stamps = kronos_forecast.alpaca_future_hours(datetime(2030, 1, 2, 15, 0, tzinfo=UTC), 2, "key", "secret")
    assert stamps == [datetime(2030, 1, 2, 17, 0, tzinfo=UTC), datetime(2030, 1, 3, 15, 0, tzinfo=UTC)]


def test_forecast_uses_model_outputs_and_rejects_invalid_candles(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pass true OHLCV history to Kronos and reject malformed predictions."""
    pd = pytest.importorskip("pandas")
    history = _history()
    future = [datetime.fromisoformat(str(history[-1]["t"])) + timedelta(days=1)]

    class FakePredictor:
        """Return a controlled Kronos-compatible dataframe."""

        def predict(self, frame, x_timestamp, y_timestamp, pred_len: int, sample_count: int, verbose: bool):
            """Capture inputs and emit one predicted bar.

            Args:
                frame: OHLCV history.
                x_timestamp: Historical timestamps.
                y_timestamp: Forecast timestamps.
                pred_len: Number of predictions.
                sample_count: Number of sample paths.
                verbose: Whether to print progress.

            Returns:
                Predicted OHLCV frame.
            """
            assert len(frame) == len(x_timestamp) == 40
            assert len(y_timestamp) == pred_len == 1
            assert sample_count == 1 and not verbose
            assert frame.iloc[-1]["close"] == 101
            return pd.DataFrame([{"open": 102, "high": 101, "low": 104, "close": 103, "volume": 900}])

    monkeypatch.setattr(kronos_forecast, "_load_predictor", lambda _source: FakePredictor())
    result = kronos_forecast.forecast_bars(history, future, "configured")
    assert result == [{"t": future[0].isoformat().replace("+00:00", "Z"), "o": 102.0, "h": 103.0, "l": 102.0, "c": 103.0, "v": 900.0}]

    history[-1]["c"] = float("nan")
    with pytest.raises(ValueError, match="Invalid Alpaca daily bar values"):
        kronos_forecast.forecast_bars(history, future, "configured")


def test_hourly_model_receives_intraday_timestamps(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pass hourly timestamps through the Kronos prediction boundary.

    Args:
        monkeypatch: Test replacement fixture.
    """
    pd = pytest.importorskip("pandas")
    end = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    history = [
        {"t": (end - timedelta(hours=39 - index)).isoformat(), "o": 100, "h": 102, "l": 99, "c": 101, "v": 1000}
        for index in range(40)
    ]
    future = [end + timedelta(hours=1), end + timedelta(hours=2)]

    class FakePredictor:
        """Check the timestamps received by Kronos."""

        def predict(self, frame, x_timestamp, y_timestamp, pred_len: int, sample_count: int, verbose: bool):
            """Validate hourly inputs and return controlled candles.

            Args:
                frame: OHLCV input frame.
                x_timestamp: Historical timestamps.
                y_timestamp: Forecast timestamps.
                pred_len: Number of forecast candles.
                sample_count: Number of sample paths.
                verbose: Whether progress output is enabled.
            Returns:
                Predicted hourly candles.
            """
            assert frame.iloc[-1]["close"] == 101
            assert list(x_timestamp) == [datetime.fromisoformat(str(bar["t"])) for bar in history]
            assert list(y_timestamp) == future
            assert pred_len == 2 and sample_count == 1 and not verbose
            return pd.DataFrame([{"open": 102, "high": 104, "low": 101, "close": 103, "volume": 900}] * 2)

    monkeypatch.setattr(kronos_forecast, "_load_predictor", lambda _source: FakePredictor())
    result = kronos_forecast.forecast_bars(history, future, "configured", "1h")
    assert [bar["t"] for bar in result] == [stamp.isoformat().replace("+00:00", "Z") for stamp in future]


def test_missing_source_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep model code selection within the operator-configured boundary."""
    monkeypatch.setattr(kronos_forecast, "_predictor", None)
    with pytest.raises(kronos_forecast.KronosUnavailable, match="not configured"):
        kronos_forecast._load_predictor(None)


def test_forecast_endpoint_requires_auth_and_reports_missing_model(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the optional model behind auth and return a clear setup error."""
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{(tmp_path / 'forecast.db').as_posix()}")
    monkeypatch.setattr(settings, "trading_mode", "simulation")
    monkeypatch.setattr(settings, "redis_url", None)
    monkeypatch.setattr(settings, "credential_encryption_key", SecretStr(Fernet.generate_key().decode()))
    monkeypatch.setattr(settings, "kronos_source_dir", None)
    from app.api import router as route_module

    monkeypatch.setattr(route_module, "alpaca_bars", lambda *_args: _history())
    monkeypatch.setattr(route_module, "alpaca_future_sessions", lambda after, steps, *_args: [datetime.combine(after + timedelta(days=index + 1), datetime.min.time(), UTC) for index in range(steps)])
    with TestClient(app) as client:
        path = "/api/v1/assets/AAPL/market/forecast"
        assert client.get(path).status_code == 401
        credentials = {"email": "forecast@example.com", "password": "correct-horse-battery-staple"}
        assert client.post("/api/v1/auth/bootstrap", json=credentials).status_code == 201
        assert client.post("/api/v1/auth/login", json=credentials).status_code == 200
        client.headers["X-CSRF-Token"] = client.cookies["qe_csrf"]
        assert client.put("/api/v1/credentials/alpaca_api_key", json={"value": "test-key"}).status_code == 200
        assert client.put("/api/v1/credentials/alpaca_secret_key", json={"value": "test-secret"}).status_code == 200
        assert client.get(path + "?steps=31").status_code == 422
        assert client.get(path + "?steps=30").status_code == 503
        response = client.get(path)
        assert response.status_code == 503
        assert response.json()["detail"] == "Kronos source is not configured"
        monkeypatch.setattr(settings, "kronos_source_dir", "configured")
        monkeypatch.setattr(route_module, "run_forecast", lambda _history, future, _source, _interval: [
            {"t": future[0].isoformat().replace("+00:00", "Z"), "o": 102, "h": 104, "l": 101, "c": 103, "v": 900}
        ])
        success = client.get(path + "?steps=1")
        assert success.status_code == 200
        assert success.json()["bars"][0]["l"] == 101
        assert success.json()["source"] == "ALPACA_IEX"
        assert success.json()["interval"] == "1d"


def test_hourly_forecast_uses_intraday_history_and_future_timestamps(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep Today inference on hourly candles rather than daily chart history.

    Args:
        tmp_path: Temporary database path.
        monkeypatch: Test replacement fixture.
    """
    from app.api import router as route_module

    monkeypatch.setattr(settings, "database_url", f"sqlite:///{(tmp_path / 'hourly-forecast.db').as_posix()}")
    monkeypatch.setattr(settings, "trading_mode", "simulation")
    monkeypatch.setattr(settings, "redis_url", None)
    monkeypatch.setattr(settings, "credential_encryption_key", SecretStr(Fernet.generate_key().decode()))
    monkeypatch.setattr(settings, "kronos_source_dir", "configured")
    end = datetime.now(UTC).replace(minute=30, second=0, microsecond=0) - timedelta(hours=1)
    history = [
        {"t": (end - timedelta(hours=39 - index)).isoformat(), "o": 100, "h": 102, "l": 99, "c": 101, "v": 1000}
        for index in range(40)
    ]
    future = [end + timedelta(hours=1), end + timedelta(hours=2)]

    def hourly_bars(symbol: str, api_key: str, secret_key: str) -> list[dict[str, object]]:
        """Return controlled hourly history and assert the selected source.

        Args:
            symbol: Requested ticker.
            api_key: Test Alpaca key.
            secret_key: Test Alpaca secret.
        Returns:
            Synthetic hourly candles.
        """
        assert (symbol, api_key, secret_key) == ("AAPL", "test-key", "test-secret")
        return history

    def future_hours(after: datetime, steps: int, api_key: str, secret_key: str) -> list[datetime]:
        """Verify that the hourly calendar starts after observed data.

        Args:
            after: Last observed candle time.
            steps: Requested forecast hours.
            api_key: Test Alpaca key.
            secret_key: Test Alpaca secret.
        Returns:
            Controlled future timestamps.
        """
        assert (after, steps, api_key, secret_key) == (end, 2, "test-key", "test-secret")
        return future

    def predict(observed: list[dict[str, object]], stamps: list[datetime], source: str, interval: str) -> list[dict[str, object]]:
        """Verify that inference receives the hourly data and timestamps.

        Args:
            observed: Candles passed to Kronos.
            stamps: Future timestamps passed to Kronos.
            source: Configured model source.
            interval: Forecast cadence.
        Returns:
            Controlled forecast candles.
        """
        assert observed == history
        assert stamps == future
        assert source == "configured"
        assert interval == "1h"
        return [{"t": stamp.isoformat(), "o": 102, "h": 104, "l": 101, "c": 103, "v": 900} for stamp in stamps]

    monkeypatch.setattr(route_module, "alpaca_hourly_bars", hourly_bars)
    monkeypatch.setattr(route_module, "alpaca_future_hours", future_hours)
    monkeypatch.setattr(route_module, "run_forecast", predict)
    with TestClient(app) as client:
        path = "/api/v1/assets/AAPL/market/forecast?interval=1h&steps=2"
        assert client.get(path).status_code == 401
        credentials = {"email": "hourly@example.com", "password": "correct-horse-battery-staple"}
        assert client.post("/api/v1/auth/bootstrap", json=credentials).status_code == 201
        assert client.post("/api/v1/auth/login", json=credentials).status_code == 200
        client.headers["X-CSRF-Token"] = client.cookies["qe_csrf"]
        assert client.put("/api/v1/credentials/alpaca_api_key", json={"value": "test-key"}).status_code == 200
        assert client.put("/api/v1/credentials/alpaca_secret_key", json={"value": "test-secret"}).status_code == 200
        response = client.get(path)
        assert response.status_code == 200
        assert response.json()["interval"] == "1h"
        assert response.json()["input_end"] == end.isoformat().replace("+00:00", "Z")
        assert [bar["t"] for bar in response.json()["bars"]] == [stamp.isoformat().replace("+00:00", "Z") for stamp in future]
