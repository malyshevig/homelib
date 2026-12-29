#!/bin/bash
# Создание баз данных сервисов homelib при первой инициализации PostgreSQL.
# Скрипт выполняется образом postgres от имени POSTGRES_USER (суперпользователь)
# из каталога /docker-entrypoint-initdb.d. Идемпотентен: БД создаются только
# если их ещё нет.
set -e

for db in booklib book_metadata book_cards; do
  exists=$(psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -tAc "SELECT 1 FROM pg_database WHERE datname = '$db'")
  if [ "$exists" != "1" ]; then
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
      -c "CREATE DATABASE $db;"
    echo "создана БД: $db"
  else
    echo "БД уже существует: $db"
  fi
done
