#!/bin/zsh
cd "$(dirname "$0")" || exit 1
umask 077
url="http://127.0.0.1:8791"

# Открываем браузер, когда сервер уже отвечает.
smartvision_is_running() {
  curl --noproxy '*' -fsS --max-time 1 "$url/" 2>/dev/null | grep -q '<title>SmartVision'
}

if smartvision_is_running; then
  open "$url"
  exit 0
fi

echo "SmartVision · $url"
echo "Оставьте это окно открытым. Чтобы остановить сайт, нажмите Ctrl+C."
(
  for attempt in {1..40}; do
    if smartvision_is_running; then
      open "$url"
      break
    fi
    sleep 0.25
  done
) &
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8791
