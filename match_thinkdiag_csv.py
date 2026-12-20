#!/usr/bin/env python3
"""Сопоставление CSV-экспорта потока данных ThinkDiag с ответами UDS (0x22)
из лога сниффера: для каждой колонки CSV ищет DID, чьи ответы повторяют её
значения, и подбирает формулу value = a*raw + b.

Как получить данные:
  1. Сниффер в LISTEN_ONLY пишет лог параллельно работе ThinkDiag
     (cat /dev/cu.usbmodemXXXX | tee d4_raw_<дата>.log).
  2. В ThinkDiag открыть "Поток данных", нажать "Запись", потом "Отчёт" и
     выгрузить CSV (колонки: Frames + выбранные параметры).
  3. Запустить:
       python3 match_thinkdiag_csv.py d4_raw_<дата>.log отчёт.csv --req-id 7D3 --resp-id 7DB

Идея: ThinkDiag опрашивает каждый DID по очереди, один отсчёт CSV = один
ответ на DID. Поэтому ряд значений колонки должен совпасть (с точностью до
линейной формулы) с рядом ответов одного DID на каком-то сдвиге. Критерий -
R^2 линейной подгонки (по умолчанию >= 0.9995) и ненулевой разброс колонки.

Ограничения:
  - Колонка, у которой значение не менялось, не сопоставляется (любой DID с
    постоянным ответом подойдёт) - такие помечаются отдельно.
  - Нужны ответы одним числом (до 4 байт, big-endian, беззнаковое). Знаковые
    значения (двоичное дополнение) и составные поля подбираются через формулу
    со смещением b, но не через разбор битов.
  - Если колонка совпала с несколькими DID (например, дубли одного сигнала) -
    печатаются все, лучший первым.
  - Время в CSV нет, поэтому привязка идёт только по форме ряда.
"""

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_uds_dids import (parse_log, reassemble_isotp, responses_by_did)  # noqa: E402


def load_csv(path, step):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    hdr, data = rows[0], rows[1:]
    cols = {}
    for i, h in enumerate(hdr):
        if i == 0 and h.lower().startswith("frame"):
            continue
        try:
            cols[h] = [float(r[i]) for r in data if len(r) > i and r[i] != ""]
        except ValueError:
            print(f"# колонка '{h}' нечисловая - пропущена")
    # ThinkDiag обновляет данные вдвое реже, чем нумерует кадры (пары одинаковых строк)
    if step is None:
        # пары могут начинаться как с 1-го кадра, так и со 2-го (первый кадр - одиночный)
        pairs = max(sum(1 for i in range(ph, len(data) - 1, 2) if data[i][1:] == data[i + 1][1:])
                    for ph in (0, 1))
        step = 2 if len(data) >= 4 and pairs >= 0.9 * ((len(data) - 1) // 2) else 1
    return {h: v[::step] for h, v in cols.items()}, step


def fit(xs, ys):
    """Линейная подгонка y = a*x + b, возвращает (a, b, r2)."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    a = sxy / sxx
    b = my - a * mx
    r2 = (sxy * sxy) / (sxx * syy)
    return a, b, r2


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logfile")
    ap.add_argument("csvfile")
    ap.add_argument("--req-id", default="7E0")
    ap.add_argument("--resp-id", default="7E8")
    ap.add_argument("--window", nargs=2, type=float, metavar=("T0", "T1"),
                    help="ограничить лог окном времени (сек от старта сниффера)")
    ap.add_argument("--step", type=int, help="брать каждую N-ю строку CSV (по умолчанию определяется само: 2 если строки идут парами)")
    ap.add_argument("--min-r2", type=float, default=0.9995)
    args = ap.parse_args()

    cols, step = load_csv(args.csvfile, args.step)
    req, resp = parse_log(args.logfile, args.req_id.upper(), args.resp_id.upper())
    if args.window:
        t0, t1 = args.window
        resp = [(t, d) for t, d in resp if t0 <= t <= t1]
    by_did = responses_by_did(reassemble_isotp(resp))
    series = {did: [(t, int.from_bytes(raw[:4], "big")) for t, raw in vals if 0 < len(raw) <= 4]
              for did, vals in by_did.items()}
    print(f"CSV: {len(cols)} колонок, шаг {step}; лог: {len(series)} DID с ответами\n")

    for name, ys in cols.items():
        if len(set(ys)) < 2:
            print(f"## {name}: значение не менялось ({ys[0]}) - сопоставить нельзя\n")
            continue
        n = len(ys)
        found = []
        for did, vals in series.items():
            xs_all = [v for _, v in vals]
            for st in range(0, len(xs_all) - n + 1):
                xs = xs_all[st:st + n]
                f = fit(xs, ys)
                if f and f[2] >= args.min_r2:
                    found.append((f[2], did, st, f[0], f[1], vals[st][0]))
        found.sort(key=lambda r: (-r[0], r[1]))
        print(f"## {name}: {n} отсчётов")
        if not found:
            print("   совпадений нет (мало ответов, другой формат или параметр с другого блока)\n")
            continue
        for r2, did, st, a, b, t in found[:5]:
            print(f"   DID 0x{did:04X}  value = {a:.6g} * raw + {b:.6g}   R2={r2:.6f}   с отсчёта #{st} (t={t:.1f}с)")
        print()


if __name__ == "__main__":
    main()
