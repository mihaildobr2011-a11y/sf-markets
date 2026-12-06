"""Прогноз цен криптовалют и Мосбиржи моделями statsforecast (Nixtla) с метриками точности и вероятностями.

Примеры:
  python run.py crypto BTC --interval 1h     # биткоин, часовые свечи
  python run.py moex SBER --interval 15m     # Сбербанк, 15-минутки
  python run.py moex IMOEX --interval 1d     # индекс Мосбиржи, дни
  python run.py crypto ETH --interval all    # все 4 интервала: 15m, 1h, 4h, 1d
  python run.py all                          # набор популярных бумаг × все интервалы + сводка
  python run.py                              # меню с вопросами
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
INTERVALS = ["15m", "1h", "4h", "1d"]
DISCLAIMER = ("Учебный инструмент, не инвестиционная рекомендация. Цены почти непредсказуемы: смотрите на сравнение "
              "с наивным прогнозом и честность вероятностей, а не на одну цифру.")
PRESET = [("crypto", "BTC"), ("crypto", "ETH"), ("moex", "IMOEX"), ("moex", "SBER")]


def one(source, symbol, interval, a):
    from sf_markets.data import load, norm_crypto
    from sf_markets.forecast import backtest, future, model_names
    from sf_markets.metrics import evaluate
    from sf_markets.report import save
    sym = norm_crypto(symbol) if source == "crypto" else symbol.upper()
    name = f"{'Мосбиржа' if source == 'moex' else 'Крипто'} · {sym} · {interval}"
    print(f"\n▶ {name}: скачиваю данные…")
    df = load(source, symbol, interval)
    if len(df) < 300:
        raise SystemExit(f"Слишком мало истории ({len(df)} свечей).")
    print(f"  {len(df)} свечей. Проверяю модели на истории (1–3 минуты)…")
    bt = backtest(df, source, interval, test=a.test, refit=a.refit, train=a.train)
    nv = bt["models"]["Naive"]["mu"]
    mets = {m: evaluate(bt["models"][m]["mu"], bt["models"][m]["sigma"], bt["true"], bt["last"], nv)
            for m in model_names()}
    fut = future(df, source, interval, h=a.horizon, train=a.train)
    out = ROOT / "reports" / f"{source}_{sym}_{interval}"
    r = save(name, df, bt, mets, fut, interval, out, DISCLAIMER)
    print(f"  Готово: {r['report']}")
    if a.print:
        print("\n" + r["report"].read_text(encoding="utf-8"))
    return {"name": name, "mets": mets, "best": r["best"], "fut": fut, "last": float(df["close"].iloc[-1])}


def summary(results):
    from sf_markets.metrics import verdict
    from sf_markets.report import SHORT
    lines = ["# Сводка: statsforecast на криптовалютах и Мосбирже", "",
             "Прогноз на 1 свечу вперёд, проверка на истории. MASE < 1 — точнее наивного «цена не изменится»; "
             "Brier-польза > 0 — вероятности роста полезнее монетки; коридор 95% должен ловить ≈95% цен.", "",
             "| Бумага | Лучшая | MASE | Направление, % | Brier-польза, % | Попадание 95%, % | "
             "Рост на след. свечу | Прогноз цены | Вывод |", "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    for r in results:
        m = r["mets"][r["best"]]
        f = r["fut"].iloc[0]
        d = m["направление_%"]
        lines.append(f"| {r['name']} | {SHORT[r['best']]} | {m['MASE']:.3f} | {'—' if d != d else f'{d:.1f}'} | "
                     f"{m['Brier_skill_%']:+.2f} | {m['попадание_95_%']:.1f} | {f[r['best'] + '-P_up']:.0%} | "
                     f"{f[r['best']]:.6g} ({(f[r['best']] / r['last'] - 1) * 100:+.2f}%) | {verdict(m)} |")
    lines += ["", f"> {DISCLAIMER}", ""]
    p = ROOT / "reports" / "СВОДКА.md"
    p.parent.mkdir(exist_ok=True)
    p.write_text("\n".join(lines), encoding="utf-8")
    print("\n" + "\n".join(lines) + f"\nСохранено: {p}")


def menu():
    print("Прогноз цен (statsforecast). Что прогнозируем?\n  1 — криптовалюта\n  2 — Мосбиржа\n  3 — всё сразу (сводка)")
    c = input("Номер: ").strip()
    if c == "3":
        return ["all"]
    src = "moex" if c == "2" else "crypto"
    hint = "SBER, GAZP, LKOH, YDEX, IMOEX" if src == "moex" else "BTC, ETH, SOL, TON"
    sym = input(f"Тикер ({hint}): ").strip() or ("SBER" if src == "moex" else "BTC")
    iv = input("Интервал 15m / 1h / 4h / 1d / all [1h]: ").strip() or "1h"
    return [src, sym, "--interval", iv]


def main():
    argv = sys.argv[1:] or menu()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", choices=["crypto", "moex", "all"])
    ap.add_argument("symbol", nargs="?", default="BTC")
    ap.add_argument("--interval", default="all", choices=INTERVALS + ["all"])
    ap.add_argument("--test", type=int, default=400, help="сколько последних свечей проверять")
    ap.add_argument("--train", type=int, default=2000, help="сколько свечей истории видит модель")
    ap.add_argument("--refit", type=int, default=50, help="переобучать модели каждые N свечей")
    ap.add_argument("--horizon", type=int, default=12, help="на сколько свечей вперёд прогноз будущего")
    ap.add_argument("--print", action="store_true", help="печатать отчёт целиком")
    a = ap.parse_args(argv)
    ivs = INTERVALS if a.interval == "all" else [a.interval]
    jobs = [(s, y, iv) for s, y in PRESET for iv in ivs] if a.source == "all" else [(a.source, a.symbol, iv) for iv in ivs]
    res = []
    for s, y, iv in jobs:
        try:
            res.append(one(s, y, iv, a))
        except SystemExit as e:
            print(f"  ⚠ {y} {iv}: {e}")
    if len(res) > 1:
        summary(res)
    if not sys.argv[1:]:
        input("\nНажмите Enter, чтобы закрыть…")


if __name__ == "__main__":
    main()
