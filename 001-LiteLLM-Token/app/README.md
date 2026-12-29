# 001-LiteLLM-Token · 治理层核心实现（app）

项目：001-LiteLLM-Token（基于 LiteLLM 的 token 治理系统）
本期目标：按《架构说明 v0.1》《需求清单 v1.2》实现可运行的核心链路，交付内部验证 demo。
代码位置：`001-LiteLLM-Token/app/`（含后端 `src/gov`、控制台前端 `web`、部署件 `deploy`、自测 `tests`）。

---

## 1. 本期交付范围

| 模块 | 实现内容 |
| --- | --- |
| `gov-gateway`（数据面） | OpenAI 兼容代理（`/v1/chat/completions` 含流式、`/v1/embeddings`、`/v1/models`）；私钥鉴权（库内只存 SHA-256 + 末四位）；模型范围校验；黑白名单（黑优先，白名单跳过内容检测）；会话识别与封禁；入向/出向 DLP（规则引擎 + 行为引擎）；两级额度（私钥 → 部门）与 429 双码；RPM/TPM 限流；成本记账与复算；请求/调用记录 |
| `gov-admin`（管理面） | 12 页控制台与配套 API（总览、私钥、额度、组织、内容规则、行为规则、告警中心、黑白名单、调用明细、操作记录、模型与价目、系统与通知）；导航按需求 8.3 分 6 组；顶栏站内通知（铃铛 + 未读面板）；SPA 静态托管；会话/Cookie 鉴权 + CSRF；操作记录 |
| `gov-worker` | outbox 通知投递（站内通知落库，标题含事件号/动作/规则名）、封禁到期解除、保留期清理、行为基线重建、心跳 |
| LiteLLM | `deploy/config/litellm.generated.yaml`（模型路由 + 主密钥 + 关闭企业版能力） |
| 存储 | PostgreSQL 16（唯一事实源，29 张业务表 + `alembic_version`）；Redis（鉴权缓存、封禁标记、限流、行为窗口、pub/sub，均为易失状态） |
| 部署 | `deploy/compose.yaml` 一键启动（postgres / redis / litellm / gov-admin / gov-gateway / gov-worker），`deploy/deploy.sh` 提供 install / upgrade / rollback / backup / restore / status / selfcheck / uninstall |

不在本期范围内，且**未实现**：LiteLLM 企业版能力、纳管率/覆盖率类指标、真实上游密钥入库（真实 Key 只允许写在本机 `.env`）。

## 2. 服务与端口

| 服务 | 地址 | 说明 |
| --- | --- | --- |
| 控制台（gov-admin） | http://localhost:8080 | Vue 3 SPA + `/api/admin/v1/**`；`/healthz`、`/readyz` |
| 调用入口（gov-gateway） | http://localhost:4000/v1 | OpenAI 兼容；`/healthz`、`/readyz`、`/metrics`（Prometheus） |
| LiteLLM 内网路由 | http://litellm:4001 | 仅容器内网可达（`internal` 网络） |
| PostgreSQL / Redis | `postgres:5432` / `redis:6379` | 仅容器内网可达 |

数据面请求头：`Authorization: Bearer sk-...`（必填）、`X-Session-Id`（可选，缺省按私钥+IP 派生会话）。
响应头：`X-Request-Id`、`X-DLP-Result`（如 `in=pass;out=alert`）、`X-Event-Id`、`X-Quota-Remaining`。

## 3. 目录结构

```
001-LiteLLM-Token/app/
├── pyproject.toml              # 后端依赖（Python >= 3.11）
├── alembic.ini                 # 迁移入口（script_location = src/gov/migrations）
├── src/gov/
│   ├── common/                 # 配置、DB、缓存、错误码、周期、ID、加解密、日志、指标、界面配置存储
│   ├── models/                 # SQLAlchemy 2.0 模型（29 张表）
│   ├── migrations/             # Alembic 迁移（0001_init）
│   ├── dlp/                    # 规则解析 / Aho-Corasick 自动机 / 规则引擎 / 行为引擎 / 脱敏
│   ├── governance/             # 治理管线、额度、限流、名单、会话、事件、价目
│   ├── integrations/           # LiteLLM 客户端（含 mock 上游）
│   ├── gateway/                # 数据面 FastAPI 应用
│   ├── admin/                  # 管理面 FastAPI 应用（路由 + 服务 + 序列化 + 审计）
│   ├── worker/                 # 后台任务
│   ├── bootstrap.py            # migrate / init / seed-demo / seed-rules
│   └── selfcheck.py            # 自检（输出 JSON 报告）
├── web/                        # Vue 3 + TS + Vite + ECharts 控制台（12 页）
├── deploy/
│   ├── compose.yaml            # 一键启动
│   ├── deploy.sh               # 运维入口
│   ├── Dockerfile.admin        # 多阶段构建（Node 构建前端 → Python 运行时）
│   ├── Dockerfile.gateway
│   ├── .env.example            # 环境变量模板（真实密钥只写本机 .env）
│   ├── config/                 # config.yaml（部署级参数）+ litellm.generated.yaml
│   ├── rules/                  # default_rules.md（R-001~R-007）、behavior_rules.md（B-001~B-004）、wordlists.md
│   ├── prices/prices_v1.csv    # 价目 v1（CNY）
│   └── scripts/init-db.sh      # 首次创建 litellm 库
└── tests/e2e_chain.py          # 核心链路端到端自测（33 项断言）
```

## 4. 快速启动

### 4.1 Docker Compose（交付形态）

前置：Docker 24+ 与 Compose v2，可用内存 ≥ 4GB，端口 4000/8080 空闲。

```bash
cd 001-LiteLLM-Token/app/deploy
cp .env.example .env      # 或直接执行 ./deploy.sh install（自动生成随机密钥）
./deploy.sh install       # 构建镜像 → 起依赖 → 迁移 + 初始化 → 起应用 → 自检
./deploy.sh status        # 查看容器与 /readyz
./deploy.sh selfcheck     # 容器内自检
```

`deploy.sh install` 依次完成：生成 `.env`（随机 Postgres/Redis/Secret/KEK/LiteLLM 主密钥，权限 600）→ `docker compose build` → 启动 postgres/redis/litellm → `python -m gov.bootstrap init --non-interactive` → 启动 gov-admin/gov-gateway/gov-worker → `python -m gov.selfcheck`。

上游模型 Key 只需写在本机 `deploy/.env`（`OPENAI_API_KEY` / `DEEPSEEK_API_KEY` / `DASHSCOPE_API_KEY`），随后在控制台「模型与价目」为通道补凭据；不配 Key 时可用 `GOV_UPSTREAM_MODE=mock` 走内置演示上游。

### 4.2 无 Docker 的本地验证路径（本次自测实际使用）

本沙箱无 Docker，自测用「真实 PostgreSQL 16 + fakeredis 等价替身 + mock 上游」跑通同一套代码，步骤可复现：

```bash
cd 001-LiteLLM-Token/app
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"          # dev 额外包含 pytest / fakeredis / pgserver

# 1) 启动一个本地 PostgreSQL 16（pgserver 内置二进制，cleanup_mode=None 保持常驻）
python - <<'PY'
import pgserver
srv = pgserver.get_server("/tmp/pg-001", cleanup_mode=None)
try:
    srv.psql("CREATE DATABASE gov_app")
except Exception:
    pass
print("URI:", srv.get_uri())     # postgresql://postgres:@/postgres?host=/tmp/pg-001
PY

# 2) 指向本地库、内存 Redis、mock 上游
export GOV_DATABASE_URL="postgresql+asyncpg://postgres@/gov_app?host=/tmp/pg-001"
export GOV_REDIS_MODE=memory
export GOV_UPSTREAM_MODE=mock
export GOV_ADMIN_PASSWORD='Gov@Demo!2027x'
export GOV_GATEWAY_BASE_URL="http://localhost:4000/v1"

# 3) 迁移 + 初始化 + 演示数据
python -m gov.bootstrap init --with-demo-data

# 4) 构建控制台前端（产物在 web/dist，admin 直接托管）
cd web && npm ci && npm run build && cd ..

# 5) 启动三个进程（各开一个终端）
uvicorn gov.admin.app:app   --host 127.0.0.1 --port 8080
uvicorn gov.gateway.app:app --host 127.0.0.1 --port 4000
python -m gov.worker
```

说明：`GOV_REDIS_MODE=memory` 用 fakeredis 作等价替身，语义一致但**不跨进程**，因此 worker 心跳/跨进程 pub-sub 在 memory 模式下不参与校验；生产与 compose 方式一律使用真实 Redis。

### 4.3 前端

```bash
cd 001-LiteLLM-Token/app/web
npm ci        # 或 npm install
npm run dev   # 开发（Vite 代理到 :8080）
npm run build # 产出 dist/，由 gov-admin 托管（GOV_STATIC_DIR）
```

技术栈：Vue 3 + TypeScript + Vite + vue-router + ECharts；视觉 token 取自《原型 v1.2》（暖白 `#F7F6F3`、深松绿 `#1F4D3F`、行高 56、卡片内边距 24、圆角 10）。

## 5. 环境变量

部署参数来自环境变量（前缀 `GOV_`）/ `.env`；部署级只读参数在 `deploy/config/config.yaml`；界面可改项入数据库 `config_items`（优先级：界面 > 文件 > 内置默认）。

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `GOV_CONSOLE_PORT` / `GOV_GATEWAY_PORT` | 8080 / 4000 | 对外端口 |
| `GOV_DATABASE_URL` | `postgresql+asyncpg://gov:gov@localhost:5432/gov` | 治理库（唯一事实源） |
| `GOV_REDIS_URL` / `GOV_REDIS_MODE` | `redis://localhost:6379/0` / `redis` | `redis` 生产；`memory` 无 Redis 时的等价替身 |
| `GOV_LITELLM_BASE_URL` / `GOV_LITELLM_MASTER_KEY` | `http://litellm:4001` / `sk-gov-master-change-me` | 内网路由引擎地址与主密钥 |
| `GOV_UPSTREAM_MODE` | `litellm` | `litellm` 真实转发；`mock` 内置演示上游（无凭据自测） |
| `GOV_GATEWAY_BASE_URL` | `http://localhost:4000/v1` | 接入指引里展示的 baseURL |
| `GOV_SECRET_KEY` | 内置占位 | 会话令牌/哈希盐；生产必须替换 |
| `GOV_KEK` | 空（由 secret_key 派生，仅 demo） | 上游凭据 AES-GCM 加密主密钥，生产必须独立配置并离线保管 |
| `GOV_ADMIN_USERNAME` / `GOV_ADMIN_PASSWORD` | `admin` / 空 | 初始管理员；留空则首启随机生成并只打印一次 |
| `GOV_COOKIE_SECURE` | `false` | HTTPS 部署置 `true` |
| `GOV_ENV_LABEL` / `GOV_LOG_LEVEL` | `demo` / `INFO` | 环境标识（控制台右上角展示）/ 日志级别 |
| `GOV_CONFIG_FILE` | `deploy/config/config.yaml` | 部署级参数文件 |
| `GOV_STATIC_DIR` | `web/dist` | 控制台静态资源目录（compose 内为 `/app/web/dist`） |
| `GOV_SEED_DEMO` | `0` | 置 `1` 时 `init` 自动写入演示组织与私钥 |
| `GOV_TRUST_FORWARDED_FOR` | `true` | 是否信任反代 `X-Forwarded-For` |
| `TZ` / `GOV_TIMEZONE` | `Asia/Shanghai` | 时区（额度按自然月、事件编号按天） |

`deploy/config/config.yaml` 关键项：保留期（调用 180 天 / 事件 180 天 / 审计 365 天）、DLP 扫描上限 128KB 与 `fail_mode: open`、会话默认封禁 30 分钟（指纹模式 15 分钟）、行为工作时间窗 `09:00-19:00` / `1-5`、额度默认单位 `token` 与自然月周期。

## 6. 数据库迁移与种子数据

```bash
python -m gov.bootstrap migrate                 # 仅迁移到 head（Alembic 0001_init）
python -m gov.bootstrap init --non-interactive  # 迁移 + 管理员 + 界面配置 + 价目 v1 + 词表 + 默认规则草稿 + 行为场景草稿 + 通道骨架
python -m gov.bootstrap init --with-demo-data   # 以上 + 演示组织/人员/私钥（明文只打印一次）
python -m gov.bootstrap seed-demo               # 只补演示组织与私钥
python -m gov.bootstrap seed-rules              # 重新导入词表与默认规则（生成新草稿）
```

初始化产物：

- 管理员 `admin`（`must_change_password=true`，首登强制改密）
- 价目 v1（3 个模型，CNY），生效
- 词表 `WS-001`；默认内容规则 7 条（**草稿态，未生效**，需在「内容规则」页确认启用）
- 示例行为规则 4 条（**默认停用**，按架构 A-1 需管理员显式启用）
- 模型通道骨架 3 个（停用，待补上游凭据）
- `--with-demo-data` 时：研发部 D01（预算 5000 万 token/月）、市场部 D02（2000 万）、3 名人员与 3 把私钥（每人 1000 万 token/月）

事件编号按天递增（`EVT-YYYYMMDD-NNNN`，取库内当日最大值，冲突重试）；调用号 `REQ-XXXXXXXX`；私钥明文仅发放/续期时返回一次，库内仅存 SHA-256 与末四位。

## 7. 测试账号

| 用途 | 账号 | 口令 | 说明 |
| --- | --- | --- | --- |
| 控制台 | `admin` | 由 `GOV_ADMIN_PASSWORD` 决定；本次自测环境为 `Gov@Demo!2027x` | 首登强制改密；连续失败 5 次锁定 |
| 数据面 | 演示私钥 `litellm-e1008-01` 等 | 初始化时打印 `sk-gov-...` 明文 | 也可在「私钥管理」页新发放，明文仅展示一次 |

控制台登录后可用的验证入口：`/login` → 总览；右上角「修改密码 / 退出」。

## 8. 核心链路手工验证

```bash
# 0) 登录（Cookie 会话 + CSRF；后续写操作需带 X-CSRF-Token）
CSRF=$(curl -s -c c.txt -X POST http://localhost:8080/api/admin/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"Gov@Demo!2027x"}' | jq -r .csrf_token)

# 1) 启用内容规则草稿（v1 → active），网关 30 秒内热加载生效
VID=$(curl -s -b c.txt http://localhost:8080/api/admin/v1/rules/versions | jq -r '.items[] | select(.status=="draft") | .id' | head -1)
curl -s -b c.txt -H "X-CSRF-Token: $CSRF" -X POST http://localhost:8080/api/admin/v1/rules/versions/$VID/activate

# 2) 正常调用（SECRET = 初始化时打印的演示私钥明文，或在「私钥管理」页新发放）
SECRET='sk-...'
curl -s -i http://localhost:4000/v1/chat/completions \
  -H "Authorization: Bearer $SECRET" -H 'X-Session-Id: SESS-DEMO' \
  -H 'Content-Type: application/json' \
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"你好"}]}'

# 3) 规则阻断（入向身份证号 → 403 dlp_blocked，响应含 event_id）
curl -s http://localhost:4000/v1/chat/completions -H "Authorization: Bearer $SECRET" \
  -H 'Content-Type: application/json' \
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"核对身份证 110101199001011234"}]}'

# 4) 行为阈值：在「行为规则」页启用 B-001（或新建 key 维度 request_count 场景），
#    10 分钟内超过阈值 → 403 behavior_blocked，并按场景配置封禁会话
#    被封禁会话再次调用 → 403 session_banned；解封后立即恢复 200

# 5) 黑名单：POST /api/admin/v1/lists {side:block, object_type:account, ...} → 403 blocklisted
#    白名单：same object_type:account, side:allow → 放行且 X-DLP-Result: skipped（仍记账）

# 6) 额度：私钥配额用尽 → 429 quota_key；部门总额用尽 → 429 quota_dept
# 7) 事件处置：POST /api/admin/v1/events/{id}/dispose {action:confirm} → 事件与调用双向回链
# 8) 操作记录：/api/admin/v1/audit-logs 覆盖 key.issue / key.renew / key.revoke / rules.activate /
#    session.ban / event.confirm / list.create
```

完整断言见 `tests/e2e_chain.py`（33 项，覆盖 A/B/C/D/E/F 组与 M1-3、M7-4、P1、P7）：

```bash
GOV_ADMIN_PASSWORD='Gov@Demo!2027x' python tests/e2e_chain.py \
  --console http://127.0.0.1:8080 --gateway http://127.0.0.1:4000
```

## 9. 自测记录（2026-12-29，无 Docker 沙箱）

环境：PostgreSQL 16（pgserver 真实实例，socket `/home/trae/pg/001`，库 `gov_app`）、`GOV_REDIS_MODE=memory`、`GOV_UPSTREAM_MODE=mock`、admin `:8080` / gateway `:4000` / worker 常驻、Alembic head `fc36d1605d0f`。

| 编号 | 项目 | 命令 / 方式 | 结果 |
| --- | --- | --- | --- |
| S-1 | 数据库迁移 | `python -m gov.bootstrap migrate` | PASS，29 张业务表 + `alembic_version` |
| S-2 | 初始化与种子 | `python -m gov.bootstrap init --with-demo-data` | PASS，管理员/价目/词表/规则草稿/行为场景/通道（mock 模式启用）/演示私钥 |
| S-3 | 内置自检 | `python -m gov.selfcheck` | **PASS**，14 项全通过（连接、迁移版本、表数、写测试、规则版本、词表、价目、通道、缓存 TTL、worker 心跳、LiteLLM 健康、规则包解析） |
| S-4 | 核心链路端到端 | `python tests/e2e_chain.py` | **45 项 PASS**（首跑含首登改密）/ **44/44 PASS**（复跑） |
| S-5 | 控制台 12 页巡检 | Playwright（Chromium 1440×1000）逐页打开并截图 | 12 条路由全部渲染、无页面横向滚动、**表格无内部溢出**（table.scrollWidth = 容器宽）、**0 console error、0 个 4xx/5xx** |
| S-6 | 视觉与信息架构 | 同上，读取计算样式与 DOM | 辅助文字 `#6B726D`：页面底 **4.57:1**、卡片底 **4.94:1**（≥4.5:1）；导航 **6 组**（总览/私钥与额度/组织/行为防护/记录/配置）；顶栏通知铃铛 + 未读面板可用 |
| S-7 | 健康检查 | `curl /readyz`（admin、gateway） | `{"status":"ready","checks":{"database":"ok","redis":"ok","litellm":"ok","rules":"ok"}}` |

S-4 断言明细（全部 PASS）：管理员登录（首跑含首登强制改密）/ 私钥发放与绑定 / 接入指引（baseURL + cURL + Python + 双 429 码）/ 数据面正常调用 200 / 模型范围 `model_not_allowed` / 无效私钥 `invalid_key` / 规则导入并启用 / 入向阻断 `dlp_blocked` / 入向告警放行 / 出向阻断 / 出向告警 / **规则试跑与网关均按 rule_id 归属关键词规则（R-902 告警不被 R-007 吞掉）** / 黑名单 `blocklisted` / 白名单 `skipped` 且仍记账 / 名单冲突黑优先 / **行为阈值边界：第 5 次才阻断（threshold=4）** / 联动封禁会话 / 封禁拦截 `session_banned` / 解封 / 解封后立即 200 / 事件回链调用 / 事件处置 / 调用回链事件 / 成本复算误差 0（抽样 20 条）/ 私钥配额 429 `quota_key` / 部门总额 429 `quota_dept` / 额度恢复后 200 / **自然耗尽 429 `quota_key`** / **跨月惰性重置后恢复 200** / **停用模型 403 `model_not_allowed` 且不产生成本** / **停用模型不出现在 `/v1/models`** / **已过期状态可直接筛选** / 回收后立即 401 / 操作记录 7/7 / 总览统计 / 防护状态 / 告警中心 / 封禁 Tab / **CSV 导出字段与 4 位小数成本** / **站内通知可查询与标记已读**。

S-5/S-6 巡检数据（2026-12-29 修复轮）：总览 5 行、私钥 15、额度 21、组织 6、内容规则 7、行为规则 7、告警中心 18、黑白名单 6、调用明细 20、操作记录 20、模型与价目 1、系统与通知 8；调用明细表宽 1138px = 容器 1138px（修复前 1196px）。

复跑：`python -m gov.selfcheck` 会写出 `reports/selfcheck-<时间戳>.json`（已 gitignore）；`tests/e2e_chain.py` 每次新建自测部门/人员/私钥，其中「跨月重置」用例需要 `GOV_DATABASE_URL` 可直连（用 asyncpg 把 `api_keys.period` 改到 `2000-01`），其余全走 HTTP；行为阈值用例需等待网关 30 秒场景缓存过期，整体约 3 分钟。

## 10. 12 页与控制台 API 对照

| 页面 | 路由 | 主要 API |
| --- | --- | --- |
| 运营总览 | `/` | `/overview/summary`、`/overview/trend`、`/overview/protection`、`/overview/alerts` |
| 私钥管理 | `/keys` | `/keys`（发放/续期/回收/详情/接入指引） |
| 额度与限额 | `/quotas` | `/quotas`、`/quota-denials`、`/departments/{id}/budget` |
| 组织与人员 | `/org` | `/departments`、`/members` |
| 内容规则 | `/rules` | `/rules`、`/rules/import`、`/rules/versions`（启用/回滚/放弃）、`/rules/test-run` |
| 行为规则 | `/behaviors` | `/behaviors/scenarios`（增改/启停）、`/behaviors/versions`、`/behaviors/import`、`/behaviors/preview` |
| 告警中心 | `/events` | `/events`（筛选/详情/处置/批量处置）、`/sessions/bans`（封禁/解封） |
| 黑白名单 | `/lists` | `/lists`（增删改） |
| 调用明细 | `/calls` | `/calls`、`/calls/{request_id}` |
| 操作记录 | `/audit` | `/audit-logs`、`/audit-logs/{id}` |
| 模型与价目 | `/models` | `/channels`（凭据/测试）、`/prices/versions`、`/prices/items` |
| 系统与通知（含顶栏通知） | `/settings` | `/settings`（含 `notify.*` 站内通知项）、`/notifications`、`/notifications/{id}/read`、`/notifications/read-all`、`/system/selfcheck/last`、`/system/config/apply-from-file` |

导出统一走 `GET /api/admin/v1/exports/{calls|events|audit-logs}.csv`；`calls` 导出为 24 列（含人员/部门/HTTP 状态/DLP 结果/命中规则/事件编号/价目版本），成本 4 位小数，状态为中文标签，与调用明细页字段一致（H-2）。

数据面错误码：`invalid_key`(401)、`model_not_allowed`（含模型停用）/ `blocklisted` / `session_banned` / `dlp_blocked` / `behavior_blocked`(403)、`payload_too_large`(413)、`quota_key` / `quota_dept` / `rate_limited`(429)、`upstream_error`(502)、`internal_error`(500)；全部返回 OpenAI 风格 `{"error":{code,message,type,param,request_id,...}}` 并带 `X-Request-Id`。私钥「额度耗尽」不再改写状态，统一由额度检查返回 429；`exhausted` 仅作为历史数据兼容标记（鉴权放行、额度检查拦截）。

## 11. 已知限制与偏差（相对架构 v0.1 / 需求 v1.2）

1. **额度与封禁的即时性**：为满足「回收/解封/停用立即生效」，鉴权缓存命中后仍直查 `api_keys.status/expires_at` 与 `members.status`，封禁判定直查 `session_bans`，通道状态与档位每请求直查 `channels`；架构原方案为纯缓存 + pub/sub 失效。代价是每请求多 2～3 次轻量索引查询。
2. **流式响应**：出向 DLP 不逐块检测（架构允许「流式不做出向检测」），用量按上游 `usage` 或估算并标记 `estimated=true`；非流式路径完整检测。
3. **`GOV_REDIS_MODE=memory`**：仅用于无 Redis 的沙箱验证，跨进程状态（worker 心跳、pub/sub 失效广播）不可见；生产/compose 必须使用真实 Redis。
4. **上游凭据**：本沙箱无真实厂商 Key，全部验证走 `GOV_UPSTREAM_MODE=mock`（内置上游支持正常应答、`__echo__:` 与 `__echo_b64__:` 标记用于出向 DLP 测试）；真实转发路径代码已就绪但未用真实 Key 打通。
5. **LiteLLM 镜像**：`compose.yaml` 使用 `ghcr.io/berriai/litellm:main-stable`，本沙箱未能拉取镜像，LiteLLM 容器未实际启动；网关对 LiteLLM 的访问在 mock 模式下由内置客户端替代。
6. **接口细节**（不影响链路，已知待打磨）：`GET /keys` 未分页；私钥详情未含封禁信息；接入指引未列 `rate_limited`；`GET /events` 未支持按 `request_id` 过滤；`/exports/*.csv` 未应用页面筛选条件；`POST /channels/{id}/test` 实为全局健康检查；`/quota-denials.total_count` 为结果窗口计数。
7. **本次未执行**：`docker compose up` 全链路（沙箱无 Docker 与镜像），`deploy.sh` 各子命令仅做静态审阅；上线前需在具备 Docker 的环境跑一遍 `./deploy.sh install` + `./deploy.sh selfcheck`。
8. **通道骨架在 mock 模式默认启用**：架构 429 要求「3 条停用状态的通道骨架，待填 Key」；为实现无凭据可演示，`GOV_UPSTREAM_MODE=mock` 时首启把骨架置为启用并标注「mock 演示上游」，`litellm` 模式仍保持停用。属于为演示环境增加的限定行为。
9. **行为阈值语义**：按需求 9.1 C-1「第 61 次起阻断」实现为「超过阈值才触发」（`value > threshold`），与 5.4「达阈值触发」的措辞存在一字差异，见第 12 节口径说明。
10. **自测的环境依赖**：e2e 的跨月重置用例需能直连数据库改 `api_keys.period`；行为阈值用例需等待网关场景缓存 30 秒过期（脚本内置 32 秒等待）。

## 12. 本轮验收缺陷修复记录（对应验收报告 v0.1 / 缺陷清单 v0.1）

| 缺陷 | 级别 | 处理 | 关键改动 |
| --- | --- | --- | --- |
| DEF-001 额度自然耗尽 401、跨月不重置 | P0 | **已修复** | `quota.consume()` 不再把私钥置 `exhausted`，超限统一由 `quota.check()` 返回 429 `quota_key`；`subjects._ensure_usable()` 放行历史 `exhausted` 状态；`_roll_period()` 跨月清零后恢复可用；控制台「私钥接入约定」文案改为 429 语义 |
| DEF-002 多关键词规则共用自动机、归属错误 | P0 | **已修复** | `dlp/matcher._match_rule()` 按 `id(rule)` 过滤自动机命中（关键词与词表同规则）；`services_rules.test_run()` 复用同一匹配函数 |
| DEF-003 停用模型仍可调用、`/v1/models` 回退 | P1 | **已修复** | 管线在转发前直查通道状态，非 `active` 返回 403 `model_not_allowed`（消息含「已停用」）且不产生成本；`/v1/models` 只列生效通道内的模型，无生效通道时返回空列表 |
| DEF-004 调用明细表溢出、DLP 列被裁切 | P1 | **已修复** | 列宽重排（合计 1086px < 容器 1138px），DLP 列 168px 完整显示，超长仍带 `title` 与省略号 |
| DEF-005 导出 CSV 字段/精度不一致 | P2（H-2 必过） | **已修复** | `calls` 导出扩为 24 列（人员/部门/上游模型/token 明细/估算标记/成本 4 位小数/价目版本/HTTP 状态/DLP 结果/命中规则/事件编号/耗时/重试/流式），表头改用页面同义中文，状态中文标签 |
| DEF-006 导航 4 组 | P2 | **已修复** | 拆为 6 组：总览 / 私钥与额度 / 组织 / 行为防护 / 记录 / 配置，顺序按需求 8.3 |
| DEF-007 告警列表只显示规则编码 | P2 | **已修复** | 事件「对象」副行改为「规则名（编码）」/「场景名（编码）」；行为事件补写 `scenario_code/scenario_name`，站内通知标题同样带名称 |
| DEF-008 站内通知无界面入口 | P2 | **已修复** | 新增 `GET /notifications`（未读数 + 最近通知）、`POST /notifications/{id}/read`、`POST /notifications/read-all`；顶栏铃铛 + 未读面板，点击跳转告警中心按事件号筛选；worker 通知文案改为「事件号 · 动作 · 规则名（编码）」 |
| DEF-009 已过期状态筛选为空 | P2 | **已修复** | `keys_list()` 先按 `expires_at` 批量刷新 `expired` 状态，再按状态过滤 |
| DEF-010 第 60 次即阻断 vs「第 61 次起」 | P2 | **已修复（按 C-1）** | 行为引擎触发条件由 `value >= threshold` 改为 `value > threshold`，e2e 断言第 5 次（threshold=4）才阻断 |
| DEF-011 辅助文字对比度不足 | P2（H-1 必过） | **已修复** | `--text-3` 由 `#8B918C` 调为 `#6B726D`（页面底 4.57:1、卡片底 4.94:1），`--side-dim` 同步调整，图表坐标轴文字一并替换 |

**需求口径问题（不改代码，仅说明）**：DEF-010 属需求内部措辞冲突——9.1 C-1 写「第 61 次起阻断」（>`threshold`），5.4 写「达阈值触发」（`>= threshold`）。本轮按验收用例 C-1 对齐为 `>`；若产品确认按 5.4，则只需把 `src/gov/dlp/behavior.py` 的一处比较符改回 `>=` 并同步 C-1 用例。

**保留的已知偏差**（非缺陷，沿用验收报告 6.3 与缺陷清单附录）：事件分钟级去重；流式出向不逐块检测；`memory` Redis 不跨进程；临期提醒在总览而非告警中心；界面未展示 30 日趋势（接口支持）；`POST /lists` 创建响应不含 `source_event_no`（列表查询返回）。

## 13. 版本与变更记录

- 文档：`001-LiteLLM-Token_README_v0.2`
- 代码：`gov 0.1.0`（`pyproject.toml`），迁移 `fc36d1605d0f`（无表结构变更）
- 依据：《架构说明 v0.1》《架构决策记录 v0.1》《需求清单 v1.2》《功能配置评审 v0.1》《原型 v1.2》《页面清单 v1.2》

| 版本 | 日期 | 变更 |
| --- | --- | --- |
| v0.1 | 2026-12-29 | 首版：核心链路 + 12 页 + 部署件，e2e 33/33，selfcheck 14 项 |
| v0.2 | 2026-12-29 | 按验收报告 v0.1 修复 11 项缺陷（DEF-001～011）：额度 429 与跨月重置、关键词规则归属、停用模型、调用表列宽与对比度、CSV 导出字段与精度、6 组导航、事件规则名、站内通知入口、过期筛选、阈值边界；e2e 扩至 45 项（33→45），新增导出与通知断言；selfcheck 与 12 页巡检（含溢出/对比度/导航/通知）复跑通过 |

