#!/usr/bin/env python3
"""Проигрыватель лога сниффера: декодирует сигналы из candump-лога и шлёт их по
UDP в настольный симулятор экрана часов (d4-display/sim) в темпе записи.

Цель - разрабатывать экраны часов без машины: лог из поездки "прокручивается"
перед экраном так, как будто данные идут с шины.

Использование:
  python3 replay_log.py d4_raw_2026-12-18_2.log                 # в реальном времени
  python3 replay_log.py d4_raw_2026-12-18_2.log --speed 5       # в 5 раз быстрее
  python3 replay_log.py d4_raw_2026-12-18_2.log --start 640 --end 810 --loop
  python3 replay_log.py d4_raw_2026-12-18_2.log --dump          # только показать события

Формат датаграммы (UDP, текст, одна строка): "t=<сек лога> ключ=значение ...", например
  t=708.4 fl=15 coolant=46 gear=D
Ключи: rpm, coolant, speed, oil, steer, fl, fr, rl, rr, terrain, gear.
Датаграмма уходит только при изменении значения. Симулятор хранит последнее
известное значение каждого ключа.

Откуда берутся значения (всё найдено по ThinkDiag, см. CLAUDE.md):
  - UDS 0x22 на 7E0/7E8 (двигатель): 0xF40C обороты (raw/4), 0xF405 ОЖ (raw-40),
    0x03F2 уровень масла (raw/10)
  - UDS 0x22 на 7D3/7DB: 0x3B03 FL, 0x3B04 FR, 0x3B05 RL высота подвески (raw-200),
    0x3B06 RR (НЕ подтверждено, предположительно задняя правая), 0x3302 угол руля
    ((raw-7800)/10), 0xD11A уровень масла (raw/10), 0xF40D скорость (НЕ подтверждено)
  - широковещательные кадры: ID 422 byte[7] режим Terrain Response, ID 3F3 byte[6]
    селектор АКПП (P/R/N/D)
Опрос UDS у ThinkDiag медленный (~7 с на DID), поэтому значения обновляются
ступеньками - так же будет и на реальном дисплее, если брать их тем же путём.
"""

import argparse
import re
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_uds_dids import parse_log, reassemble_isotp, responses_by_did  # noqa: E402

TERRAIN = {0x60: "normal", 0x61: "snow", 0x63: "sand", 0x64: "mud", 0x6B: "rocks", 0x68: "rocks"}
GEAR = {0: "P", 1: "R", 2: "N", 4: "D"}

# (ID ответа, DID) -> (ключ, формула)
UDS = {
    ("7E8", 0xF40C): ("rpm", lambda r: r / 4),
    ("7E8", 0xF405): ("coolant", lambda r: r - 40),
    ("7E8", 0x03F2): ("oil", lambda r: r / 10),
    ("7DB", 0x3B03): ("fl", lambda r: r - 200),
    ("7DB", 0x3B04): ("fr", lambda r: r - 200),
    ("7DB", 0x3B05): ("rl", lambda r: r - 200),
    ("7DB", 0x3B06): ("rr", lambda r: r - 200),   # не подтверждено
    ("7DB", 0x3302): ("steer", lambda r: (r - 7800) / 10),
    ("7DB", 0xD11A): ("g5", lambda r: r - 40),    # температура компрессора
    ("7DB", 0x3B07): ("g6", lambda r: r),         # давление в канале (сырое)
    ("7E9", 0x1E69): ("trans", lambda r: r - 40), # температура АКПП
    ("7E9", 0xF405): ("coolant", lambda r: r - 40),
    ("7E9", 0xF40C): ("rpm", lambda r: r / 4),
    ("7DB", 0xF40D): ("speed", lambda r: r),      # не подтверждено
}
UDS_PAIRS = [("7E0", "7E8"), ("7D3", "7DB"), ("7E1", "7E9")]


def median3(vals):
    """Медианный фильтр по 3 - убирает единичные выбросы (например, 4907 на руле)."""
    out = list(vals)
    for i in range(1, len(vals) - 1):
        out[i] = sorted(vals[i - 1:i + 2])[1]
    return out


def uds_events(path):
    ev = []
    for req, resp in UDS_PAIRS:
        _, resp_frames = parse_log(path, req, resp)
        by_did = responses_by_did(reassemble_isotp(resp_frames))
        for did, vals in by_did.items():
            spec = UDS.get((resp, did))
            if not spec or not vals:
                continue
            key, fn = spec
            raws = [int.from_bytes(raw[:4], "big") for _, raw in vals]
            if key == "steer":
                raws = median3(raws)
            for (t, _), r in zip(vals, raws):
                ev.append((t, key, fn(r)))
    return ev


def broadcast_events(path):
    pat = re.compile(r"\((\d+\.\d+)\) can0 ([0-9A-Fa-f]+)#([0-9A-Fa-f]+)")
    ev, last = [], {}
    with open(path, errors="ignore") as f:
        for line in f:
            m = pat.match(line)
            if not m:
                continue
            cid, data = m.group(2).upper(), bytes.fromhex(m.group(3))
            t = float(m.group(1))
            if cid == "422" and len(data) > 7:
                v = TERRAIN.get(data[7])
            elif cid == "3F3" and len(data) > 6:
                v = GEAR.get(data[6])
            else:
                continue
            if v is not None and last.get(cid) != v:
                last[cid] = v
                ev.append((t, "terrain" if cid == "422" else "gear", v))
    return ev


def fmt(v):
    if isinstance(v, str):
        return v
    return f"{v:.1f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def build_datagrams(events, gap=0.02):
    """Склеивает события в пределах gap секунд в одну датаграмму, отбрасывает неизменившиеся значения."""
    events = sorted(events, key=lambda e: e[0])
    out, cur, cur_t, state = [], {}, None, {}
    for t, k, v in events:
        if state.get(k) == v:
            continue
        state[k] = v
        if cur_t is not None and t - cur_t > gap:
            out.append((cur_t, cur))
            cur = {}
        if not cur:
            cur_t = t
        cur[k] = v
    if cur:
        out.append((cur_t, cur))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logfile")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=9999)
    ap.add_argument("--speed", type=float, default=1.0, help="множитель скорости (по умолчанию 1 = как записано)")
    ap.add_argument("--start", type=float, help="начало окна, секунды лога (время сниффера)")
    ap.add_argument("--end", type=float, help="конец окна")
    ap.add_argument("--loop", action="store_true", help="повторять окно по кругу")
    ap.add_argument("--dump", action="store_true", help="не слать, только напечатать события")
    args = ap.parse_args()

    events = uds_events(args.logfile) + broadcast_events(args.logfile)
    if args.start is not None:
        # состояние на момент начала окна: последнее известное значение каждого ключа
        last = {}
        for t, k, v in sorted(events, key=lambda e: e[0]):
            if t < args.start:
                last[k] = v
        events = [(args.start, k, v) for k, v in last.items()] + [e for e in events if e[0] >= args.start]
    if args.end is not None:
        events = [e for e in events if e[0] <= args.end]
    if not events:
        print("в окне нет событий", file=sys.stderr)
        return 1
    grams = build_datagrams(events)
    t0 = grams[0][0]
    print(f"# {len(grams)} датаграмм, {grams[-1][0] - t0:.1f} с лога, ключи: "
          f"{sorted({k for _, d in grams for k in d})}", file=sys.stderr)

    if args.dump:
        for t, d in grams:
            print(f"t={t:.1f} " + " ".join(f"{k}={fmt(v)}" for k, v in d.items()))
        return 0

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    addr = (args.host, args.port)
    print(f"# шлю на {addr[0]}:{addr[1]}, скорость x{args.speed}, Ctrl+C - стоп", file=sys.stderr)
    try:
        while True:
            wall0 = time.monotonic()
            for t, d in grams:
                delay = (t - t0) / args.speed - (time.monotonic() - wall0)
                if delay > 0:
                    time.sleep(delay)
                msg = f"t={t:.1f} " + " ".join(f"{k}={fmt(v)}" for k, v in d.items())
                sock.sendto(msg.encode(), addr)
            if not args.loop:
                break
    except KeyboardInterrupt:
        print("\n# остановлено", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
