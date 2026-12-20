#!/bin/zsh
cd "$(dirname "$0")" || exit 1
umask 077
.venv/bin/python -m app.setup_telegram
echo
read -r "?Нажмите Enter, чтобы закрыть."
