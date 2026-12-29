#!/bin/sh
# 首次初始化：创建 LiteLLM 独立库（gov 库由 POSTGRES_DB 自动创建）
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    SELECT 'CREATE DATABASE litellm'
    WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'litellm')\gexec
EOSQL
