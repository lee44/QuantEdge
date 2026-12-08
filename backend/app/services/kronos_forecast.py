"""Generate optional Kronos research forecasts from Alpaca IEX daily bars."""

import importlib
import json
import math
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Any, cast
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

MODEL_ID = "NeoQuasar/Kronos-base"
TOKENIZER_ID = "NeoQuasar/Kronos-Tokenizer-base"
_model_lock = Lock()
_inference_slot = BoundedSemaphore(1)
_predictor: object | None = None


class KronosUnavailable(Exception):
    """The optional Kronos installation is missing or busy."""


class KronosInferenceError(Exception):
    """A configured Kronos forecast could not be produced."""


def alpaca_future_sessions(after: date, steps: int, api_key: str, secret_key: str) -> list[datetime]:
    """Read future US equity session dates from Alpaca's paper market calendar.

    Args:
        after: Last observed daily bar date.
        steps: Number of future trading sessions.
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.

    Returns:
        Future daily bar timestamps at UTC midnight.
    """
    params = urlencode({"start": (after + timedelta(days=1)).isoformat(), "end": (after + timedelta(days=60)).isoformat()})
    request = Request(
        f"https://paper-api.alpaca.markets/v2/calendar?{params}",
        headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": secret_key},
    )
    with urlopen(request, timeout=8) as response:
        result: object = json.load(response)
    if not isinstance(result, list):
        raise ValueError("Alpaca calendar response is invalid")
    sessions: list[datetime] = []
    for item in result:
        if not isinstance(item, dict) or not isinstance(item.get("date"), str):
            raise ValueError("Alpaca calendar session is invalid")
        session = datetime.combine(date.fromisoformat(item["date"]), datetime.min.time(), UTC)
        if session.date() > after:
            if sessions and session <= sessions[-1]:
                raise ValueError("Alpaca calendar sessions are not chronological")
            sessions.append(session)
    if len(sessions) < steps:
        raise ValueError("Alpaca calendar returned too few future sessions")
    return sessions[:steps]


def alpaca_future_hours(after: datetime, steps: int, api_key: str, secret_key: str) -> list[datetime]:
    """Read future full-hour candle starts from Alpaca equity sessions.

    Args:
        after: Last completed hourly bar start in UTC.
        steps: Number of hourly candles to predict.
        api_key: Server-side Alpaca API key.
        secret_key: Server-side Alpaca secret key.

    Returns:
        UTC top-of-hour starts within regular market sessions.
    """
    if after.tzinfo is None or not 1 <= steps <= 30:
        raise ValueError("Invalid hourly forecast request")
    now = datetime.now(UTC)
    params = urlencode({"start": after.date().isoformat(), "end": (after.date() + timedelta(days=60)).isoformat()})
    request = Request(
        f"https://paper-api.alpaca.markets/v2/calendar?{params}",
        headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": secret_key},
    )
    with urlopen(request, timeout=8) as response:
        result: object = json.load(response)
    if not isinstance(result, list):
        raise ValueError("Alpaca calendar response is invalid")
    eastern = ZoneInfo("America/New_York")
    hours: list[datetime] = []
    for item in result:
        if not isinstance(item, dict) or not all(isinstance(item.get(key), str) for key in ("date", "open", "close")):
            raise ValueError("Alpaca calendar session is invalid")
        session_date = date.fromisoformat(item["date"])
        session_open = datetime.combine(session_date, time.fromisoformat(item["open"]), eastern)
        session_close = datetime.combine(session_date, time.fromisoformat(item["close"]), eastern)
        hour = session_open.replace(minute=0, second=0, microsecond=0)
        if hour < session_open:
            hour += timedelta(hours=1)
        while hour + timedelta(hours=1) <= session_close:
            stamp = hour.astimezone(UTC)
            if stamp > after and stamp > now:
                if hours and stamp <= hours[-1]:
                    raise ValueError("Alpaca calendar hours are not chronological")
                hours.append(stamp)
                if len(hours) == steps:
                    return hours
            hour += timedelta(hours=1)
    raise ValueError("Alpaca calendar returned too few future hours")


def _load_predictor(source: str | None) -> object:
    """Load and cache the configured local Kronos source and public base weights.

    Args:
        source: Operator-configured local Kronos checkout path.

    Returns:
        Shared Kronos predictor.
    """
    global _predictor
    if _predictor is not None:
        return _predictor
    with _model_lock:
        if _predictor is not None:
            return _predictor
        if source is None:
            raise KronosUnavailable("Kronos source is not configured")
        if not (Path(source) / "model" / "kronos.py").is_file():
            raise KronosUnavailable("Kronos source is not configured")
        # Only the server operator controls this source path; HTTP input never selects code or weights.
        source_path = str(Path(source).resolve())
        if source_path not in sys.path:
            sys.path.insert(0, source_path)
        try:
            kronos = importlib.import_module("model")
            if not kronos.__file__ or Path(kronos.__file__).resolve().parent != Path(source_path, "model"):
                raise KronosUnavailable("Configured Kronos source conflicts with another model module")
            tokenizer = kronos.KronosTokenizer.from_pretrained(TOKENIZER_ID)
            model = kronos.Kronos.from_pretrained(MODEL_ID)
            predictor = kronos.KronosPredictor(model, tokenizer, max_context=512)
        except KronosUnavailable:
            raise
        except ImportError as exc:
            raise KronosUnavailable("Kronos dependencies are not installed") from exc
        except Exception as exc:
            raise KronosInferenceError("Kronos model could not be loaded") from exc
        _predictor = predictor
        return predictor


def forecast_bars(history: list[dict[str, object]], future: list[datetime], source: str | None, interval: str = "1d") -> list[dict[str, object]]:
    """Predict future candles from validated Alpaca historical candles.

    Args:
        history: Chronological Alpaca IEX bars at the requested interval.
        future: Future candle timestamps from Alpaca's calendar.
        source: Operator-configured local Kronos checkout path.
        interval: Daily or hourly input and output cadence.

    Returns:
        Forecast candles using the same abbreviated keys as Alpaca bars.
    """
    if interval not in {"1d", "1h"} or len(history) < 32 or not 1 <= len(future) <= 30:
        raise ValueError("Insufficient history or invalid forecast length")
    observed: list[dict[str, float]] = []
    stamps: list[datetime] = []
    for bar in history[-512:]:
        try:
            stamp = datetime.fromisoformat(str(bar["t"]).replace("Z", "+00:00")).astimezone(UTC)
            values = {key: float(cast(Any, bar[key])) for key in ("o", "h", "l", "c", "v")}
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Invalid Alpaca daily bar") from exc
        if not all(math.isfinite(value) and value >= 0 for value in values.values()):
            raise ValueError("Invalid Alpaca daily bar values")
        if values["h"] < max(values["o"], values["c"]) or values["l"] > min(values["o"], values["c"]):
            raise ValueError("Invalid Alpaca daily candle bounds")
        if stamps and stamp <= stamps[-1]:
            raise ValueError("Alpaca daily bars are not chronological")
        stamps.append(stamp)
        observed.append(values)
    if future[0] <= stamps[-1] or any(left >= right for left, right in zip(future, future[1:], strict=False)):
        raise ValueError("Forecast dates must follow history")
    age = datetime.now(UTC) - stamps[-1]
    if age < timedelta(0) or age > timedelta(days=7):
        raise ValueError("Latest Alpaca daily bar is stale")
    try:
        pd = importlib.import_module("pandas")
        predictor = _load_predictor(source)
        frame = pd.DataFrame({
            "open": [bar["o"] for bar in observed],
            "high": [bar["h"] for bar in observed],
            "low": [bar["l"] for bar in observed],
            "close": [bar["c"] for bar in observed],
            "volume": [bar["v"] for bar in observed],
        })
        x_timestamp = pd.Series(stamps)
        y_timestamp = pd.Series(future)
        predicted = cast(Any, predictor).predict(frame, x_timestamp, y_timestamp, pred_len=len(future), sample_count=1, verbose=False)
    except ImportError as exc:
        raise KronosUnavailable("Kronos dependencies are not installed") from exc
    except (KronosUnavailable, KronosInferenceError):
        raise
    except Exception as exc:
        raise KronosInferenceError("Kronos inference failed") from exc
    result: list[dict[str, object]] = []
    for index, stamp in enumerate(future):
        try:
            row = predicted.iloc[index]
            candle = {"o": float(row["open"]), "h": float(row["high"]), "l": float(row["low"]), "c": float(row["close"]), "v": float(row["volume"])}
        except (IndexError, KeyError, TypeError, ValueError) as exc:
            raise KronosInferenceError("Kronos returned invalid bars") from exc
        if not all(math.isfinite(value) and value >= 0 for value in candle.values()):
            raise KronosInferenceError("Kronos returned invalid bars")
        # Kronos predicts OHLC columns separately, so its high/low can cross the
        # predicted open or close. Expand only those bounds into a valid candle.
        candle["h"] = max(candle["h"], candle["o"], candle["c"])
        candle["l"] = min(candle["l"], candle["o"], candle["c"])
        result.append({"t": stamp.isoformat().replace("+00:00", "Z"), **candle})
    return result


def run_forecast(history: list[dict[str, object]], future: list[datetime], source: str | None, interval: str = "1d") -> list[dict[str, object]]:
    """Permit only one expensive model inference at a time per API process.

    Args:
        history: Chronological Alpaca IEX bars at the requested interval.
        future: Future trading session timestamps.
        source: Operator-configured local Kronos checkout path.
        interval: Daily or hourly input and output cadence.

    Returns:
        Forecast candles.
    """
    if not _inference_slot.acquire(blocking=False):
        raise KronosUnavailable("Kronos is busy; try again shortly")
    try:
        return forecast_bars(history, future, source, interval)
    finally:
        _inference_slot.release()
