#!/bin/bash
# Периодические скриншоты экрана Mac (зеркало iPhone/ThinkDiag через QuickTime
# Player - File > New Movie Recording > источник = iPhone) во время поездки.
# Разбор - потом, не в реальном времени (см. CLAUDE.md "Реверс ThinkDiag").
#
# Использование:
#   ./capture_thinkdiag_screenshots.sh [интервал_в_секундах] [папка]
# По умолчанию: интервал 10с, папка thinkdiag_capture/screenshots_<дата>/
#
# Имя файла хранит точное время (до секунды) - этим синхронизируем со
# временем в логе сниффера (как раньше делали вручную через `date` рядом с
# `tail` лога).
#
# Остановить: Ctrl+C (или kill процесса, PID печатается при старте).

set -euo pipefail

INTERVAL="${1:-10}"
DIR="${2:-$(dirname "$0")/thinkdiag_capture/screenshots_$(date +%Y-%m-%d)}"

mkdir -p "$DIR"
echo "Скриншоты каждые ${INTERVAL}с -> $DIR"
echo "PID: $$"

while true; do
  TS="$(date +%Y-%m-%dT%H-%M-%S)"
  screencapture -x "$DIR/thinkdiag_${TS}.png"
  sleep "$INTERVAL"
done
