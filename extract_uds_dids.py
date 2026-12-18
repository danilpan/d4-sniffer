#!/usr/bin/env python3
"""
Разбор UDS-запросов/ответов (сервис 0x22 ReadDataByIdentifier) из candump-лога
сниффера - находит, какие DID опрашивает внешний диагностический прибор
(ThinkDiag и т.п.), и декодирует ответы.

Сниффер - пассивный (LISTEN_ONLY), сам ничего не передаёт - он просто видит
ВСЕ кадры на шине, включая запросы любого подключённого диагностического
прибора. Так нашли DID 0xF40C (обороты) и 0x03F2 (уровень масла), см.
CLAUDE.md -> "Реверс ThinkDiag".

Использование:
  python3 extract_uds_dids.py d4_raw_2026-12-17.log
  python3 extract_uds_dids.py d4_raw_2026-12-17.log --window 580 650
  python3 extract_uds_dids.py d4_raw_2026-12-17.log --did 0xF40C
  python3 extract_uds_dids.py d4_raw_2026-12-17.log --req-id 7E0 --resp-id 7E8

По умолчанию ищет пары запрос/ответ на 7E0/7E8 (ECU #1, самый частый адрес
для PCM/ECM). Если диагностика шла с другим ECU (трансмиссия, компрессор
подвески обычно отвечают на 7E1/7E9 и т.д.) - указать --req-id/--resp-id.
"""
import argparse
import re
import sys
from collections import defaultdict


def parse_log(path, req_id, resp_id):
    req_frames = []
    resp_frames = []
    pat = re.compile(r'\((\d+\.\d+)\) can0 ([0-9A-Fa-f]+)#([0-9A-Fa-f]+)')
    with open(path, errors="ignore") as f:
        for line in f:
            m = pat.match(line)
            if not m:
                continue
            t = float(m.group(1))
            can_id = m.group(2).upper()
            data = bytes.fromhex(m.group(3))
            if can_id == req_id:
                req_frames.append((t, data))
            elif can_id == resp_id:
                resp_frames.append((t, data))
    return req_frames, resp_frames


def reassemble_isotp(frames):
    """ISO-TP: одиночный кадр (0x0N), первый (0x1N NN), последующие (0x2N)."""
    messages = []
    cur = None
    for t, data in frames:
        if not data:
            continue
        pci = data[0]
        kind = pci >> 4
        if kind == 0x0:
            length = pci & 0x0F
            messages.append((t, data[1:1 + length]))
            cur = None
        elif kind == 0x1:
            length = ((pci & 0x0F) << 8) | data[1]
            cur = {"start": t, "len": length, "buf": bytearray(data[2:8])}
        elif kind == 0x2:
            if cur is not None:
                cur["buf"].extend(data[1:8])
                if len(cur["buf"]) >= cur["len"]:
                    messages.append((cur["start"], bytes(cur["buf"][:cur["len"]])))
                    cur = None
    return messages


def requests_with_did(frames):
    """Однокадровые запросы '03 22 <DID_hi> <DID_lo>' -> (t, did)."""
    out = []
    for t, data in frames:
        if len(data) >= 4 and data[0] == 0x03 and data[1] == 0x22:
            did = (data[2] << 8) | data[3]
            out.append((t, did))
    return out


def responses_by_did(messages):
    """Собранные UDS-сообщения -> {did: [(t, value_bytes), ...]} для позитивных
    ответов (0x62 + DID + данные); негативные (0x7F) пропускаются."""
    out = defaultdict(list)
    for t, payload in messages:
        if len(payload) >= 3 and payload[0] == 0x62:
            did = (payload[1] << 8) | payload[2]
            out[did].append((t, payload[3:]))
    return out


def guess_value(raw):
    """Простые эвристики формул - то, что уже подтвердилось (A*256+B)/4 для
    оборотов, raw/10 для уровня масла, raw-40 - классическая формула для
    температур во многих OBD2 PID (0x05, 0x0F и т.п.)."""
    guesses = []
    if len(raw) == 1:
        b = raw[0]
        guesses.append(f"raw={b}")
        guesses.append(f"raw-40={b - 40} (темп.?)")
        guesses.append(f"raw/10={b / 10:.1f}")
        guesses.append(f"raw/2={b / 2:.1f}")
    elif len(raw) == 2:
        v = (raw[0] << 8) | raw[1]
        guesses.append(f"raw16={v}")
        guesses.append(f"raw16/4={v / 4:.1f} (как RPM)")
        guesses.append(f"raw16/10={v / 10:.1f}")
        guesses.append(f"raw16-40={v - 40}")
    guesses.append(f"hex={raw.hex()}")
    return guesses


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logfile")
    ap.add_argument("--req-id", default="7E0", help="ID запросов диагностического прибора (по умолчанию 7E0)")
    ap.add_argument("--resp-id", default="7E8", help="ID ответов ECU (по умолчанию 7E8)")
    ap.add_argument("--window", nargs=2, type=float, metavar=("T0", "T1"),
                     help="ограничить анализ окном времени (секунды от начала лога)")
    ap.add_argument("--did", help="показать только один DID (например 0xF40C), с полной историей значений во времени")
    args = ap.parse_args()

    req_frames, resp_frames = parse_log(args.logfile, args.req_id.upper(), args.resp_id.upper())
    if args.window:
        t0, t1 = args.window
        req_frames = [(t, d) for t, d in req_frames if t0 <= t <= t1]
        resp_frames = [(t, d) for t, d in resp_frames if t0 <= t <= t1]

    print(f"Запросов на {args.req_id}: {len(req_frames)}, кадров-ответов на {args.resp_id}: {len(resp_frames)}")
    reqs = requests_with_did(req_frames)
    messages = reassemble_isotp(resp_frames)
    by_did = responses_by_did(messages)

    if args.did:
        target = int(args.did, 16)
        vals = by_did.get(target, [])
        print(f"\nDID 0x{target:04X}: {len(vals)} ответов")
        for t, raw in vals:
            print(f"  t={t:10.3f}  {'  '.join(guess_value(raw))}")
        return

    req_dids = sorted({did for _, did in reqs})
    print(f"\nУникальных DID в запросах: {len(req_dids)}")
    print(f"Уникальных DID с позитивным ответом: {len(by_did)}")
    print("\nDID, запрошенные БЕЗ позитивного ответа (NRC/ошибка или не успели ответить):")
    for did in req_dids:
        if did not in by_did:
            print(f"  0x{did:04X}")

    print("\nDID с ответами (первое и последнее значение, если менялось):")
    for did in sorted(by_did):
        vals = by_did[did]
        first_t, first_raw = vals[0]
        last_t, last_raw = vals[-1]
        if first_raw == last_raw:
            print(f"  0x{did:04X}  ({len(vals)}x, неизменно)  {'  '.join(guess_value(first_raw))}")
        else:
            print(f"  0x{did:04X}  ({len(vals)}x, менялось)  t={first_t:.1f}: {first_raw.hex()}  ->  t={last_t:.1f}: {last_raw.hex()}")


if __name__ == "__main__":
    main()
