"""Метрики точности и вероятности. Главное правило: модель сравнивается с наивным прогнозом
«следующая цена будет как сейчас». Если не обгоняет его — пользы от модели нет."""
from __future__ import annotations

import numpy as np
from scipy.stats import norm


def _crps(y, mu, s):
    """CRPS для нормального распределения: насколько хорош весь прогноз-распределение (меньше — лучше)."""
    z = (y - mu) / s
    return s * (z * (2 * norm.cdf(z) - 1) + 2 * norm.pdf(z) - 1 / np.sqrt(np.pi))


def evaluate(mu, sigma, true, last, naive_mu) -> dict:
    """Всё в логарифмах цены. mu/sigma — прогноз модели, true — факт, last — цена в момент прогноза."""
    mu, sigma, true, last = (np.asarray(a, float) for a in (mu, sigma, true, last))
    err, nerr = mu - true, np.asarray(naive_mu, float) - true
    p_true, p_pred = np.exp(true), np.exp(mu)
    up = true > last
    moved = true != last
    p_up = norm.cdf((mu - last) / sigma)
    has_dir = np.any(np.abs(mu - last) > 1e-12)
    conf = np.abs(p_up - 0.5) >= 0.05  # «уверенные» прогнозы: вероятность роста ≥55% или ≤45%
    m = {
        "n": int(len(true)),
        # --- точность цены
        "MAPE_%": float(np.mean(np.abs(p_pred - p_true) / p_true) * 100),
        "RMSE_%": float(np.sqrt(np.mean(err ** 2)) * 100),
        "MASE": float(np.mean(np.abs(err)) / (np.mean(np.abs(nerr)) + 1e-15)),  # <1 — лучше наивного
        "R2_OOS": float(1 - np.sum(err ** 2) / (np.sum(nerr ** 2) + 1e-15)),  # >0 — лучше наивного
        "направление_%": float(np.mean((mu[moved] > last[moved]) == up[moved]) * 100) if has_dir else float("nan"),
        "доля_роста_%": float(np.mean(up[moved]) * 100),
        # --- вероятности
        "Brier": float(np.mean((p_up - up) ** 2)),  # 0.25 — как монетка; меньше — лучше
        "LogLoss": float(-np.mean(np.where(up, np.log(np.clip(p_up, 1e-6, 1)), np.log(np.clip(1 - p_up, 1e-6, 1))))),
        "CRPS_%": float(np.mean(_crps(true, mu, sigma)) * 100),
        "попадание_80_%": float(np.mean(np.abs(true - mu) <= norm.ppf(0.9) * sigma) * 100),
        "попадание_95_%": float(np.mean(np.abs(true - mu) <= norm.ppf(0.975) * sigma) * 100),
        "ширина_95_%": float(np.mean(np.expm1(2 * norm.ppf(0.975) * sigma)) * 100),
        "уверенных_%": float(np.mean(conf) * 100),
        "точность_уверенных_%": (float(np.mean((p_up[conf & moved] > 0.5) == up[conf & moved]) * 100)
                                 if (conf & moved).sum() >= 10 else float("nan")),
        "_p_up": p_up.tolist(),
        "_up": up.astype(int).tolist(),
    }
    m["Brier_skill_%"] = (1 - m["Brier"] / 0.25) * 100  # >0 — вероятности полезнее монетки
    return m


def calibration(p_up, up, bins=(0, 0.45, 0.48, 0.52, 0.55, 1.0)):
    """Насколько вероятности честные: в каждой группе прогнозов — средняя вероятность и реальная доля роста."""
    p_up, up = np.asarray(p_up), np.asarray(up)
    rows = []
    for a, b in zip(bins[:-1], bins[1:]):
        k = (p_up >= a) & (p_up < b if b < 1 else p_up <= b)
        if k.sum():
            rows.append((a, b, int(k.sum()), float(p_up[k].mean() * 100), float(up[k].mean() * 100)))
    return rows


def verdict(m: dict) -> str:
    acc = m["MASE"] < 0.99 and m["R2_OOS"] > 0
    edge = m["направление_%"] - max(m["доля_роста_%"], 100 - m["доля_роста_%"]) if m["направление_%"] == m["направление_%"] else -1
    prob = m["Brier_skill_%"] > 0.5
    ok_int = abs(m["попадание_95_%"] - 95) <= 4
    parts = []
    parts.append("точнее наивного" if acc else "по цене не точнее наивного")
    if edge > 1:
        parts.append("направление угадывает чуть лучше простого правила")
    parts.append("вероятности роста немного полезнее монетки" if prob else "вероятности роста не лучше монетки")
    parts.append("коридоры цены честные" if ok_int else
                 ("коридоры слишком узкие" if m["попадание_95_%"] < 91 else "коридоры слишком широкие"))
    return "; ".join(parts)
