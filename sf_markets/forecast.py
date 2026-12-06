"""Модели statsforecast: проверка на истории (скользящее окно) и прогноз будущих цен.

Модели работают с логарифмом цены. Каждая модель выдаёт среднее и интервалы (50/80/95%),
из интервалов получаем разброс прогноза → вероятность того, что цена вырастет.
"""
from __future__ import annotations

import os
import time
import warnings

import numpy as np
import pandas as pd
from scipy.stats import norm

os.environ.setdefault("NIXTLA_ID_AS_COL", "1")
warnings.filterwarnings("ignore")

from statsforecast import StatsForecast  # noqa: E402
from statsforecast.models import AutoARIMA, AutoETS, AutoTheta, Naive  # noqa: E402

LEVELS = [50, 80, 95]
Z95 = norm.ppf(0.975)
# сезонность: сколько свечей в сутках (для крипты, торгуется круглосуточно) / в неделе для дней
SEASON = {"crypto": {"15m": 96, "1h": 24, "4h": 6, "1d": 7}, "moex": {"15m": 1, "1h": 1, "4h": 1, "1d": 5}}
NAMES = {"Naive": "Наивный (цена не изменится)", "AutoETS": "AutoETS (экспоненциальное сглаживание)", "AutoTheta": "AutoTheta",
         "AutoARIMA": "AutoARIMA", "Ensemble": "Ансамбль (ETS+Theta+ARIMA)",
         "EnsVol": "Ансамбль + живая волатильность (EWMA)"}
ENSEMBLE = ["AutoETS", "AutoTheta", "AutoARIMA"]
BASELINE = "Naive"


def make_models(source: str, interval: str) -> list:
    m = SEASON[source][interval]
    # длинную сезонность (96 у 15-минуток) тянет только Theta; ETS/ARIMA — без сезона (быстро и надёжно)
    small = m if m <= 24 else 1
    return [Naive(), AutoETS(season_length=small if small <= 12 else 1),
            AutoTheta(season_length=m), AutoARIMA(season_length=1)]


def _frame(df: pd.DataFrame) -> pd.DataFrame:
    # номер свечи вместо времени — у Мосбиржи ночью и в выходные нет торгов, а модели нужен ровный шаг
    return pd.DataFrame({"unique_id": "x", "ds": np.arange(len(df)), "y": np.log(df["close"].to_numpy(float))})


def _sigma(out: pd.DataFrame, name: str) -> np.ndarray:
    hi, lo = out.get(f"{name}-hi-95"), out.get(f"{name}-lo-95")
    if hi is None:
        return np.full(len(out), np.nan)
    return np.maximum((hi.to_numpy() - lo.to_numpy()) / (2 * Z95), 1e-9)


def _add_ensemble(out: pd.DataFrame) -> pd.DataFrame:
    mu = np.mean([out[n].to_numpy() for n in ENSEMBLE], 0)
    sg = np.sqrt(np.mean([_sigma(out, n) ** 2 for n in ENSEMBLE], 0))
    out["Ensemble"] = mu
    for lv in LEVELS:
        z = norm.ppf(0.5 + lv / 200)
        out[f"Ensemble-lo-{lv}"], out[f"Ensemble-hi-{lv}"] = mu - z * sg, mu + z * sg
    return out


LAMBDA = 0.94  # EWMA-волатильность (как в RiskMetrics): свежие движения важнее старых


def ewma_sigma(close: np.ndarray) -> np.ndarray:
    """sigma[i] — ожидаемый разброс доходности свечи i+1, посчитанный только по свечам до i включительно."""
    r = np.diff(np.log(close), prepend=np.log(close[0]))
    v = np.empty_like(r)
    v[0] = np.var(r[1:50]) if len(r) > 50 else r.var()
    for i in range(1, len(r)):
        v[i] = LAMBDA * v[i - 1] + (1 - LAMBDA) * r[i] ** 2
    return np.sqrt(np.maximum(v, 1e-12))


def model_names() -> list[str]:
    return ["Naive", "AutoETS", "AutoTheta", "AutoARIMA", "Ensemble", "EnsVol"]


def backtest(df: pd.DataFrame, source: str, interval: str, test: int = 400, refit: int = 50,
             train: int = 2000, verbose: bool = True) -> dict:
    """Прогноз на 1 свечу вперёд для каждой из последних `test` свечей. Модель видит только прошлое;
    параметры переобучаются каждые `refit` свечей. Возвращает по каждой модели: mu, sigma (в логарифмах)."""
    df = df.iloc[-(train + test):].reset_index(drop=True)
    test = min(test, len(df) // 4)
    sf = StatsForecast(models=make_models(source, interval), freq=1, n_jobs=1)
    t0 = time.time()
    cv = sf.cross_validation(df=_frame(df), h=1, step_size=1, n_windows=test, level=LEVELS, refit=refit)
    cv = _add_ensemble(cv.sort_values("ds").reset_index(drop=True))
    if verbose:
        print(f"    проверка на истории: {test} прогнозов, {time.time() - t0:.0f} с")
    idx = cv["ds"].to_numpy()
    res = {"time": df["time"].iloc[idx].to_numpy(), "true": cv["y"].to_numpy(),
           "last": np.log(df["close"].to_numpy(float))[idx - 1], "models": {}}
    for n in model_names()[:-1]:
        res["models"][n] = {"mu": cv[n].to_numpy(), "sigma": _sigma(cv, n)}
    # прогноз ансамбля, но разброс — по свежей волатильности (знаем её только из прошлого: свеча idx-1)
    res["models"]["EnsVol"] = {"mu": cv["Ensemble"].to_numpy(), "sigma": ewma_sigma(df["close"].to_numpy(float))[idx - 1]}
    return res


def future(df: pd.DataFrame, source: str, interval: str, h: int = 12, train: int = 2000) -> pd.DataFrame:
    """Прогноз будущих цен на h свечей вперёд по всем моделям с интервалами 50/80/95%."""
    d = df.iloc[-train:].reset_index(drop=True)
    sf = StatsForecast(models=make_models(source, interval), freq=1, n_jobs=1)
    fc = _add_ensemble(sf.forecast(df=_frame(d), h=h, level=LEVELS).reset_index(drop=True))
    last = np.log(d["close"].iloc[-1])
    sv = ewma_sigma(d["close"].to_numpy(float))[-1] * np.sqrt(np.arange(1, h + 1))
    fc["EnsVol"] = fc["Ensemble"]
    for lv in LEVELS:
        z = norm.ppf(0.5 + lv / 200)
        fc[f"EnsVol-lo-{lv}"], fc[f"EnsVol-hi-{lv}"] = fc["Ensemble"] - z * sv, fc["Ensemble"] + z * sv
    out = pd.DataFrame({"шаг": np.arange(1, h + 1)})
    for n in model_names():
        mu, sg = fc[n].to_numpy(), _sigma(fc, n)
        out[f"{n}"] = np.exp(mu)
        for lv in (80, 95):
            out[f"{n}-lo-{lv}"], out[f"{n}-hi-{lv}"] = np.exp(fc[f"{n}-lo-{lv}"]), np.exp(fc[f"{n}-hi-{lv}"])
        out[f"{n}-P_up"] = norm.cdf((mu - last) / sg)
    return out
