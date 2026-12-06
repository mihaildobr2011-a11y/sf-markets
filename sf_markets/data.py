"""Загрузка свечей: криптовалюты (Binance, запасной — Bybit) и Мосбиржа (MOEX ISS).

Интервалы: 15m, 1h, 4h, 1d. Все источники публичные, ключи не нужны. Данные кешируются в data/.
Мосбиржа не отдаёт 15-минутные и 4-часовые свечи — собираем их из минутных и часовых.
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

CACHE = Path(__file__).resolve().parent.parent / "data"
UA = {"User-Agent": "sf-markets/0.1"}
COLS = ["time", "open", "high", "low", "close", "volume"]
INTERVALS = ("15m", "1h", "4h", "1d")

# ---------------------------------------------------------------- криптовалюты
BYBIT_IV = {"15m": "15", "1h": "60", "4h": "240", "1d": "D"}
IV_MS = {"15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}


def _binance(symbol: str, interval: str, limit: int) -> pd.DataFrame:
    rows, end = [], None
    while len(rows) < limit:
        p = {"symbol": symbol, "interval": interval, "limit": min(1000, limit - len(rows))}
        if end:
            p["endTime"] = end
        r = requests.get("https://api.binance.com/api/v3/klines", params=p, headers=UA, timeout=20)
        r.raise_for_status()
        batch = r.json()
        if not batch:
            break
        rows = batch + rows
        end = batch[0][0] - 1
        if len(batch) < p["limit"]:
            break
    df = pd.DataFrame([r[:6] for r in rows], columns=COLS)
    df["time"] = pd.to_datetime(df["time"], unit="ms", utc=True)
    return df


def _bybit(symbol: str, interval: str, limit: int) -> pd.DataFrame:
    rows, end = [], None
    while len(rows) < limit:
        p = {"category": "spot", "symbol": symbol, "interval": BYBIT_IV[interval],
             "limit": min(1000, limit - len(rows))}
        if end:
            p["end"] = end
        r = requests.get("https://api.bybit.com/v5/market/kline", params=p, headers=UA, timeout=20)
        r.raise_for_status()
        batch = r.json()["result"]["list"]  # от новых к старым
        if not batch:
            break
        rows += batch
        end = int(batch[-1][0]) - 1
        if len(batch) < p["limit"]:
            break
    df = pd.DataFrame([r[:6] for r in rows], columns=COLS).iloc[::-1]
    df["time"] = pd.to_datetime(df["time"].astype("int64"), unit="ms", utc=True)
    return df


def norm_crypto(symbol: str) -> str:
    symbol = symbol.upper().replace("/", "").replace("-", "")
    quoted = symbol.endswith(("USDT", "USDC", "FDUSD")) or (len(symbol) > 5 and symbol.endswith(("BTC", "ETH")))
    return symbol if quoted else symbol + "USDT"  # BTC → BTCUSDT


def fetch_crypto(symbol: str = "BTCUSDT", interval: str = "1d", limit: int = 3000) -> pd.DataFrame:
    symbol = norm_crypto(symbol)
    errors = []
    for name, fn in (("binance", _binance), ("bybit", _bybit)):
        try:
            df = fn(symbol, interval, limit)
            if len(df):
                return _finish(df, f"crypto_{symbol}_{interval}", drop_last_ms=IV_MS[interval])
        except Exception as e:  # биржа недоступна — пробуем следующую
            errors.append(f"{name}: {e}")
    return _from_cache(f"crypto_{symbol}_{interval}", errors)


# ---------------------------------------------------------------- Мосбиржа
INDICES = {"IMOEX", "RTSI", "MOEXBC", "RGBI", "MOEXOG", "MOEXFN", "MOEXMM", "MOEXIT"}
# какой интервал MOEX качаем → во что собираем, и за сколько дней
MOEX_PLAN = {"15m": (1, "15min", 45), "1h": (60, None, 730), "4h": (60, "4h", 730), "1d": (24, None, 3650)}


def _moex_get(path: str, params: dict) -> dict:
    """Сначала https; если на компьютере нет российского сертификата — тот же адрес по http."""
    last = None
    for scheme in ("https", "http"):
        try:
            r = requests.get(f"{scheme}://iss.moex.com/iss/{path}", params=params, headers=UA, timeout=30)
            r.raise_for_status()
            return r.json()
        except requests.exceptions.SSLError as e:
            last = e
            continue
    raise last


def _resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Склеивает мелкие свечи в крупные (по московскому времени, внутри торгового дня)."""
    t = df["time"].dt.tz_convert("Europe/Moscow").dt.floor(rule)
    g = df.groupby(t, sort=True)
    out = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(),
                        "close": g["close"].last(), "volume": g["volume"].sum()}).reset_index(names="time")
    out["time"] = out["time"].dt.tz_convert("UTC")
    return out[COLS]


def fetch_moex(ticker: str = "SBER", interval: str = "1d") -> pd.DataFrame:
    ticker = ticker.upper()
    key = f"moex_{ticker}_{interval}"
    if ticker in INDICES:
        path = f"engines/stock/markets/index/securities/{ticker}/candles.json"
    else:
        path = f"engines/stock/markets/shares/boards/TQBR/securities/{ticker}/candles.json"
    iv, rule, days = MOEX_PLAN[interval]
    start_day = date.today() - timedelta(days=days)
    rows, start = [], 0
    try:
        while True:
            js = _moex_get(path, {"interval": iv, "from": start_day.isoformat(), "start": start, "iss.meta": "off"})
            data = js["candles"]["data"]
            if not data:
                break
            rows += data
            start += len(data)
            time.sleep(0.05)
    except Exception as e:
        return _from_cache(key, [f"moex: {e}"])
    if not rows:
        raise SystemExit(f"Мосбиржа не вернула данных по «{ticker}». Проверьте тикер (например SBER, GAZP, IMOEX).")
    df = pd.DataFrame(rows, columns=["open", "close", "high", "low", "value", "volume", "begin", "end"])
    if ticker in INDICES or df["volume"].fillna(0).eq(0).all():
        df["volume"] = df["value"]  # у индексов объём в штуках не считается — берём оборот в рублях
    df["time"] = pd.to_datetime(df["begin"]).dt.tz_localize("Europe/Moscow").dt.tz_convert("UTC")
    df = df[COLS]
    for c in COLS[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna()
    if rule:
        df = _resample(df, rule)
    # последняя свеча может быть ещё не закрыта (идут торги)
    step = {"15m": 15, "1h": 60, "4h": 240, "1d": 1440}[interval]
    return _finish(df, key, drop_last_ms=step * 60_000 if interval != "1d" else None, drop_today=interval == "1d")


# ---------------------------------------------------------------- общее
def _finish(df: pd.DataFrame, key: str, drop_last_ms: int | None = None, drop_today: bool = False) -> pd.DataFrame:
    df = df.copy()
    for c in COLS[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna().drop_duplicates("time").sort_values("time").reset_index(drop=True)
    now = datetime.now(timezone.utc)
    if drop_last_ms and len(df) and (now - df["time"].iloc[-1]).total_seconds() * 1000 < drop_last_ms:
        df = df.iloc[:-1]  # незакрытая свеча
    if drop_today and len(df):  # дневная свеча Мосбиржи за сегодня ещё не закрыта (даты — по Москве)
        msk = df["time"].dt.tz_convert("Europe/Moscow").dt.date
        df = df[msk < (now + timedelta(hours=3)).date()]
    df = df[(df["close"] > 0)].reset_index(drop=True)
    CACHE.mkdir(exist_ok=True)
    df.to_csv(CACHE / f"{key}.csv", index=False)
    return df


def _from_cache(key: str, errors: list[str]) -> pd.DataFrame:
    f = CACHE / f"{key}.csv"
    if f.exists():
        print(f"⚠ Сеть недоступна ({'; '.join(errors)}). Беру сохранённые данные: {f.name}")
        return pd.read_csv(f, parse_dates=["time"])
    raise SystemExit("Не удалось скачать данные:\n  " + "\n  ".join(errors))


def load(source: str, symbol: str, interval: str) -> pd.DataFrame:
    if interval not in INTERVALS:
        raise SystemExit(f"Интервал: {', '.join(INTERVALS)}")
    if source == "crypto":
        return fetch_crypto(symbol, interval)
    if source == "moex":
        return fetch_moex(symbol, interval)
    raise SystemExit("Источник: crypto или moex")
