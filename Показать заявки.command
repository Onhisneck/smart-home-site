#!/bin/zsh
cd "$(dirname "$0")" || exit 1
echo "SmartVision · Последние 10 заявок"
echo
if [[ -f local/requests.sqlite3 ]]; then
  sqlite3 -readonly -line local/requests.sqlite3 '
    SELECT id AS "Номер",
           datetime(created_at, "unixepoch", "+8 hours") AS "Иркутск",
           name AS "Имя", phone AS "Телефон",
           property_type AS "Объект", comment AS "Комментарий",
           CASE status WHEN "local" THEN "Только в базе"
                       WHEN "pending" THEN "В очереди"
                       WHEN "sent" THEN "Отправлено"
                       WHEN "failed" THEN "Ошибка доставки"
           END AS "Telegram"
    FROM requests ORDER BY id DESC LIMIT 10;
    SELECT count(*) AS "Всего заявок" FROM requests;'
else
  echo "Заявок ещё нет. Сначала запустите сайт."
fi
echo
read -r "?Нажмите Enter, чтобы закрыть."
