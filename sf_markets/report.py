"""Отчёт: таблицы метрик (Markdown + JSON) и графики."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .forecast import NAMES  # noqa: E402
from .metrics import calibration, verdict  # noqa: E402

BLUE, ORANGE, GRAY = "#257de0", "#f47230", "#8a8a8a"
TXT, TXT2, GRID = "#191919", "#666666", "#e6e6e6"
SHORT = {"Naive": "Наивный", "AutoETS": "ETS", "AutoTheta": "Theta", "AutoARIMA": "ARIMA", "Ensemble": "Ансамбль", "EnsVol": "Ансамбль+вол."}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12, "text.color": TXT,
                     "axes.labelcolor": TXT2, "xtick.color": TXT2, "ytick.color": TXT2})

ROWS = [("— Точность цены —", None, None),
        ("MAPE_%", "Средняя ошибка цены (MAPE), %", "{:.3f}"),
        ("RMSE_%", "RMSE, %", "{:.3f}"),
        ("MASE", "MASE (ошибка / ошибка наивного; <1 — лучше)", "{:.3f}"),
        ("R2_OOS", "R² относительно наивного (>0 — лучше)", "{:+.4f}"),
        ("направление_%", "Угадано направление (рост/падение), %", "{:.1f}"),
        ("— Вероятности —", None, None),
        ("Brier", "Brier вероятности роста (0,25 = монетка; меньше — лучше)", "{:.4f}"),
        ("Brier_skill_%", "Польза вероятностей против монетки, %", "{:+.2f}"),
        ("LogLoss", "Log-loss (0,693 = монетка)", "{:.4f}"),
        ("CRPS_%", "CRPS — качество всего прогноз-распределения, % (меньше — лучше)", "{:.4f}"),
        ("попадание_80_%", "Цена попала в коридор 80%, % (должно быть ≈80)", "{:.1f}"),
        ("попадание_95_%", "Цена попала в коридор 95%, % (должно быть ≈95)", "{:.1f}"),
        ("ширина_95_%", "Ширина коридора 95%, % от цены", "{:.2f}"),
        ("уверенных_%", "Уверенных прогнозов (рост ≥55% или ≤45%), %", "{:.1f}"),
        ("точность_уверенных_%", "Точность уверенных прогнозов, %", "{:.1f}")]


def _frame(ax, title, sub):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    ax.set_title(title, loc="left", fontsize=15, fontweight="bold", pad=24)
    ax.text(0, 1.02, sub, transform=ax.transAxes, color=TXT2, fontsize=10.5)


def _fmt(v, f):
    return "—" if v != v else f.format(v)


def best_model(mets: dict) -> str:
    return min((k for k in mets if k != "Naive"), key=lambda k: mets[k]["CRPS_%"])


def save(name: str, df: pd.DataFrame, bt: dict, mets: dict, fut: pd.DataFrame, interval: str, outdir: Path,
         disclaimer: str) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    order = list(mets)
    best = best_model(mets)
    t = pd.to_datetime(bt["time"], utc=True).tz_convert("Europe/Moscow")
    tl = pd.to_datetime(df["time"].iloc[-1], utc=True).tz_convert("Europe/Moscow")
    # 1. проверка на истории: факт и коридор ансамбля
    k = min(150, len(t))
    e = bt["models"][best]
    mu, sg = e["mu"][-k:], e["sigma"][-k:]
    fig, ax = plt.subplots(figsize=(12, 6), dpi=110)
    x = np.arange(k)
    ax.fill_between(x, np.exp(mu - 1.96 * sg), np.exp(mu + 1.96 * sg), color=BLUE, alpha=0.12, lw=0,
                    label="Коридор 95%")
    ax.fill_between(x, np.exp(mu - 1.2816 * sg), np.exp(mu + 1.2816 * sg), color=BLUE, alpha=0.22, lw=0,
                    label="Коридор 80%")
    ax.plot(x, np.exp(mu), color=BLUE, lw=1.6, label=f"Прогноз: {SHORT[best]}")
    ax.plot(x, np.exp(bt["true"][-k:]), color=TXT, lw=1.8, label="Факт")
    ticks = np.linspace(0, k - 1, 6).astype(int)
    ax.set_xticks(ticks, [t[len(t) - k + i].strftime("%d.%m %H:%M" if interval != "1d" else "%d.%m.%Y") for i in ticks])
    _frame(ax, f"{name}: прогноз на 1 свечу вперёд", f"Последние {k} свечей проверки · модель видела только прошлое")
    ax.legend(frameon=False, loc="best", ncols=2)
    fig.tight_layout()
    fig.savefig(outdir / "1_проверка.png")
    plt.close(fig)
    # 2. будущее
    hist = df["close"].to_numpy()[-100:]
    h = len(fut)
    fig, ax = plt.subplots(figsize=(12, 6), dpi=110)
    xh, xf = np.arange(-len(hist) + 1, 1), np.arange(1, h + 1)
    ax.plot(xh, hist, color=TXT, lw=1.8, label="История")
    xf0 = np.r_[0, xf]
    for lv, al in ((95, 0.12), (80, 0.22)):
        ax.fill_between(xf0, np.r_[hist[-1], fut[f"{best}-lo-{lv}"]], np.r_[hist[-1], fut[f"{best}-hi-{lv}"]],
                        color=BLUE, alpha=al, lw=0, label=f"Коридор {lv}%")
    ax.plot(xf0, np.r_[hist[-1], fut[best]], color=BLUE, lw=2, label=f"Прогноз: {SHORT[best]}")
    ax.axvline(0.5, color="#bbbbbb", lw=1, ls="--")
    p1, ph = fut[f"{best}-P_up"].iloc[0], fut[f"{best}-P_up"].iloc[-1]
    ax.text(0.99, 0.04, f"Вероятность роста: через 1 свечу {p1:.0%}, через {h} — {ph:.0%}",
            transform=ax.transAxes, ha="right", color=TXT, fontsize=12)
    ax.set_xlabel(f"свечи ({interval}); 0 — последняя закрытая")
    _frame(ax, f"{name}: прогноз на {h} свечей вперёд", f"Последняя закрытая свеча: {tl:%d.%m.%Y %H:%M} МСК (время начала), цена {hist[-1]:.6g}")
    ax.legend(frameon=False, loc="best", ncols=2, framealpha=0.9)
    fig.tight_layout()
    fig.savefig(outdir / "2_будущее.png")
    plt.close(fig)
    # таблица
    lines = [f"# {name}", "",
             f"Проверка на истории: {t[0]:%d.%m.%Y %H:%M} — {t[-1]:%d.%m.%Y %H:%M} МСК, {mets['Naive']['n']} прогнозов "
             "на 1 свечу вперёд; модель каждый раз видела только прошлое.", "",
             "| Метрика | " + " | ".join(SHORT[m] for m in order) + " |", "|---|" + "---:|" * len(order)]
    for key, label, f in ROWS:
        if label is None:
            lines.append(f"| **{key}** |" + " |" * len(order))
        else:
            lines.append(f"| {label} | " + " | ".join(_fmt(mets[m][key], f) for m in order) + " |")
    lines += ["", f"Лучшая модель по CRPS (по ней графики и прогноз будущего): **{NAMES[best]}**.", "", "## Вывод", ""]
    for m in order:
        if m != "Naive":
            lines.append(f"- **{NAMES[m]}**: {verdict(mets[m])}.")
    cal = calibration(mets[best]["_p_up"], mets[best]["_up"])
    lines += ["", f"## Честность вероятностей ({SHORT[best]})", "",
              "| Модель говорила «рост с вероятностью» | Прогнозов | В среднем | Реально выросло |", "|---|---:|---:|---:|"]
    for a, b, n, pm, real in cal:
        lines.append(f"| {a:.0%}–{b:.0%} | {n} | {pm:.1f}% | {real:.1f}% |")
    last = df["close"].iloc[-1]
    lines += ["", f"## Прогноз будущих цен ({NAMES[best]})", "",
              f"Последняя закрытая свеча: {tl:%d.%m.%Y %H:%M} МСК (время начала), цена закрытия **{last:.6g}**.", "",
              "| Через свечей | Цена | Изменение | Коридор 80% | Коридор 95% | Вероятность роста |",
              "|---:|---:|---:|---|---|---:|"]
    for _, r in fut.iterrows():
        lines.append(f"| {int(r['шаг'])} | {r[best]:.6g} | {(r[best] / last - 1) * 100:+.2f}% | "
                     f"{r[f'{best}-lo-80']:.6g} – {r[f'{best}-hi-80']:.6g} | "
                     f"{r[f'{best}-lo-95']:.6g} – {r[f'{best}-hi-95']:.6g} | {r[f'{best}-P_up']:.0%} |")
    lines += ["", f"> {disclaimer}", ""]
    (outdir / "отчёт.md").write_text("\n".join(lines), encoding="utf-8")
    slim = {m: {kk: vv for kk, vv in v.items() if not kk.startswith("_")} for m, v in mets.items()}
    slim["_прогноз"] = fut.round(8).to_dict(orient="records")
    (outdir / "метрики.json").write_text(json.dumps(slim, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"report": outdir / "отчёт.md", "best": best}
