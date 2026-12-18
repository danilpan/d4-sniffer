#!/bin/bash
# Периодические скриншоты экрана iPhone (ThinkDiag) по USB во время поездки.
# Разбор - потом, не в реальном времени. Имя файла хранит время с точностью
# до миллисекунд - так сверяем со временем в логе сниффера.
#
# Требования: iPhone по USB, разблокирован, "Доверять", включён Режим
# разработчика (Настройки > Конфиденциальность и безопасность).
# Нужен venv с pymobiledevice3: python3 -m venv .venv-pmd3 &&
#   .venv-pmd3/bin/pip install pymobiledevice3
#
# Использование:
#   ./capture_thinkdiag_iphone.sh [интервал_с=3] [папка] [png|jpg=jpg]
# По умолчанию: thinkdiag_shots/<дата-время старта>/, JPEG (PNG ~5 МБ/кадр,
# ~6 ГБ/час при интервале 3с; JPEG в разы меньше).
#
# Остановить: Ctrl+C.

set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PMD3="$HERE/.venv-pmd3/bin/pymobiledevice3"
INTERVAL="${1:-3}"
DIR="${2:-$HERE/thinkdiag_shots/$(date +%Y-%m-%d_%H-%M-%S)}"
FMT="${3:-jpg}"

[ -x "$PMD3" ] || { echo "Нет $PMD3 - создай venv (см. шапку скрипта)"; exit 1; }
mkdir -p "$DIR"
TMP="$DIR/.tmp.png"
echo "Скриншоты каждые ${INTERVAL}с (${FMT}) -> $DIR"
echo "PID: $$  (остановка: Ctrl+C)"

trap 'echo; echo "Остановлено. Кадров: $(ls "$DIR" | grep -c "^thinkdiag_")"; rm -f "$TMP"; exit 0' INT TERM

FAILS=0
while true; do
  START=$(python3 -c 'import time;print(time.time())')
  TS="$(date +%Y-%m-%dT%H-%M-%S).$(python3 -c 'import time;print("%03d"%(int(time.time()*1000)%1000))')"
  if "$PMD3" developer dvt screenshot "$TMP" >/dev/null 2>&1 && [ -s "$TMP" ]; then
    if [ "$FMT" = "png" ]; then
      mv "$TMP" "$DIR/thinkdiag_${TS}.png"
    else
      sips -s format jpeg -s formatOptions 90 "$TMP" --out "$DIR/thinkdiag_${TS}.jpg" >/dev/null 2>&1 && rm -f "$TMP"
    fi
    FAILS=0
  else
    FAILS=$((FAILS+1))
    echo "$(date +%T) сбой снимка (подряд: $FAILS) - телефон заблокирован/отключён?"
  fi
  # держим ровный шаг: вычитаем время, потраченное на снимок
  python3 - "$START" "$INTERVAL" <<'PY'
import sys,time
s,i=float(sys.argv[1]),float(sys.argv[2])
time.sleep(max(0.0,s+i-time.time()))
PY
done
