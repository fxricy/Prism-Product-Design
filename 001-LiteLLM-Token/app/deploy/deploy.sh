#!/usr/bin/env bash
# 001-LiteLLM-Token 唯一运维入口（架构 5.3 / 5.6 / 5.7 / 5.8）
# 用法：./deploy.sh {install|upgrade <pkg>|rollback|backup|restore <ts>|status|selfcheck|uninstall}
set -euo pipefail
cd "$(dirname "$0")"
COMPOSE="docker compose -f compose.yaml"
TS=$(date +%Y%m%d%H%M%S)

log()  { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
fail() { printf '[FAIL] %s\n' "$*" >&2; exit 1; }

precheck() {
  command -v docker >/dev/null || fail "未安装 docker"
  docker compose version >/dev/null || fail "未安装 docker compose v2"
  local arch; arch=$(uname -m)
  [ "$arch" = "x86_64" ] || log "WARN 当前架构 $arch，交付包按 x86_64 验证"
  local mem_gb; mem_gb=$(awk '/MemTotal/ {printf "%d", $2/1024/1024}' /proc/meminfo)
  [ "$mem_gb" -ge 4 ] || fail "可用内存 ${mem_gb}GB < 4GB"
  local disk_gb; disk_gb=$(df -BG . | awk 'NR==2 {gsub("G","",$4); print $4}')
  [ "$disk_gb" -ge 20 ] || log "WARN 磁盘剩余 ${disk_gb}GB < 20GB"
  for port in 4000 8080; do
    if command -v ss >/dev/null && ss -ltn | grep -q ":$port "; then fail "端口 $port 已被占用"; fi
  done
}

gen_env() {
  if [ -f .env ]; then
    log "已存在 .env，保留现有密钥"
    return
  fi
  cp .env.example .env
  local pg redis sk kek master
  pg=$(openssl rand -hex 16); redis=$(openssl rand -hex 16)
  sk=$(openssl rand -hex 32); kek=$(openssl rand -hex 32); master="sk-gov-$(openssl rand -hex 24)"
  sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=${pg}|" .env
  sed -i "s|^GOV_DATABASE_URL=.*|GOV_DATABASE_URL=postgresql+asyncpg://gov:${pg}@postgres:5432/gov|" .env
  sed -i "s|^LITELLM_DATABASE_URL=.*|LITELLM_DATABASE_URL=postgresql://gov:${pg}@postgres:5432/litellm|" .env
  sed -i "s|^REDIS_PASSWORD=.*|REDIS_PASSWORD=${redis}|" .env
  sed -i "s|^GOV_REDIS_URL=.*|GOV_REDIS_URL=redis://:${redis}@redis:6379/0|" .env
  sed -i "s|^GOV_SECRET_KEY=.*|GOV_SECRET_KEY=${sk}|" .env
  sed -i "s|^GOV_KEK=.*|GOV_KEK=${kek}|" .env
  sed -i "s|^LITELLM_MASTER_KEY=.*|LITELLM_MASTER_KEY=${master}|" .env
  sed -i "s|^GOV_LITELLM_MASTER_KEY=.*|GOV_LITELLM_MASTER_KEY=${master}|" .env
  chmod 600 .env
  log "已生成 .env（随机密钥，权限 600）"
}

wait_healthy() {
  local timeout=${1:-180} waited=0
  while [ $waited -lt $timeout ]; do
    local bad
    bad=$($COMPOSE ps --format '{{.Service}} {{.Health}}' | awk '$2!="healthy" && $2!="" {print $1}' | grep -E 'postgres|redis' || true)
    if [ -z "$bad" ]; then break; fi
    sleep 5; waited=$((waited + 5))
  done
  $COMPOSE up -d --wait --wait-timeout "$timeout" >/dev/null 2>&1 || log "WARN 部分服务未在 ${timeout}s 内健康"
  $COMPOSE ps
}

cmd_install() {
  precheck
  mkdir -p data/postgres data/redis data/backups reports logs
  gen_env
  log "构建镜像"
  $COMPOSE build
  log "启动依赖（postgres/redis/litellm）"
  $COMPOSE up -d postgres redis litellm
  wait_healthy 180
  log "初始化数据库与种子数据"
  $COMPOSE run --rm --no-deps gov-admin python -m gov.bootstrap init --non-interactive
  log "启动应用（admin/gateway/worker）"
  $COMPOSE up -d gov-admin gov-gateway gov-worker
  wait_healthy 180
  cmd_selfcheck || true
  cat <<EOF
------------------------------------------------------------
控制台：   http://<host>:8080
调用入口： http://<host>:4000/v1
下一步：登录控制台修改初始口令 → 启用规则草稿 → 配置上游 Key → 发放私钥
------------------------------------------------------------
EOF
}

cmd_upgrade() {
  local pkg=${1:-}
  [ -n "$pkg" ] || fail "用法：./deploy.sh upgrade <离线包.tar.gz>"
  precheck
  log "备份当前数据"
  cmd_backup
  local prev; prev=$(grep -E '^GOV_IMAGE=' .env | cut -d= -f2)
  echo "$prev" > .deploy.prev
  log "载入新镜像"
  tar -xzf "$pkg" -C /tmp
  sh -c 'for f in /tmp/images/*.tar; do docker load -i "$f"; done'
  $COMPOSE stop gov-admin gov-gateway gov-worker
  $COMPOSE run --rm --no-deps gov-admin python -m gov.bootstrap migrate
  $COMPOSE up -d
  if ! wait_healthy 300; then
    log "健康门禁失败，自动回滚"
    cmd_rollback
    exit 1
  fi
  log "升级完成"
}

cmd_rollback() {
  local backup; backup=$(ls -1t data/backups/*.dump 2>/dev/null | head -1 || true)
  [ -n "$backup" ] || fail "没有可用备份"
  log "停止应用容器"
  $COMPOSE stop gov-admin gov-gateway gov-worker || true
  log "恢复数据库：$backup"
  $COMPOSE exec -T postgres sh -c "pg_restore --clean --if-exists -U \$POSTGRES_USER -d \$POSTGRES_DB" < "$backup"
  if [ -f .deploy.prev ]; then
    local prev; prev=$(cat .deploy.prev)
    [ -n "$prev" ] && sed -i "s|^GOV_IMAGE=.*|$prev|" .env
  fi
  $COMPOSE up -d
  wait_healthy 180
  log "回滚完成（回滚点之后的调用/事件/审计会丢失）"
}

cmd_backup() {
  mkdir -p "data/backups"
  local out="data/backups/pre-$(date +%Y%m%d%H%M%S).dump"
  $COMPOSE exec -T postgres pg_dump -Fc -U "${POSTGRES_USER:-gov}" -d "${POSTGRES_DB:-gov}" > "$out"
  log "备份完成：$out（KEK 请离线单独保管）"
}

cmd_restore() {
  local ts=${1:-}
  [ -n "$ts" ] || fail "用法：./deploy.sh restore <备份文件>"
  read -r -p "恢复将覆盖当前数据，输入 RESTORE 继续：" confirm
  [ "$confirm" = "RESTORE" ] || fail "已取消"
  $COMPOSE stop gov-admin gov-gateway gov-worker
  $COMPOSE exec -T postgres sh -c "pg_restore --clean --if-exists -U \$POSTGRES_USER -d \$POSTGRES_DB" < "$ts"
  $COMPOSE up -d
  wait_healthy 180
  log "恢复完成"
}

cmd_status() {
  $COMPOSE ps
  echo "---"
  curl -s -m 3 http://localhost:${GOV_CONSOLE_PORT:-8080}/readyz || true; echo
  curl -s -m 3 http://localhost:${GOV_GATEWAY_PORT:-4000}/readyz || true; echo
}

cmd_selfcheck() {
  $COMPOSE exec -T gov-admin python -m gov.selfcheck || fail "自检存在 FAIL 项"
}

cmd_uninstall() {
  read -r -p "将停止并删除容器（保留 data/ 卷），输入 UNINSTALL 继续：" confirm
  [ "$confirm" = "UNINSTALL" ] || fail "已取消"
  $COMPOSE down
  log "容器已移除，数据保留在 data/"
}

case "${1:-}" in
  install)   cmd_install ;;
  upgrade)   cmd_upgrade "${2:-}" ;;
  rollback)  cmd_rollback ;;
  backup)    cmd_backup ;;
  restore)   cmd_restore "${2:-}" ;;
  status)    cmd_status ;;
  selfcheck) cmd_selfcheck ;;
  uninstall) cmd_uninstall ;;
  *) echo "用法：$0 {install|upgrade <pkg>|rollback|backup|restore <file>|status|selfcheck|uninstall}"; exit 2 ;;
esac
