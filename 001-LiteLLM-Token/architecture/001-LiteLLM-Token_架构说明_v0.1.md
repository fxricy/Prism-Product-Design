# 001-LiteLLM-Token 架构说明 v0.1

> 项目：001-LiteLLM-Token-基于 LiteLLM 的 token 治理系统；本期目标：完成系统架构设计，作为开发输入。
> 本版覆盖：部署形态与打包、模块划分、与 LiteLLM 的边界、数据模型、接口契约、DLP 双引擎、会话封禁、名单优先级、配置双通道、审计、可观测性、安全、容量假设，并附关键决策记录（独立文档）与建议目录结构。
> 上游输入：需求清单 v1.2、功能配置评审 v0.1、原型 v1.2 与页面清单 v1.2。
> 版本：v0.1（首版，待评审）。撰写：架构师。日期：2026-12-29。

---

## 0. 文档信息

| 项 | 内容 |
| --- | --- |
| 文档名称 | 001-LiteLLM-Token 架构说明 |
| 版本 | **v0.1** |
| 状态 | 待评审；评审通过后作为全栈开发与产品化封装的输入 |
| 关联文档 | 《001-LiteLLM-Token_架构决策记录_v0.1.md》（ADR-001～ADR-012） |
| 对应需求 | 需求清单 v1.2（S1～S10、M1～M8、第 5/6/7/9/10 章） |
| 对应原型 | 原型 v1.2（12 页 / 6 组）、页面清单 v1.2 |
| 下游 | 全栈工程师（app/）、产品化封装工程师（release/）、验收工程师（qa/） |

### 0.1 术语

| 术语 | 含义 |
| --- | --- |
| 数据面（data plane） | 调用方经网关访问模型的请求链路，入口 `gov-gateway` |
| 控制面（control plane） | 管理员使用的配置、发放、处置、查询接口与 12 页控制台 |
| 受管调用 | 通过私钥鉴权并进入治理管线的请求，含被治理层拒绝的请求（不含 401 `invalid_key`） |
| 私钥（virtual key） | LiteLLM 虚拟密钥，同时是本项目的调用凭证；明文仅发放时展示一次 |
| 规则集版本 | 一次 Markdown 规则文件导入产生的不可变版本，含草稿/生效/归档三态 |
| 行为场景 | 一条「维度 + 范围 + 指标 + 阈值 + 窗口 + 连续窗口 + 动作 + 级别」配置 |
| 事件 | 规则、行为、名单或系统异常产生的告警记录，含处置状态 |
| 会话 | 一次调用上下文，`X-Session-Id` 优先，缺失时按「私钥 + IP」指纹归并 |

---

## 1. 目标、约束与边界

### 1.1 架构目标

1. **能演示**：原型 v1.2 的 12 页全部有真实接口与数据支撑，验收 A-1～J-4 可逐条跑通。
2. **能解释**：任一 403/429 都有稳定错误码、中文原因、`request_id`，命中类错误额外带 `event_id`，可回链到明细与事件。
3. **能复算**：成本 = Σ(token × 价目版本单价)，价目版本、是否估算、缓存 token 均落库；任选 20 条手工复算误差为 0。
4. **能搬走**：离线包在干净 x86_64 Linux + Docker 上 10 分钟内可访问，断外网（除上游 API）可部署与运行。
5. **能演进**：二期旁挂/引流/镜像/TLS 透传以新增数据面入口的方式接入，不推翻本期模型。

### 1.2 硬约束

| 编号 | 约束 | 架构应对 |
| --- | --- | --- |
| C1 | 不引入 LiteLLM 企业版依赖 | 只用开源版密钥、预算、限流、路由、用量能力；会话/名单/事件/部门额度全部自研（第 3 章） |
| C2 | 单管理员、≤10 人、日千级调用 | 单机 Compose、单实例进程；不引入 K8s、MQ、微服务拆分 |
| C3 | DLP 动作只有「阻断（并告警）」与「告警（仅告警）」 | 规则/场景动作枚举二值；无打码、无第三态 |
| C4 | 只输出受管调用量、受管成本、命中/阻断/封禁次数 | 指标层不提供比率类字段；API 与导出禁止 `*_rate` 之外的覆盖率类命名（1.5） |
| C5 | 配置以界面为主，文件仅初始化与应急 | 配置双通道与优先级（第 12 章） |
| C6 | 最终由产品化封装工程师打包，可随时部署 | 交付物形态与脚本契约固定（第 5 章） |
| C7 | 一期只做路由接入 | 不做旁挂/引流/镜像/TLS 透传/影子调用；二期边界见 1.4 |

### 1.3 规模与负载假设（详见第 16 章）

| 项 | 假设 |
| --- | --- |
| 受管调用 | 1,000 次/日，约 0.012 rps 均值；设计上限 20 rps 峰值 |
| 并发会话 | ≤50 |
| 私钥数量 | ≤300（含历史） |
| 规则数量 | 单版本 ≤200 条；行为场景 ≤30 个 |
| 数据保留 | 调用明细/事件/操作记录 180 天（配置文件设定） |
| 上游通道 | OpenAI、DeepSeek、阿里云百炼（OpenAI 兼容模式），3～5 个模型 |

### 1.4 一期 / 二期边界

| 能力 | 一期（本架构） | 二期 |
| --- | --- | --- |
| 接入方式 | 显式网关：调用方改 Base URL 走 `gov-gateway` | 旁挂、引流、镜像、TLS 透传、影子调用 |
| 治理对象 | 非流式请求的入向/出向内容检测 | 流式增量检测、附件/图片、代码指纹 |
| 指标 | 受管调用量、受管成本、命中/阻断/封禁次数 | 纳管率、覆盖率、可见率（网络层具备后才成立） |
| 通知 | 站内 | 邮件、Webhook |
| 账号 | 单管理员 | 多管理员分权、SSO |
| 部署 | 单机 Compose、离线包 | HA、K8s、多租户 |

**预留扩展点**（本期不实现，只保证不返工）：
- 数据面入口抽象 `IngressAdapter`：本期仅 `ProxyIngress`，二期可加 `MirrorIngress` / `TapIngress`，复用同一治理管线。
- 检测器接口 `Detector`：本期 `RuleDetector`、`BehaviorDetector`；二期可加 `StreamDetector`。
- 主题解析器 `SubjectResolver`：本期由私钥→人员→部门解析；二期可接外部身份。

### 1.5 指标口径（架构级，禁止漂移）

| 指标 | 定义 | 数据来源 |
| --- | --- | --- |
| 受管调用量 | 通过私钥鉴权、进入治理管线的请求数（含之后被名单/封禁/DLP/额度/限流拒绝的请求），不含 401 `invalid_key` | `calls` 表计数 |
| 受管成本 | 实际转发到上游且拿到 usage 的请求成本之和（含出向被阻断的请求），按价目版本复算 | `calls.cost` 求和 |
| 命中次数 | 产生事件的请求次数（规则、行为、名单三类；系统类事件单列） | `events` 表计数 |
| 阻断次数 | 实际以 403 结束的请求数（`blocklisted` / `session_banned` / `dlp_blocked` / `behavior_blocked`） | `calls.status` |
| 封禁次数 | 新建会话封禁的记录数（不含续封） | `session_bans` 表计数 |

- 不提供纳管率、覆盖率、可见率、检出率、防泄漏率等比率指标；事件类统计的分母只能是受管调用或命中事件。
- 所有对外数字必须带口径说明与统计区间；导出文件名带环境前缀（`demo` / `prod`）。

---

## 2. 总体架构

### 2.1 部署拓扑

单机 Docker Compose，一套编排、六个容器。**只有两个端口对外**：控制台 `8080`、数据面 `4000`。

```
 管理员浏览器 ──:8080──► gov-admin（控制面 API + Vue 控制台静态资源）
 调用方        ──:4000──► gov-gateway（治理数据面：管线 + 记账埋点）
                              │
              ┌───────────────┼──────────────────┐
              ▼               ▼                  ▼
      PostgreSQL 16        Redis 7          LiteLLM Proxy
      gov / litellm    封禁/窗口/缓存/会话     内网 :4001（不发布）
              ▲               ▲                  │
              └────── gov-worker ────────────────┘
                记账/事件/清理/对账/基线            │ HTTPS（出向白名单）
                                                    ▼
                                  OpenAI / DeepSeek / 阿里云百炼
```

说明：
- `gov-gateway` 与 `gov-admin` 同仓构建、独立进程，共享 `gov` 库与 Redis。分开进程是为了故障隔离：控制台重启不影响在途调用，数据面故障也不阻断管理操作。
- `gov-worker` 复用 `gov-admin` 镜像，用 `python -m gov.worker` 启动，避免多维护一个镜像。
- `litellm` 使用官方镜像并锁定 digest；只加入内部网络，不映射宿主端口，管理 UI 关闭。
- 数据库实例内建两个库：`gov`（自研，唯一事实源）与 `litellm`（LiteLLM 自带表），互不写对方表。

### 2.2 组件职责

| 组件 | 职责 | 明确不做 |
| --- | --- | --- |
| `gov-gateway` | 私钥校验、会话识别与封禁、名单判定、DLP 入向、行为窗口、两级额度、限流兜底、转发 LiteLLM、出向检测、错误封装、用量异步落库 | 不做配置写入、不做页面、不直接连上游 |
| `gov-admin` | 管理 API、管理员认证、CRUD、导入解析、启停与回滚、事件处置、查询与导出、配置读写、审计写入、静态控制台托管 | 不参与请求转发 |
| `gov-worker` | 记账落库与补账、事件落库与通知、额度周期重置、封禁到期清理、数据保留清理、LiteLLM 对账、基线计算 | 不做同步决策 |
| `litellm` | 虚拟密钥签发/吊销、密钥级预算与限流、模型访问范围、多厂商协议适配与路由、调用用量产生 | 不做会话、名单、部门额度、DLP 事件 |
| `postgres` | 唯一事实源：配置、档案、密钥镜像、规则版本、事件、明细、审计 | — |
| `redis` | 易失状态：窗口计数、封禁 TTL、密钥元数据缓存、限流计数、管理员会话 | 不作为事实源；重启可重建 |
| 控制台（静态） | 12 页 / 6 组界面，按页面清单 v1.2 的设计系统实现 | 不直连数据库、不持有上游凭据 |

### 2.3 请求处理时序（数据面）

顺序与需求 5.1 一致，**任一环节可短路**：

```
调用方
  │ POST /v1/chat/completions   Authorization: Bearer sk-...
  ▼
[0] 入口中间件：请求体大小、Content-Type、X-Request-Id 生成、计时开始
  ▼
[1] 私钥鉴权          失败 401 invalid_key
  ▼
[2] 名单判定          黑名单命中 → 403 blocklisted（写事件）
  │                   白名单命中 → 标记 skip_content=true（继续记账与行为统计）
  ▼
[3] 会话状态          会话封禁中 → 403 session_banned（写调用记录，不写新事件）
  ▼
[4] 内容规则（入向）  阻断 → 403 dlp_blocked（写事件）；告警 → 记事件、继续
  ▼
[5] 行为窗口统计      统计**包含**已被 [4] 阻断的请求；触发 → 403 behavior_blocked（写事件）
  │                   同一请求已被 [4] 阻断时，只补记行为事件，不再改写响应
  ▼
[6] 额度判定          先私钥后部门：429 quota_key / quota_dept
  ▼
[7] 限流              网关侧快速校验 + LiteLLM 原生 RPM/TPM/并发；429 rate_limited
  ▼
[8] 转发上游（携带原虚拟密钥）→ LiteLLM → 厂商
  ▼
[9] 内容规则（出向）  阻断 → 丢弃响应体、403 dlp_blocked，但保留上游 usage 与成本
  ▼
[10] 响应回传         SSE 直通（流式本期不做出向检测，响应头标注）
  ▼
[11] 异步记账         用量与成本入 `calls`；事件入 `events`；两者通过 request_id / event_id 互链
```

设计要点：
1. **贵的放后面**：名单与封禁是纯内存/Redis 判定，先做；DLP 早于额度，避免无效请求消耗额度（需求 5.1 顺序理由）。
2. **行为统计口径**：无论 [4] 是否阻断，[5] 都必须把本请求计入窗口；否则攻击者被规则挡住后不触发高频判定（K1）。
3. **出向阻断也计费**：上游已完成推理，`calls.status=dlp_blocked`、`direction=out`、`cost>0`，原型 F-1 复算口径一致。
4. **被封禁会话的请求**：记 `calls(status=session_banned)`，计入「受管调用量」，但不再生成新事件、不延长封禁（防抖，见第 10 章）。
5. **流式请求**：入向检测照常；出向检测跳过并在 `calls.dlp_result` 记 `out_skipped_stream`，`X-DLP-Result` 响应头明示；二期补流式检测。

### 2.4 进程、端口与网络

| 服务 | 镜像 | 端口（宿主→容器） | 网络 | 健康检查 |
| --- | --- | --- | --- | --- |
| `gov-admin` | `gov-admin:<ver>` | `8080:8080` | `edge` + `internal` | `/healthz`、`/readyz` |
| `gov-gateway` | `gov-gateway:<ver>` | `4000:4000` | `edge` + `internal` | `/healthz`、`/readyz` |
| `gov-worker` | `gov-admin:<ver>` | 无 | `internal` | 心跳写 Redis `worker:heartbeat` |
| `litellm` | `ghcr.io/berriai/litellm:<pinned>` | 不发布 | `internal` | `/health/liveliness` |
| `postgres` | `postgres:16-alpine` | 不发布 | `internal` | `pg_isready` |
| `redis` | `redis:7-alpine` | 不发布 | `internal` | `redis-cli ping` |

- 两个网络：`edge`（对外）与 `internal`（`internal: true`，禁止出网声明）。`litellm`、`postgres`、`redis` 仅挂 `internal`；`gov-gateway` 另需出向访问上游，故只挂 `edge`（`edge` 不做 `internal` 限制）并依赖出口白名单。
- 上游出口：容器内不做 DNS 劫持，由部署方防火墙/安全组按域名白名单放行三家厂商。
- 时钟：容器统一 `TZ=Asia/Shanghai`，数据库存 `timestamptz`（UTC），展示与账期按 Asia/Shanghai 计算。

### 2.5 关键设计原则

| 原则 | 落地 |
| --- | --- |
| 单一事实源 | 配置、档案、额度、事件、明细只在 Postgres；Redis 均为可重建缓存 |
| 失败隔离 | DLP 异常按 `fail-open`/`fail-closed` 配置；记账失败不影响响应（M7-3） |
| 决策与记账分离 | 同步链路只做 O(1) 判定与埋点，写库全部异步；账务可补 |
| 幂等 | `request_id` 唯一键，记账重复写入被忽略；升级/重置任务按账期幂等 |
| 不可变 | 规则版本、价目版本、操作记录、事件处置时间线只追加不修改 |
| 最小暴露 | 明文私钥与上游 Key 不落库（私钥仅存哈希，Key 加密存储且只回显末 4 位） |

---

## 3. 与 LiteLLM 的边界

### 3.1 定位

LiteLLM 在本系统中是**内部模型路由与密钥引擎**，不是对外的 API 网关。对外契约、错误码、事件、额度口径全部由自研层定义。这样做的直接原因：需求 5.2 要求稳定的 403/429 错误码与 `event_id` 回链，LiteLLM 开源的 guardrail/异常封装无法在不 fork 的前提下保证响应体形状与顺序。

### 3.2 原生 / 自研对照

| 能力 | 来源 | 说明 |
| --- | --- | --- |
| 私钥签发、吊销、更新 | **原生** | 控制面调 `/key/generate` `/key/update` `/key/delete`，密钥由 LiteLLM 生成 |
| 私钥级额度 | **自研为主 + 原生金额兜底** | token/次 的月度配额由自研额度表判定（LiteLLM 的 `max_budget` 是金额口径，无法表达 token/次）；按当前价目折算一个略高的 USD 预算作兜底 |
| RPM / TPM / 最大并发 | **原生** | 写入 key 的 `rpm_limit` / `tpm_limit` / `max_parallel_requests` |
| 可用模型范围 | **原生 + 自研前置** | key 的 `models` 限制；网关先用镜像表快速返回 `model_not_allowed` |
| 多厂商协议适配、重试、超时 | **原生** | 统一走 LiteLLM `model_list` |
| 用量采集 | **原生（原始）+ 自研（口径）** | 读 LiteLLM spend 作对账参考；成本以自研价目版本复算 |
| 调用明细 | **自研** | `calls` 表含治理结果、时延分段、IP、会话 |
| 会话标识与封禁 | **自研** | LiteLLM 无会话概念 |
| 黑白名单（IP/账号/部门） | **自研** | 开源版 IP ACL 不可用（企业版能力），且需账号/部门维度 |
| 内容规则检测（入/出向） | **自研** | 不复用 LiteLLM guardrails：其返回 400、无事件模型、无规则版本与草稿态 |
| 行为检测与窗口统计 | **自研** | LiteLLM 无此能力 |
| 部门总额 | **自研** | LiteLLM 无部门对象；不用 teams 代替（3.7） |
| 事件、处置、封禁视图 | **自研** | — |
| 价目表版本与成本复算 | **自研** | 价目为 CNY、按 1M token 计价、缓存单列、改价不追溯 |
| 审计与操作记录 | **自研** | 开源版无审计日志（企业版能力） |
| 配置界面与 12 页控制台 | **自研** | — |

### 3.3 密钥与模型同步

**私钥双写（以 gov 为业务事实源，以 LiteLLM 为校验者）**

1. 控制面生成 `key_alias`（`litellm-<工号小写>-<序号>`），调 LiteLLM `/key/generate`，参数含 `models`、`rpm_limit`、`tpm_limit`、`max_parallel_requests`、`key_alias`、`metadata{key_id, member_id, dept_id}`；另按当前价目把私钥配额折算为 USD 的 `max_budget`（×1.05）作为兜底（单位为「次」时按近 30 日平均单次成本估算），配额本身以自研账期为准。
2. LiteLLM 返回明文密钥一次；控制面计算 `sha256(secret)` 存 `api_keys.key_hash`、`secret_last4`，明文只经响应返回给浏览器，不落库、不写日志。
3. 网关鉴权：对 Bearer 值取 SHA-256，查 Redis 缓存（TTL 60s，未命中查库）→ 得到 `key_id/member/dept/models/status`。Redis 与库都没有 → 401 `invalid_key`，不访问 LiteLLM。
4. 吊销：先改 `api_keys.status=revoked` 并删缓存，再调 LiteLLM `/key/delete`；若 LiteLLM 调用失败，记 `sync_pending`，由 worker 重试（网关已按本地状态拒绝，安全优先）。
5. 对账：worker 每 10 分钟拉 `/key/list` 比对，发现 LiteLLM 有而 gov 无（或状态不一致）记 `system` 事件，不自动删除，交管理员确认。

**模型通道同步**

- `channels` 表为事实源，含对外名、厂商、上游模型标识、API Base、凭据引用、超时、重试、状态、`model_tier`。
- 渲染 LiteLLM `model_list` 时：`model_name = channels.public_name`（对外名，调用方只用它），`litellm_params.model` 与 `api_base`、`api_key` 取通道与凭据；保证网关透传的 `model` 与 LiteLLM 路由键一致。
- 变更时：写库 → 调 LiteLLM `/model/new` 或 `/model/update` 热加载；锁定版本若不支持 update，则重建容器（M8-2 允许短暂重启，控制台提示"约 10 秒"）。
- 启动时由 `gov` 渲染 `config/litellm.generated.yaml` 保证重启后一致；该文件为生成物，不手工编辑。

### 3.4 成本与用量

- LiteLLM 的 spend 仅作**对账参考**：其内置价目与币种不满足 CNY、缓存单价、版本化要求。
- 自研记账以响应 `usage` 为准；缺失时按字符数估算并置 `estimated=true`（M7-2）。
- LiteLLM 自带 `LiteLLM_SpendLogs` 保留默认策略，仅用于每日对账：`abs(gov.calls.cost - litellm.spend) / max(gov,1) > 1%` 时产生系统事件。

### 3.5 错误映射（LiteLLM → gov）

| LiteLLM 返回 | 网关处理 |
| --- | --- |
| 401 / 无效 key | `401 invalid_key`（正常情况下网关已前置拦截） |
| 403 模型不允许 | `403 model_not_allowed` |
| 429（预算类） | 依据 `api_keys` 当前账期用量判定为 `quota_key`，否则 `quota_dept` |
| 429（限流类） | `429 rate_limited`，附 `retry_after` |
| 5xx / 超时 / 连接失败 | `502 upstream_error`（或 504），附 `upstream_status`，不泄露上游 body 中的凭据 |
| 400 参数错误 | 透传为 `400 invalid_request`，附上游 message 摘要 |

网关自身判定优先于上游判定：先给出可解释的两级额度与限流结果，减少依赖上游 429 的语义猜测。

### 3.6 版本锁定与升级风险

- 镜像按 **digest** 锁定（`litellm@sha256:...`），升级走独立 ADR 与灰度验证，不随应用版本自动升级。
- 升级前必跑契约测试：`/key/generate`、`/key/update`、`/key/delete`、`/key/list`、`/model/new`、`/model/update`、`/health/liveliness`、chat completions（含 usage）、429/401 形状。
- 风险：LiteLLM 上游接口字段变更导致密钥同步失败。对策：所有 LiteLLM 调用收敛在 `gov/integrations/litellm_client.py`，失败降级为 `sync_pending` + 系统事件，并提供「重新同步」运维动作（脚本）。

### 3.7 明确不用的 LiteLLM 能力

| 不用 | 原因 |
| --- | --- |
| LiteLLM Teams | 与部门/人员档案、额度单位（token/次）、账期口径冲突，会形成第二套身份与预算语义 |
| LiteLLM Guardrails（托管/内置） | 返回码与事件模型不满足需求；规则版本、草稿态、试跑无法表达 |
| LiteLLM 管理 UI | 会绕过自研审计与配置双通道；部署时关闭 |
| 企业版能力（SSO、IP ACL、审计日志、多租户） | 约束 C1，且本期不需要 |
| LiteLLM 内置成本计算作为账务口径 | 币种、价目版本、缓存价不满足复算要求 |

---

## 4. 模块划分与职责

### 4.1 代码模块

单仓多包（Python），前后端同仓：

```
gov/
├── common/        配置加载、DB/Redis 客户端、错误模型、日志、指标、加解密、时间与账期
├── models/        SQLAlchemy 2.0 模型（对应第 6 章）
├── dlp/           规则文件解析器、规则编译与匹配、片段脱敏、行为指标与窗口
├── governance/    同步治理管线（鉴权→名单→会话→DLP→行为→额度→限流）
├── gateway/       数据面进程：路由、中间件、上游适配、SSE 直通
├── admin/         控制面进程：认证、API、服务层、静态资源
├── integrations/  LiteLLM 客户端、通知、导出
├── worker/        异步任务：记账、事件、重置、清理、对账、基线
└── migrations/    Alembic 迁移
web/               Vue 3 + TS 控制台（12 页）
```

### 4.2 数据面管线

| 阶段 | 模块 | 输入 | 输出 | 失败行为 |
| --- | --- | --- | --- | --- |
| S0 入口 | `gateway/middleware` | HTTP 请求 | `request_id`、计时 | 413/400 |
| S1 鉴权 | `governance/auth` | Bearer | `Principal{key, member, dept}` | 401 `invalid_key` |
| S2 名单 | `governance/lists` | Principal + IP | `black` / `white` / `none` | 黑名单 403 `blocklisted` |
| S3 会话 | `governance/session` | `X-Session-Id` 或指纹 | `session_id`、封禁状态 | 403 `session_banned` |
| S4 入向 DLP | `dlp/matcher` | messages 文本 | `block/alert/pass` + 命中规则 | 异常按降级策略 |
| S5 行为 | `dlp/behavior` | 维度值 + 指标 | `block/alert/pass` + 场景 | 异常按降级策略 |
| S6 额度 | `governance/quota` | key/dept 用量 | 通过 / `quota_key` / `quota_dept` | 429 |
| S7 限流 | `governance/ratelimit` | key | 通过 / `rate_limited` | 429 |
| S8 转发 | `gateway/upstream` | 上游请求 | 响应或流 | `upstream_error` |
| S9 出向 DLP | `dlp/matcher` | completion 文本 | 同 S4 | 阻断时丢弃内容 |
| S10 记账 | `worker`（异步） | 事件信封 | `calls`/`events` | 重试，不影响响应 |

- 管线以「阶段结果对象」串联，任一阶段返回 `Reject(code, detail)` 即短路，但 S5 在 S4 已拒绝时仍会执行计数与判定（仅补记事件）。
- 阶段耗时逐段落入 `calls.latency_breakdown`（JSONB），供性能定位。

### 4.3 控制面模块

| 模块 | 职责 | 对应页面 |
| --- | --- | --- |
| `admin/auth` | 登录、登出、改密、会话超时、CSRF | 全局 |
| `admin/org` | 部门树、人员档案、停用联动 | P4 |
| `admin/keys` | 发放、续期、回收、接入指引、额度 | P2、P3 |
| `admin/rules` | 导入解析、校验报告、草稿/启用/回滚、单条启停、试跑 | P5 |
| `admin/behaviors` | 场景 CRUD、导入、启停、试算（P2） | P6 |
| `admin/events` | 列表、详情、确认/误报、批量、封禁会话 | P7 |
| `admin/lists` | 黑白名单 CRUD、冲突提示 | P8 |
| `admin/calls` | 明细查询、复算、回链 | P9 |
| `admin/audit` | 操作记录查询与导出 | P10 |
| `admin/config` | 模型与凭据、价目版本、通知、系统设置 | P11、P12 |
| `admin/overview` | KPI、趋势、防护状态、待处置 | P1 |

### 4.4 异步任务（worker）

| 任务 | 触发 | 幂等键 | 说明 |
| --- | --- | --- | --- |
| `ledger.write` | 每次调用结束投递 | `request_id` | 写 `calls`；重复写入忽略 |
| `event.write` | 事件产生 | `event_dedup_key` | 写 `events` + 站内通知 |
| `quota.reset` | 每月 1 日 00:05 | `period` | 重置 `api_keys.quota_used` 与部门 `budget_used` |
| `session.ban_expire` | 每分钟 | `ban_id` | 标记过期；Redis TTL 自然失效 |
| `retention.purge` | 每日 03:00 | `date` | 按保留期清理 `calls` / `events`；`audit_logs` 不自动清理 |
| `litellm.reconcile` | 每 10 分钟 | `window` | 密钥与 spend 对账 |
| `baseline.rebuild` | 每日 01:00 | `date` | 计算近 7/14/30 日调用量基线 |
| `key.expiry_notice` | 每日 08:00 | `date+key_id` | 临期（≤7 天）与额度告警 |

实现方式：Postgres `outbox` 表 + 进程内 asyncio worker（`SELECT ... FOR UPDATE SKIP LOCKED`），不引入 MQ（ADR-004）。

### 4.5 前端

- Vue 3 + TypeScript + Vite + Pinia + Vue Router；图表用 ECharts（仅折线/柱状/环形/进度条）；图标用 Lucide（1.5 描边，14/16/18）。
- 设计 Token 按页面清单 v1.2 第 4 章固化为 CSS 变量；不引入重型组件库的主题覆盖，表格/弹窗/徽标为轻量自研组件，避免与"呼吸感"视觉冲突。
- 路由与页面一一对应 `#/P1`…`#/P12`，筛选条件回填 query（与原型 hash 行为对齐）。
- 生产构建产物由 `gov-admin` 以静态目录托管，同源，避免额外 CORS 与端口。

---

## 5. 部署形态与打包

### 5.1 交付物清单

| 交付物 | 形态 | 说明 |
| --- | --- | --- |
| 应用镜像 | `gov-admin:<ver>`、`gov-gateway:<ver>` | 同源构建；worker 复用 admin 镜像 |
| 第三方镜像 | `postgres:16-alpine`、`redis:7-alpine`、`litellm@digest` | 离线包内置 `docker save` 产物 |
| 编排 | `compose.yaml` | 固定服务名、健康检查、卷、网络 |
| 配置模板 | `.env.example`、`config/config.yaml` | 端口、时区、保留期、检测预算等 |
| 脚本 | `deploy.sh`（install/upgrade/rollback/backup/restore/status/selfcheck/uninstall） | 唯一运维入口 |
| 初始化 | `scripts/init.sh` + `gov-admin init` | 建管理员、建库表、种子价目与规则草稿 |
| 规则与价目示例 | `rules/*.md`、`prices/*.csv` | 随包，供首启导入 |
| 文档 | 部署手册、本架构说明、ADR、需求/原型索引 | `docs/` |

### 5.2 离线包结构

```
001-litellm-token-offline-<ver>-amd64.tar.gz
├── MANIFEST.json            # 版本、构建时间、commit、镜像 digest、文件校验
├── SHA256SUMS
├── images/                  # docker save 产物（.tar）
├── compose.yaml
├── .env.example
├── config/config.yaml
├── rules/                   # 默认规则包（草稿态导入）
├── prices/                  # 内置价目表 v1
├── scripts/                 # init.sh / selfcheck.sh / backup.sh / restore.sh
├── deploy.sh
└── docs/
```

- 预计体积 1.5～2.2 GB（LiteLLM 镜像占大头）；构建时 `docker save` + `gzip -9`。
- 包内所有脚本 `set -euo pipefail`，不依赖外网；`deploy.sh` 自带 `docker`、`docker compose` 版本检查与架构检查。

### 5.3 一键部署

`./deploy.sh install` 步骤（幂等，可重复执行）：

1. 预检：架构 `x86_64`、Docker ≥ 24、Compose v2、可用内存 ≥ 4 GB（推荐 8 GB）、磁盘 ≥ 20 GB、端口 4000/8080 未被占用、`/etc/localtime` 可读。
2. 载入镜像：`docker load`，按 `MANIFEST.json` 校验 digest。
3. 生成 `.env`：随机生成 `POSTGRES_PASSWORD`、`REDIS_PASSWORD`、`GOV_SECRET_KEY`、`GOV_KEK`、`LITELLM_MASTER_KEY`（仅首次；已存在则保留）。
4. 初始化数据卷目录：`data/postgres`、`data/redis`、`secrets/`（权限 700）。
5. `docker compose up -d`，等待五个服务健康检查通过 + worker 心跳写入（超时 180s）。
6. `gov-admin init --non-interactive`：迁移、种子价目、导入默认规则为**草稿**、创建管理员（用户名取 `.env`，密码随机并打印一次）。
7. 自检（5.5），输出 `reports/selfcheck-<ts>.json` 与控制台摘要。
8. 打印访问信息：控制台地址、调用入口、初始管理员、自检结论、下一步（登录后改密、启用规则、配置 Key）。

失败处理：任一步失败即 `docker compose down`（保留卷）并输出失败项与日志路径，退出码非 0。

### 5.4 首启初始化

| 步骤 | 内容 | 失败策略 |
| --- | --- | --- |
| 迁移 | `alembic upgrade head` | 中止并提示备份恢复 |
| 管理员 | 创建 `admin`，`must_change_password=true`，密码随机 16 位打印一次；写入审计 `admin.bootstrap` | 已存在则跳过 |
| 价目 | 导入内置价目 `v1`（CNY，三家模型）并置为生效 | 已存在则跳过 |
| 规则 | 导入示例规则包，生成 `v1` **草稿**（不生效） | 解析失败则记录但继续，自检标记 WARN |
| 行为场景 | 不预置 | — |
| 模型通道 | 不预置凭据；提供 3 条停用状态的通道骨架，待填 Key | — |
| 系统设置 | 写入默认值（会话超时 30 分钟、fail-open、环境 demo、保留 180 天） | — |

> 安全考虑：默认规则以草稿导入，避免首启即改变线上行为（对应 B-1 的草稿态语义）。

### 5.5 自检

`./deploy.sh selfcheck`（首启自动执行），检查项：

| 分类 | 检查 | 通过标准 |
| --- | --- | --- |
| 基础 | 容器状态、健康检查、版本与 digest | 全部 running/healthy 且与 MANIFEST 一致 |
| 数据库 | 连接、迁移版本、表数量、关键索引、写测试（事务回滚） | 迁移 = head |
| 缓存 | 连接、读写、TTL、内存使用 | < 64 MB |
| LiteLLM | `/health/liveliness`、master key 鉴权、模型列表 | 200 |
| 上游 | 逐通道连通性（可选，2s 超时；离线时跳过并标 SKIP） | 200 或 SKIP |
| 规则 | 默认规则包解析、正则编译、生效版本状态 | 解析 0 错误；生效版本=0 或 1 |
| 价目 | 生效版本存在、单价 > 0、币种 CNY | 通过 |
| 账务 | 试写一条 calls 并回滚、审计写测试 | 通过 |
| 资源 | 磁盘剩余、内存、时区、时钟偏差（< 5s） | 通过 |
| 安全 | KEK 可读、master key 非默认值、LiteLLM 端口未发布、管理员初始密码已改 | 通过或 WARN |

输出：控制台表格 + `reports/selfcheck-<ts>.json`（机器可读，供 P12/部署手册引用）；存在 FAIL 时退出码 2，WARN 退出码 0。

### 5.6 升级

`./deploy.sh upgrade 001-litellm-token-offline-<newver>-amd64.tar.gz`：

1. 预检新包签名与版本（必须大于当前）。
2. 备份：`pg_dump -Fc gov`（另含 `litellm` 库）→ `data/backups/pre-<ver>-<ts>.dump`；记录当前镜像 tag 为 `prev`。
3. 载入新镜像，`docker compose stop gov-admin gov-gateway gov-worker`。
4. `gov-admin migrate`（Alembic，仅向前）。
5. `docker compose up -d`，健康门禁 5 分钟（读 `/readyz` + 自检精简版）。
6. 失败 → 自动回滚（5.7）；成功 → 保留 `prev` 与备份，写部署审计（`audit_logs` 由脚本调用 API 写入，`actor=deploy`）。

迁移规范：只做「加列/加表/加索引 CONCURRENTLY」的向前兼容变更；删列/改类型推迟到下个版本（expand-contract），保证旧版本可回滚运行。

### 5.7 回滚

`./deploy.sh rollback`：

1. 停止应用容器。
2. 用 `data/backups/pre-<ver>-<ts>.dump` 恢复 `gov` 与 `litellm` 库（`pg_restore --clean --if-exists`）。
3. 镜像 tag 回指 `prev`，`docker compose up -d`，健康检查。
4. 输出数据丢失窗口说明（回滚点之后写入的调用/事件/审计会丢失），并要求管理员确认。

> 只在升级失败或严重缺陷时回滚；日常问题优先向前修复。

### 5.8 备份与恢复

- `./deploy.sh backup`：`pg_dump -Fc` + `config/` + `secrets/`（KEK 单独提醒离线保管）+ 规则文件原文；产物 `data/backups/<ts>/`，保留最近 14 份。
- 恢复：`./deploy.sh restore <ts>`，需二次确认（输入 `RESTORE`）。
- 容器不自动备份；备份属运维动作，界面不提供入口（Q20）。

### 5.9 配置文件与密钥文件

| 文件 | 内容 | 权限 | 是否随包 |
| --- | --- | --- | --- |
| `.env` | 数据库/Redis 密码、`GOV_SECRET_KEY`、`GOV_KEK`、`LITELLM_MASTER_KEY`、端口、镜像 tag | 600 | 由 `deploy.sh` 生成 |
| `config/config.yaml` | 端口、时区、保留期、检测预算、工作时段、会话默认 TTL、fail 策略 | 640 | 是（模板） |
| `secrets/kek` | 可选，32 字节 KEK 文件（优先于 `.env`） | 600 | 否（部署方提供或首启生成） |
| `config/litellm.generated.yaml` | 由 gov 渲染，LiteLLM 启动配置 | 640 | 生成物 |

---

## 6. 数据模型

### 6.1 设计原则

1. 所有业务表主键用 UUID（`gen_random_uuid()`），对外展示用业务编号（`R-001`、`EVT-...`、`L-B01`）。
2. 时间统一 `timestamptz`；账期字段 `period`（`YYYY-MM`，Asia/Shanghai）。
3. 金额 `numeric(18,6)`，CNY；token 用 `bigint`。
4. 配置类聚合（规则版本、价目版本）不可变，变更生成新版本；业务对象软删除（`status`），不做物理删除（除保留期清理）。
5. 事件与调用通过 `request_id` / `event_id` 双向可查（F-2）。

### 6.2 实体关系

```
departments 1─N members 1─N api_keys 1─N calls
departments 1─N api_keys（冗余 dept_id，随人员且不可改）
api_keys 1─N sessions 1─N session_bans
rule_sets 1─N rule_versions 1─N rules
behavior_sets 1─N behavior_versions 1─N behavior_scenarios
calls 1─0..1 events（request_id 关联；一个请求最多一条 DLP/行为事件）
events 1─0..N event_actions（处置时间线）
list_entries N─1 events（来源，可空）
channels 1─N credentials（当前生效一条）
price_versions 1─N price_items N─1 channels（按对外模型名）
audit_logs 独立追加表
config_items 独立 KV 表
```

### 6.3 表清单

| # | 表 | 用途 | 关键约束 |
| --- | --- | --- | --- |
| 1 | `departments` | 部门树、部门总额 | `code` 唯一；`parent_id` 自引用；删除前校验人员/私钥 |
| 2 | `members` | 人员档案（非登录账号） | `employee_no` 唯一；`account_id` 唯一；状态 `active/inactive` |
| 3 | `api_keys` | 私钥镜像与额度 | `key_alias` 唯一；`key_hash` 唯一；`dept_id` 不可变 |
| 4 | `key_periods` | 私钥账期用量快照（可选，用于复算） | `(key_id, period)` 唯一 |
| 5 | `channels` | 模型通道 | `public_name` 唯一 |
| 6 | `credentials` | 上游凭据（加密） | 每个通道一条 `active` |
| 7 | `price_versions` | 价目版本 | 同时最多一条 `active` |
| 8 | `price_items` | 单价明细 | `(version_id, model)` 唯一 |
| 9 | `rule_sets` / 10 `rule_versions` / 11 `rules` | 规则集、版本、规则 | 版本状态 `draft/active/archived`；同时最多一条 `active` |
| 12 | `wordlists` | 词表（Markdown 定义，界面只读） | `code` 唯一 |
| 13 | `behavior_sets` / 14 `behavior_versions` / 15 `behavior_scenarios` | 行为规则 | 场景 `code` 版本内唯一 |
| 16 | `sessions` | 会话登记 | `session_id` 主键；`last_seen` 索引 |
| 17 | `session_bans` | 封禁记录 | `(session_id, status)` 索引；`expires_at` 索引 |
| 18 | `events` | 事件 | `event_no` 唯一；`dedup_key` 唯一 |
| 19 | `event_actions` | 处置时间线 | 只追加 |
| 20 | `calls` | 调用明细与账务 | `request_id` 唯一；`ts` 索引 |
| 21 | `list_entries` | 黑白名单 | `(side, object_type, object_value, status)` 索引 |
| 22 | `audit_logs` | 操作记录 | 只追加；禁止 UPDATE/DELETE |
| 23 | `config_items` | 配置项 KV | `key` 唯一，含 `source` |
| 24 | `admin_users` / 25 `admin_sessions` | 管理员与会话 | 密码 Argon2id；token 哈希 |
| 26 | `outbox` | 异步任务 | `(status, next_at)` 索引 |
| 27 | `metric_baselines` | 调用量基线 | `(scope_type, scope_id, date)` 唯一 |
| 28 | `notifications` | 站内通知 | `(event_id, channel)` 唯一；`read_at` 可空 |
| 29 | `system_flags` | 运行态标记（如需） | `key` 唯一 |

### 6.4 关键表字段

**departments**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid | 主键 |
| `code` | text | `D01`、`D01-1`，唯一 |
| `name` | text | 部门名 |
| `parent_id` | uuid null | 父部门 |
| `path` | text | 物化路径 `/D01/D01-1/`，便于子树查询 |
| `status` | text | `active/disabled` |
| `budget_unit` | text | `token` / `request`（部门总额单位与私钥独立） |
| `monthly_budget` | numeric(18,2) | 月度上限 |
| `budget_used` | numeric(18,2) | 当前账期已用 |
| `period` | text | `YYYY-MM` |
| `created_at/updated_at` | timestamptz | — |

**members**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid | 主键 |
| `employee_no` | text | 工号，唯一 |
| `name` | text | 姓名 |
| `dept_id` | uuid | 所属部门 |
| `account_id` | text | 调用主体标识（如 `sunhao@corp`），名单"账号"匹配用 |
| `status` | text | `active/inactive`（离职） |
| `departed_at` | timestamptz null | — |
| `risk_flag` | boolean | 停用但保留私钥时置 true（M6-5） |

**api_keys**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid | 主键，写入 LiteLLM metadata |
| `key_alias` | text | 唯一，`litellm-<工号>-<序号>` |
| `key_hash` | text | `sha256(secret)`，唯一；不存明文 |
| `secret_last4` | text | 仅回显末 4 位 |
| `litellm_key_id` | text | LiteLLM 侧标识 |
| `member_id` / `dept_id` | uuid | 部门随人员，创建后不可改 |
| `purpose` | text | 用途/备注，必填 |
| `allowed_models` | text[] | 对外模型名 |
| `quota_unit` | text | `token` / `request` |
| `quota_limit` | numeric(18,2) | 私钥配额 |
| `quota_used` | numeric(18,2) | 当前账期已用 |
| `period` | text | `YYYY-MM` |
| `expires_at` | timestamptz | 有效期 |
| `rpm` / `tpm` / `max_concurrency` | int | 限流 |
| `status` | text | `active/disabled/revoked/expired/exhausted` |
| `sync_state` | text | `synced/pending/failed`（与 LiteLLM 一致性） |
| `created_by/created_at/revoked_at/revoke_reason` | — | — |

**rule_versions**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | uuid | 主键 |
| `rule_set_id` | uuid | 所属规则集 |
| `version_no` | int | 递增（v1、v2…） |
| `status` | text | `draft/active/archived` |
| `source_filename` | text | 上传文件名 |
| `file_sha256` | text | 文件摘要（重复导入识别） |
| `raw_md` | text | 原文留档 |
| `parse_report` | jsonb | 通过/失败/未识别字段/行号原因 |
| `pass_count` / `fail_count` | int | 统计 |
| `created_by/created_at` | — | 导入人/时间 |
| `activated_by/activated_at` | — | 启用人/时间 |
| `previous_version_id` | uuid null | 回滚用 |

**rules**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `rule_version_id` | uuid | 所属版本 |
| `code` | text | `R-001`，版本内唯一 |
| `name` / `category` | text | 名称/类别 |
| `direction` | text | `in/out/both` |
| `action` | text | `block/alert` |
| `severity` | text | `high/medium/low` |
| `match_type` | text | `regex/keyword/wordlist` |
| `pattern` | text null | 正则或逗号分隔关键词 |
| `wordlist_id` | uuid null | 词表引用 |
| `enabled` | boolean | 单条启停（仅草稿与生效版本均可改，改生效版本需确认） |
| `raw_snippet` | text | 原始 Markdown 片段 |
| `line_no` | int | 起始行号 |

**behavior_scenarios**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | text | `B-001` |
| `dimension` | text | `member/key/dept/model/ip/session` |
| `scope_type` | text | `all/depts` |
| `scope_dept_ids` | uuid[] | 指定部门 |
| `metric` | text | `request_count/window_cost/failure_rate/off_hours_ratio/model_switch_count/volume_vs_baseline` |
| `threshold` | numeric | 阈值 |
| `unit` | text | `count/cny/percent/times` |
| `window` | text | `10m/15m/30m/60m/day` |
| `consecutive` | int | 1～5 |
| `action` | text | `block/alert` |
| `severity` | text | `high/medium/low` |
| `ban_minutes` | int null | 阻断时同时封禁会话时长 |
| `enabled` / `priority` | — | 优先级，数值小者先 |

**events**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `event_no` | text | `EVT-YYYYMMDD-NNNN`，唯一 |
| `ts` | timestamptz | 发生时间 |
| `source` | text | `rule/behavior/list/system` |
| `rule_code` / `scenario_code` | text null | 命中对象 |
| `direction` | text null | `in/out` |
| `action` | text | `block/alert` |
| `severity` | text | — |
| `status` | text | `pending/confirmed/false_positive` |
| `subject_type` | text | `member/key/dept/ip/session/system` |
| `subject_label` | text | 展示值（姓名/部门/IP/会话） |
| `member_id` / `dept_id` / `key_id` / `session_id` | — | 关联 |
| `request_id` / `call_id` | — | 回链 |
| `model` | text | — |
| `snippet_masked` | text | 脱敏片段，≤500 字 |
| `detail` | jsonb | 命中规则列表、指标值、阈值、窗口 |
| `dedup_key` | text | 唯一，防重复告警 |
| `handled_by/handled_at/handle_note` | — | 处置 |

**calls**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `request_id` | text | 唯一，`REQ-xxxxxxxx` |
| `ts` | timestamptz | 请求开始 |
| `key_id` / `member_id` / `dept_id` | uuid | 归属，写入时快照 |
| `model` | text | 对外模型名 |
| `upstream_model` | text null | 上游标识 |
| `prompt_tokens` / `completion_tokens` / `cached_tokens` | bigint | usage |
| `estimated` | boolean | 是否估算 |
| `cost` | numeric(18,6) | 复算成本 |
| `price_version_id` | uuid null | 价目版本 |
| `unit_prices` | jsonb | 计价时单价快照（in/out/cache） |
| `status` | text | 见附录 B |
| `dlp_action` | text | `pass/alert/block/skipped/error` |
| `dlp_direction` | text null | `in/out` |
| `dlp_rules` | text[] | 命中规则码 |
| `event_id` | uuid null | 回链 |
| `session_id` | text | — |
| `ip` | inet | 来源 IP |
| `stream` | boolean | 是否流式 |
| `retries` | int | 上游重试次数 |
| `latency_ms` / `upstream_latency_ms` | int | 总耗时/上游耗时 |
| `latency_breakdown` | jsonb | 各阶段耗时 |
| `ledger_state` | text | `pending/written/reconciled` |
| `created_at` | timestamptz | 落库时间 |

**list_entries**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `entry_no` | text | `L-B01` / `L-W01` |
| `side` | text | `block/allow` |
| `object_type` | text | `ip/account/dept` |
| `object_value` | text | IP/CIDR、`account_id`、部门 `code` |
| `reason` | text | 必填 |
| `source` | text | `manual/event` |
| `source_event_id` | uuid null | 回链 |
| `expires_at` | timestamptz null | 空=永久 |
| `status` | text | `active/expired/revoked` |
| `created_by/created_at` | — | — |

**audit_logs**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | bigserial | 主键 |
| `ts` | timestamptz | — |
| `actor` | text | `admin` / `deploy` / `system` |
| `action_type` | text | 见 13.2 |
| `object_type` / `object_id` | text | 对象 |
| `summary` | text | 一句话摘要 |
| `before` / `after` | jsonb null | 前后值 |
| `result` | text | `success/partial/failed` |
| `request_id` / `ip` | — | 来源 |

### 6.5 索引、保留与容量

关键索引：

```sql
calls(ts desc), calls(key_id, ts desc), calls(dept_id, ts desc),
calls(request_id) unique, calls(status, ts desc), calls(session_id)
events(ts desc), events(status, ts desc), events(session_id), events(request_id)
session_bans(session_id, status), session_bans(expires_at), session_bans(status)
list_entries(side, object_type, object_value, status)
audit_logs(ts desc), audit_logs(object_type, object_id)
api_keys(key_hash) unique, api_keys(dept_id, status)
rules(rule_version_id, code) unique
```

- 不做分区：1 千/日 × 180 天 ≈ 18 万行，单表足够；超过 500 万行再按 `ts` 月分区（写入 ADR 前评估）。
- 保留：`calls`、`events` 默认 180 天；`audit_logs` 默认 365 天且**不自动清理**（仅支持显式 `data.purge`，需二次确认并自身写审计）。
- 删除按批（每批 5,000 行，`LIMIT` 子查询），凌晨执行，避免长事务。

### 6.6 一致性与并发

| 场景 | 策略 |
| --- | --- |
| 额度扣减 | Redis 计数为主、DB 为准；每 30s 落库；超发容忍 1 个请求（文档化） |
| 账期重置 | 以 `period` 为幂等键；重置任务与请求并发时，请求按旧/新账期判定以 `period` 比较，不跨期累计 |
| 规则启用 | 单事务内切换 `active` 标记 + 写 outbox 通知网关刷新；网关按 `version_hash` 热加载 |
| 事件去重 | `dedup_key = source \| object \| rule \| floor(ts/60s)`，唯一约束冲突即丢弃 |
| 处置并发 | `events.version` 乐观锁，冲突返回 409 `conflict` |
| 私钥吊销 | 先写库再删缓存再调 LiteLLM；缓存删除失败由 TTL 60s 兜底 |

---

## 7. 接口契约

### 7.1 通用约定

- 数据面前缀：`/v1`；管理面前缀：`/api/admin/v1`。
- 认证：数据面 `Authorization: Bearer sk-...`；管理面 `gov_session` Cookie（HttpOnly、SameSite=Strict）+ `X-CSRF-Token`。
- 请求 ID：客户端可传 `X-Request-Id`（`[A-Za-z0-9-]{8,64}`），否则服务端生成 `REQ-<8 hex>`；响应头必带 `X-Request-Id`。
- 语言：`message` 为中文可读文案；`code` 为稳定机器码，不随文案变化。
- 时间：ISO 8601 带时区（`2026-12-29T15:31:00+08:00`）；列表默认 `ts desc`。
- 分页：`page`（1 起）、`page_size`（默认 20，最大 100）、`total`；超过 100 需导出。
- 幂等：`POST /keys`、`POST /events/{id}/dispose`、`POST /events/batch-dispose` 支持 `Idempotency-Key`（24h）。
- 错误结构（数据面与管理面同构，字段略有差异）：

```json
{
  "error": {
    "code": "quota_key",
    "message": "私钥本月配额已用尽，请续期或提额",
    "type": "insufficient_quota",
    "param": null,
    "request_id": "REQ-8B31E0"
  }
}
```

- 兼容性：保留 OpenAI 的 `error.message/type/param/code` 四个字段，附加字段与 `code` 枚举并存，OpenAI SDK 可直接读取 `message`；不改变 HTTP 状态语义。

### 7.2 数据面（OpenAI 兼容）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/v1/chat/completions` | 主入口，支持 `stream=true` |
| POST | `/v1/embeddings` | 向量化，仅入向检测 |
| GET | `/v1/models` | 返回该私钥可用模型（交集） |
| GET | `/healthz` `/readyz` `/metrics` | 运维接口，不鉴权，仅内网/本机可访问 |

请求头：

| 头 | 必填 | 说明 |
| --- | --- | --- |
| `Authorization` | 是 | `Bearer sk-...` |
| `X-Session-Id` | 否 | `[A-Za-z0-9._-]{1,64}`；缺失按「私钥 + IP」指纹 |
| `X-Request-Id` | 否 | 透传或生成 |
| `Content-Type` | 是 | `application/json` |

响应头：

| 头 | 出现条件 | 说明 |
| --- | --- | --- |
| `X-Request-Id` | 总是 | 调用明细可查 |
| `X-Event-Id` | 产生事件时 | 告警中心可查 |
| `X-DLP-Result` | 总是（数据面） | `pass` / `alert` / `block` / `in=pass;out=skipped_stream` |
| `X-Quota-Remaining` | 成功响应 | 私钥剩余额度（同单位） |
| `Retry-After` | 429 | 秒 |

### 7.3 错误码与响应体

| HTTP | `code` | 触发 | 附加字段 |
| --- | --- | --- | --- |
| 400 | `invalid_request` | 请求体不合法/超限 | `details` |
| 401 | `invalid_key` | 私钥不存在/停用/回收/过期 | `key_alias`（若可解析） |
| 403 | `model_not_allowed` | 模型不在私钥范围 | `model`、`allowed_models` |
| 403 | `blocklisted` | 命中黑名单 | `list_entry_no`、`object_type`、`event_id` |
| 403 | `session_banned` | 会话封禁中 | `session_id`、`expires_at`、`remaining_seconds`、`event_id` |
| 403 | `dlp_blocked` | 规则阻断（入/出向） | `rule_id`、`direction`、`event_id` |
| 403 | `behavior_blocked` | 行为场景阻断 | `scenario_id`、`metric`、`threshold`、`window`、`event_id` |
| 413 | `payload_too_large` | 超过 1 MB 或文本超扫描上限 | `limit_bytes` |
| 429 | `quota_key` | 私钥配额耗尽 | `quota_type=key`、`quota_used`、`quota_total`、`quota_unit`、`reset_at` |
| 429 | `quota_dept` | 部门总额耗尽 | `quota_type=dept`、`dept`、`dept_used`、`dept_total`、`quota_unit`、`reset_at` |
| 429 | `rate_limited` | RPM/TPM/并发超限 | `limit_type`、`retry_after` |
| 502/504 | `upstream_error` | 上游失败/超时 | `upstream_status`、`retryable` |
| 500 | `internal_error` | 未预期异常 | `request_id` |

示例（严格对齐原型 P3「拒绝码演示」）：

```json
// 429 quota_key
{"error":{"code":"quota_key","message":"私钥本月配额已用尽，请续期或提额","quota_type":"key","key":"litellm-rd-chenchen-01","quota_used":10000000,"quota_total":10000000,"quota_unit":"token","reset_at":"2027-01-01T00:00:00+08:00","request_id":"REQ-8B31E0"}}

// 429 quota_dept
{"error":{"code":"quota_dept","message":"所属部门本月总额已用尽，请联系管理员调整部门总额","quota_type":"dept","dept":"研发部","key":"litellm-rd-zhangwei-01","dept_used":12000000,"dept_total":12000000,"quota_unit":"token","reset_at":"2027-01-01T00:00:00+08:00","request_id":"REQ-2C64A9"}}

// 403 session_banned
{"error":{"code":"session_banned","message":"会话封禁中，剩余 11 分钟","session_id":"SESS-7F3A","expires_at":"2026-12-29T16:02:00+08:00","remaining_seconds":660,"event_id":"EVT-20261229-0139","request_id":"REQ-7B21D0"}}

// 403 dlp_blocked
{"error":{"code":"dlp_blocked","message":"请求命中规则 R-001 身份证号（入向，阻断）","rule_id":"R-001","direction":"in","type":"content_filter","event_id":"EVT-20261229-0150","request_id":"REQ-4A72C8"}}
```

### 7.4 管理面 API

统一前缀 `/api/admin/v1`。鉴权错误返回 `401 unauthenticated`，权限错误 `403 forbidden`（本期单管理员，实际只用于会话失效）。

| 分组 | 方法与路径 | 说明 |
| --- | --- | --- |
| 认证 | `POST /auth/login`、`POST /auth/logout`、`GET /auth/me`、`POST /auth/password` | 登录/登出/当前用户/改密 |
| 总览 | `GET /overview/summary`、`GET /overview/trend`、`GET /overview/protection`、`GET /overview/alerts` | KPI、近 7 日趋势、防护状态、临期与额度提醒 |
| 部门 | `GET/POST /departments`、`PATCH/DELETE /departments/{id}`、`PATCH /departments/{id}/budget` | 树、增删改、部门总额 |
| 人员 | `GET/POST /members`、`PATCH /members/{id}`、`POST /members/{id}/disable`、`POST /members/{id}/enable` | `disable` 体 `{mode:"revoke_keys" 或 "keep_keys"}`（Q29 默认 `revoke_keys`） |
| 私钥 | `GET/POST /keys`、`GET/PATCH /keys/{id}`、`POST /keys/{id}/renew`、`POST /keys/{id}/revoke`、`GET /keys/{id}/guide` | 发放返回 `secret` 仅一次；`guide` 返回 baseURL/模型/示例（无明文） |
| 额度 | `GET /quotas`、`GET /quota-denials`、`POST /quotas/simulate-error` | 列表、超额记录、拒绝码演示（demo 环境可用） |
| 模型 | `GET/POST /channels`、`PATCH /channels/{id}`、`POST /channels/{id}/disable`、`POST /channels/{id}/test` | 通道 CRUD、停用、连通性测试 |
| 凭据 | `GET /channels/{id}/credentials`、`PUT /channels/{id}/credentials`、`POST /channels/{id}/credentials/rotate` | 仅返回末 4 位 |
| 价目 | `GET /prices/versions`、`POST /prices/versions`、`POST /prices/versions/{id}/publish`、`GET /prices/items` | 只增版本，发布后不追溯 |
| 规则 | `POST /rules/import`、`GET /rules/versions`、`GET /rules/versions/{id}`、`POST /rules/versions/{id}/activate`、`POST /rules/versions/{id}/rollback`、`POST /rules/versions/{id}/abandon`、`GET /rules`、`PATCH /rules/{id}`、`POST /rules/test-run` | 导入→草稿→启用→回滚；`test-run` 不产生调用 |
| 行为 | `GET/POST /behaviors/scenarios`、`PATCH /behaviors/scenarios/{id}`、`POST /behaviors/scenarios/{id}/toggle`、`POST /behaviors/import`、`POST /behaviors/preview`（P2） | 场景与导入 |
| 事件 | `GET /events`、`GET /events/{id}`、`POST /events/{id}/dispose`、`POST /events/batch-dispose` | `dispose` 体 `{action:"confirm" 或 "false_positive", note}` |
| 封禁 | `GET /sessions/bans`、`POST /sessions/{sid}/ban`、`POST /sessions/bans/{id}/release` | 封禁、列表、解封 |
| 名单 | `GET/POST /lists`、`PATCH/DELETE /lists/{id}`、`POST /lists/import`（P2） | 三对象、冲突提示 |
| 调用 | `GET /calls`、`GET /calls/{request_id}` | 明细与复算详情 |
| 审计 | `GET /audit-logs`、`GET /audit-logs/{id}`、`GET /audit-logs/export` | 只读 |
| 设置 | `GET/PUT /settings`、`GET /settings/notifications`、`PUT /settings/notifications`、`GET /system/selfcheck/last` | 配置与最近自检 |
| 导出 | `GET /exports/{resource}.csv` | 事件/明细/审计/名单 |

关键请求/响应示例：

```json
// POST /keys
{"member_id":"...","purpose":"IDE 插件 · 日常问答","allowed_models":["gpt-4o-mini","deepseek-chat"],
 "quota":{"unit":"token","limit":5000000},"expires_at":"2027-01-28","limits":{"rpm":60,"tpm":90000,"max_concurrency":4}}
// 201
{"id":"...","key_alias":"litellm-e1008-01","secret":"sk-...","secret_last4":"9f2a",
 "base_url":"https://gateway.corp.local/v1","allowed_models":["gpt-4o-mini","deepseek-chat"],
 "quota":{"unit":"token","limit":5000000,"used":0},"expires_at":"2027-01-28","status":"active"}
```

```json
// POST /rules/import  (multipart: file, mode=overwrite|append)
{"version_id":"...","version_no":8,"status":"draft","pass":12,"fail":3,"ignored_fields":[{"line":74,"field":"优先级"}],
 "failures":[{"line":48,"rule_id":"R-013","reason":"regex_compile_error","detail":"unterminated group"}],
 "diff":{"added":1,"changed":2,"removed":1},"affected_keys":27}
```

```json
// POST /events/{id}/dispose
{"action":"confirm","note":"已核实为批量合同核对任务","also":{"add_blocklist":{"side":"block","object_type":"account","object_value":"sunhao@corp","reason":"短时高频","expires_at":null},"ban_session":{"minutes":30}}}
```

### 7.5 内部接口（网关 ↔ LiteLLM ↔ worker）

| 调用 | 方向 | 契约 |
| --- | --- | --- |
| `/key/generate`、`/key/update`、`/key/delete`、`/key/info`、`/key/list` | admin → LiteLLM | master key 鉴权；字段按锁定版本，封装在 `integrations/litellm_client` |
| `/model/new`、`/model/update`、`/model/info`、`/health/liveliness` | admin/admin-worker → LiteLLM | 同上 |
| `/v1/chat/completions`、`/v1/embeddings` | gateway → LiteLLM | 透传原始虚拟密钥；仅内网 |
| 规则版本刷新 | admin → gateway | Redis pub/sub `gov:rules:reload` + `version_hash`；网关兜底每 30s 轮询 |
| 封禁写入 | admin → Redis + DB | `SET ban:{sid} {ban_id} EX ttl`；DB 记录为准 |
| 配置刷新 | admin → gateway | Redis pub/sub `gov:config:reload` |

### 7.6 12 页 → 接口映射（功能闭环核对）

| 页面 | 主要接口 | 验收 |
| --- | --- | --- |
| P1 总览 | `GET /overview/summary`、`/overview/trend`、`/overview/protection`、`/overview/alerts`、`GET /events?status=pending&limit=5`、`GET /sessions/bans` | H-1、I-1、F-1 |
| P2 私钥 | `GET/POST /keys`、`POST /keys/{id}/renew`、`POST /keys/{id}/revoke`、`GET /keys/{id}/guide` | A-1、A-2 |
| P3 额度 | `GET /quotas`、`GET /quota-denials`、`PATCH /departments/{id}/budget`、`POST /quotas/simulate-error` | A-1、F-1 |
| P4 部门与人员 | `GET/POST/PATCH /departments`、`GET/POST/PATCH /members`、`POST /members/{id}/disable` | A-1、I-1 |
| P5 规则 | `POST /rules/import`、`GET /rules/versions`、`POST /rules/versions/{id}/activate`、`/rollback`、`/abandon`、`PATCH /rules/{id}`、`POST /rules/test-run` | B-1～B-4 |
| P6 行为场景 | `GET/POST/PATCH /behaviors/scenarios`、`POST /behaviors/scenarios/{id}/toggle`、`POST /behaviors/import` | C-1、C-2 |
| P7 告警中心 | `GET /events`、`GET /events/{id}`、`POST /events/{id}/dispose`、`GET /sessions/bans`、`POST /sessions/{sid}/ban`、`POST /sessions/bans/{id}/release` | E-1、E-2、F-2 |
| P8 黑白名单 | `GET/POST/PATCH/DELETE /lists` | D-1～D-3 |
| P9 调用明细 | `GET /calls`、`GET /calls/{request_id}` | F-1、F-2 |
| P10 操作记录 | `GET /audit-logs`、`GET /audit-logs/{id}` | E-2、J-3、J-4 |
| P11 模型与价目 | `GET/POST/PATCH /channels`、`POST /channels/{id}/test`、`POST /channels/{id}/disable`、`PUT /channels/{id}/credentials`、`POST /prices/versions`、`POST /prices/versions/{id}/publish` | J-1、J-2 |
| P12 系统与通知 | `GET/PUT /settings`、`GET/PUT /settings/notifications`、`GET /system/selfcheck/last` | J-3、J-4 |

---

## 8. DLP 规则解析

### 8.1 解析流程

```
上传 .md → 读取（UTF-8，去 BOM，CRLF→LF）→ 分块（## / ### 标题）→ 字段行解析
        → 归一（全角冒号、方向/动作/级别枚举）→ 校验（必填、ID 唯一、正则编译、词表存在）
        → 生成解析报告 → 通过项写入新版本（draft）→ 管理员启用 → 编译缓存热切换
```

- 标题下必须是 `- 键: 值`；识别 `:` 与 `：`，键去空白。
- 未识别字段忽略但进入报告（示例：`优先级`）。
- 代码块（```）内文本不参与字段解析，避免示例误判。
- 文件大小上限 1 MB、段数上限 500，超限直接拒绝并给原因。

### 8.2 字段与枚举归一

| 字段 | 归一规则 |
| --- | --- |
| 方向 | `入向/in/ingress` → `in`；`出向/out/egress` → `out`；`双向/both` → `both`；多个用 `,`、`，`、`、` 分隔 |
| 动作 | `阻断/block` → `block`；`告警/alert` → `alert`；其他值失败 |
| 级别 | `高/high`、`中/medium`、`低/low` |
| 匹配方式 | `正则/regex`、`关键词/keyword`、`词表/wordlist` |
| 关键词 | 按中英文逗号切分、去空、去重、长度 ≤64；总数 ≤2,000 |
| 词表 | 必须 `词表: WS-001` 且该词表存在，否则该条失败 |

### 8.3 校验与报告

校验项与失败原因码：

| 原因码 | 说明 |
| --- | --- |
| `missing_field` | 缺必填字段（报告带字段名与行号） |
| `invalid_enum` | 动作/方向/级别/匹配方式取值非法 |
| `duplicate_id` | 版本内 ID 重复（保留首条） |
| `regex_compile_error` | 正则编译失败（带 Python 错误摘要） |
| `regex_too_long` | 表达式 > 2,000 字符 |
| `wordlist_not_found` | 词表不存在 |
| `empty_section` | 标题下无字段 |
| `name_too_long` | 名称 > 40 字 |

- 导入模式：`overwrite`（整版本替换）与 `append`（保留现有规则，ID 冲突以新文件为准）。
- 结果三态：全部成功 / 部分成功（默认只导入通过项）/ 全部失败（无通过项则报错，不生成版本）。
- 相同 `file_sha256` 再次导入需显式 `force=true`，否则返回 `409 duplicate_import`。
- 原文 `raw_md`、解析结果 `parse_report`、每个规则 `raw_snippet` 三者同时留档（需求 6.3.6）。

### 8.4 编译产物与热切换

- 编译产物 `CompiledRuleSet{version_hash, rules[]}`：
  - 正则规则：`regex.compile(pattern, flags)`，单规则超时 100ms；
  - 关键词规则：合并为 Aho-Corasick 自动机（一次扫描命中全部关键词）；
  - 词表规则：每个词表一个自动机，按词表 ID 复用。
- 缓存：进程内 LRU（当前生效版本 + 最近 2 个历史版本），另存 Redis `rules:active:{version_hash}` 供网关冷启动加载。
- 启用流程：DB 事务（旧版本 `archived`、新版本 `active`）→ 写 outbox → Redis pub/sub 通知 → 网关拉取并原子替换指针（`asyncio.Lock` 保护），失败保留旧版本并在下次轮询重试。
- 回滚：`POST /rules/versions/{id}/rollback` 将目标历史版本重新置 `active`，同样走热切换。

### 8.5 匹配执行

| 项 | 规则 |
| --- | --- |
| 扫描对象（入向） | `messages[*].content` 拼接，`role` 以 `\n` 分隔；忽略 `tool_calls` 结构体，仅扫文本 |
| 扫描对象（出向） | `choices[*].message.content` 拼接；非流式 |
| 截断 | 单请求扫描文本上限 128 KB，超出截断并置 `scan_truncated=true`（事件与明细可见） |
| 顺序 | 先 `block` 类规则（按 severity 高→低、文件顺序），命中即止；再 `alert` 类规则全部评估并合并为一条事件 |
| 事件 | 一个请求最多一条 DLP 事件；`detail.matched_rules[]` 记录全部命中规则码，`rule_code` 记首条 |
| 超时预算 | 整次检测 2,000 ms（可配）；单正则 100 ms；超预算按降级策略 |
| 降级 | `fail-open`（默认）：放行 + `dlp_error` 系统事件（同类 5 分钟去重）；`fail-closed`：403 `dlp_blocked`，`detail.degraded=true` |
| 白名单 | `skip_content=true` 时跳过入向与出向内容规则，`dlp_action=skipped`，行为统计与记账照常 |

### 8.6 片段脱敏与事件

- 只存**脱敏后的命中上下文**（前后各 40 字，整体 ≤500 字），绝不存完整 prompt/completion。
- 脱敏规则：命中子串保留首 4 与末 4 字符，中间以 `*` 替代并按长度归一（如 `1101**********1234`）；短于 8 字符整体替换为 `***`。
- 模板与原型一致：`{{1101**********1234}}`。
- 事件 `detail` 记录：`rule_codes[]`、`direction`、`severity`、`engine=rule`、`scan_truncated`、`degraded`、`elapsed_ms`。

### 8.7 行为规则文件解析

行为规则与内容规则共用同一 Markdown 结构（`## B-001 名称` + `- 键: 值`），复用解析器，仅字段表不同：

| 字段 | 必填 | 归一 | 说明 |
| --- | --- | --- | --- |
| 场景 ID | 是 | `B-\d{3}`，版本内唯一 | 重复则整条失败 |
| 统计维度 | 是 | 账号→`member`、私钥→`key`、部门→`dept`、模型→`model`、IP→`ip`、会话→`session` | — |
| 范围 | 是 | `全部部门`→`all`；`指定部门` + `部门: D01,D02`→`depts` | 缺 `部门:` 视为失败 |
| 指标 | 是 | 六个指标枚举（9.1） | — |
| 阈值 | 是 | 数字 >0；`%` 类指标限 0～100 | 非法即失败 |
| 窗口 | 是 | `10分钟/15分钟/30分钟/60分钟/当日` → `10m/15m/30m/60m/day` | — |
| 连续窗口数 | 是 | 1～5 | 超范围失败 |
| 动作 | 是 | `阻断/告警` | — |
| 级别 | 是 | `高/中/低` | — |
| 封禁会话 | 否 | `N分钟`，1～1,440 | 仅动作=阻断时有效，否则忽略并报告 |
| 说明 | 否 | 文本 | 展示用 |

- 失败原因码沿用 8.3，新增 `scope_dept_missing`、`threshold_out_of_range`、`ban_without_block`。
- 导入生成新的 `behavior_versions`；**场景默认停用**，需管理员在 P6 显式启用后才参与判定（与规则草稿态同样的保守默认，见第 19 章待确认 A-1）。
- 导入报告同样保留原文、解析结果与失败明细；重复导入按 `file_sha256` 识别。

---

## 9. 行为窗口计算

### 9.1 指标定义

| 指标 | 计算 | 单位 | 备注 |
| --- | --- | --- | --- |
| `request_count` | 窗口内受管请求数（含被 DLP/名单/封禁拒绝） | 次 | 关键口径 K1 |
| `window_cost` | 窗口内 `calls.cost` 之和 | 元 | 未转发请求成本为 0 |
| `failure_rate` | 窗口内「上游失败 + 限流 + 额度拒绝」÷ 窗口内请求数 | % | DLP/名单阻断不计入失败，但计入分母 |
| `off_hours_ratio` | 窗口内非工作时段请求数 ÷ 窗口内请求数 | % | 工作时段默认周一至周五 09:00–19:00（可配） |
| `model_switch_count` | 同一维度对象相邻两次调用 `model_tier` 变化且新调用为 `high` 的次数 | 次 | `model_tier` 在通道上标记 `standard/high` |
| `volume_vs_baseline` | 当前窗口调用量 ÷ 近 N 日同长度窗口均值 | 倍 | N 取场景配置的 `7/14/30`，默认 7；数据不足 7 天不触发 |

### 9.2 维度与范围

- 维度值解析：`member` → `member_id`；`key` → `key_id`；`dept` → `dept_id`；`model` → 对外模型名；`ip` → 客户端 IP（IPv4/IPv6 归一）；`session` → `session_id`。
- 范围：`all` 或指定部门列表；范围过滤在事件生成前完成（不在统计层过滤，避免误伤其他部门数据复用）。
- 阈值比较：`>=` 视为达标（与原型「超 60 次」一致，第 61 次触发）。

### 9.3 滑动窗口实现

按分钟分桶，避免每次请求扫描原始明细：

```
key:   bw:{scene_id}:{dim_value}:{metric}      (hash)
field: {epoch_minute}                          (int)
value: 该分钟累计值
TTL:   window_len + 10min（day 窗口用独立日键，TTL 3 天）
```

- 每次请求：`HINCRBY` 当前分钟桶（`request_count` +1、`window_cost` +本请求成本、失败类 +1 等），然后 `HMGET` 最近 N 个分钟桶求和。
- 窗口 10/15/30/60 分钟分别读 10/15/30/60 个字段，一次 pipeline 往返；`day` 窗口读当日聚合键 `bw:day:{scene}:{dim}`。
- 成本在响应结束后才知道，因此 `window_cost` 采用「请求结束后异步回填」；入向被拒请求成本为 0，无需回填。
- Redis 重启：窗口数据可丢（易失），重建期为 1 个窗口长度；期间行为告警可能漏报，恢复后自动正常。该降级在自检与运维手册中说明。

### 9.4 连续窗口判定

- 窗口按 epoch 对齐切块：`win_index = floor(now_epoch / window_seconds)`。
- 当某请求使当前窗口指标 ≥ 阈值时，将 `win_index` 记入达标集合：

```
key: bsc:ok:{scene_id}:{dim_value}   (zset, score=win_index, member=win_index)
key: bsc:streak:{scene_id}:{dim_value} (hash: last_win, streak)
```

- 判定：读取最近 `consecutive` 个 `win_index`（含当前）是否全部在达标集合中；是则触发，并写 `bsc:fired:{scene}:{dim}`（该窗口只触发一次，TTL = 窗口长度）。
- 集合保留 `consecutive + 2` 个窗口，自动裁剪。
- 语义与验收 C-2 对齐：仅 1 个窗口超阈值不触发；连续 2 个窗口均达标才触发。
- 首个窗口无历史数据时 `streak` 从 1 开始，不误判。

### 9.5 多场景冲突

- 多场景同时命中：动作取最严（`block` > `alert`）；同级取「先命中」（`priority` 升序，再按 `code` 升序）。
- 只生成一条行为事件（`scenario_code` 记最终采用者，`detail.also_hit[]` 记录其余）。
- 同一 `(scene, dim_value)` 在同一窗口只触发一次；跨窗口按 9.4 的 `fired` 键去重。
- 阻断时若场景配置了 `封禁会话`，同时创建封禁（第 10 章）；告警动作不封禁。

### 9.6 基线计算

- `baseline.rebuild` 每日 01:00 计算：按维度对象统计近 7/14/30 日的日均请求数，写入 `metric_baselines`。
- 折算到窗口：`expected = daily_avg * (window_minutes / 1440)`；`volume_vs_baseline = current / max(expected, 1)`。
- 数据不足 7 天：`insufficient_data=true`，场景不触发，页面显示提示。

---

## 10. 会话与封禁

### 10.1 会话标识

| 来源 | 规则 |
| --- | --- |
| `X-Session-Id` | 合法（`[A-Za-z0-9._-]{1,64}`）则直接使用 |
| 缺失/非法 | `FP-` + `sha256(key_id + "\|" + client_ip)[:16]` |
| 记录 | `sessions(session_id, key_id, member_id, ip, first_seen, last_seen, request_count)` 异步 upsert |

> NAT 风险（需求 R3）：指纹法在共享出口会把多人归并为一个会话，因此**封禁默认以显式 `X-Session-Id` 为主**；指纹会话封禁 TTL 更短（默认 15 分钟，可配），页面提示「指纹会话」标记。

### 10.2 封禁流程

1. 来源：事件详情「封禁会话」、行为场景 `ban_minutes`、批量处置。
2. 写库：`session_bans(status=active, minutes, expires_at, source_event_id, reason, created_by)`。
3. 写缓存：`SET ban:{session_id} {ban_id} EX ttl`。
4. 生效：管线 S3 读缓存（未命中查库 `status=active AND expires_at>now()`），命中即 403 `session_banned`（附剩余秒数与来源事件）。
5. 到期：Redis TTL 自然失效；worker 每分钟把过期记录置 `expired`（列表不再显示）。
6. 解封：`POST /sessions/bans/{id}/release` → DB `released` + `DEL ban:{sid}` + 审计。
7. 重复封禁：同会话已有 active 封禁时，新封禁取 `max(现有到期, 新到期)`，不叠加多条 active 记录（避免列表噪声）。

### 10.3 封禁期请求语义

- 记 `calls(status=session_banned)`，计入受管调用量，用于观察封禁效果。
- 不生成新事件（避免事件风暴），不延长封禁，不参与行为触发（避免自我放大）。
- 页面：P2 私钥列表显示「封禁中 · 剩 N 分」；P7 封禁 Tab 显示来源事件、剩余时间、操作人；P1 防护状态卡显示封禁数。

### 10.4 与其他拒绝的优先级

`黑名单` > `会话封禁` > `规则阻断` > `行为阻断` > `额度` > `限流`。理由：封禁是管理员显式处置结果，应先于内容检测返回，减少无效扫描。

---

## 11. 黑白名单

### 11.1 匹配对象与归一

| 对象 | 来源 | 归一 |
| --- | --- | --- |
| IP | 请求来源（取 `X-Forwarded-For` 最左，需信任代理配置；否则 socket IP） | IPv4/IPv6 `ipaddress` 归一；支持 CIDR（如 `10.20.30.0/24`） |
| 账号 | `members.account_id`（调用主体标识），或 `api_keys.key_alias` | 小写去空白；`account_id` 优先，别名兜底 |
| 部门 | `departments.code` | 大写归一；含子部门时按 `path` 前缀匹配（可配） |

### 11.2 判定顺序与语义

```
① 查黑名单（IP / 账号 / 部门）  任一命中 → 403 blocklisted + 事件（source=list）
② 查白名单（IP / 账号 / 部门）  任一命中 → skip_content=true，继续执行
③ 正常内容规则与行为检测
```

- **黑名单优先**：同一对象同时存在黑白名单时按黑名单处理（D-3），页面显示「冲突 · 黑优先」。
- **白名单语义**：只跳过内容规则（入向与出向），**不跳过**行为统计、额度、限流、记账（D-2）。
- **黑名单语义**：不依赖规则是否命中，直接阻断并写告警事件；不计成本；计入受管调用量。
- 名单有效期：`expires_at` 为空表示永久；判定时 `status=active AND (expires_at IS NULL OR expires_at > now())`。
- 缓存：名单全量加载至进程内（`side → dict`），变更通过 Redis pub/sub 刷新，兜底 30s 轮询；规模（≤1,000 条）可全量常驻。

### 11.3 名单来源与回链

- 从事件「加入黑名单」时自动带 `source=event`、`source_event_id`，列表展示「来源事件」可点击回链（M5-5）。
- 删除名单为软删除（`revoked`），保留审计；已产生事件与调用不受影响。

---

## 12. 配置双通道

### 12.1 通道与优先级

```
界面配置（DB config_items / 业务表）  >  config.yaml（初始化与应急）  >  内置默认值
```

- **界面为主**（Q20）：模型与凭据、价目、告警通知、系统设置、规则文件、名单、组织，全部存 DB 并即时生效。
- **文件通道**：仅在以下情况生效：
  1. 首次启动（DB 无该配置项）作为初值；
  2. 应急模式 `GOV_CONFIG_SOURCE=file`（DB 不可用或管理员锁死时）；
  3. 显式执行 `gov-admin config apply --from-file`（运维动作，写审计）。
- **不可界面化项**：端口、时区、数据库/Redis 连接、镜像 tag、数据保留天数（P12 只读展示）、检测超时上限（只读展示）。这些只在 `.env` / `config.yaml`。

### 12.2 配置项与来源标记

`config_items(key, value jsonb, value_type, source, updated_by, updated_at, need_restart)`：

| `source` | 含义 | 页面表现 |
| --- | --- | --- |
| `ui` | 管理员在界面修改 | 正常 |
| `file` | 由配置文件带入 | 展示「来自配置文件」并提示保存后转为界面配置 |
| `default` | 内置默认 | 展示「默认值」 |
| `emergency` | 应急模式覆盖 | 顶部全局提示条 |

界面上可改的配置项（按 P12 四分组）：

| 分组 | `config_items.key` | 类型 | 默认 | 备注 |
| --- | --- | --- | --- | --- |
| 通知 | `notify.inapp_enabled` | bool | true | 站内推送总开关 |
| 通知 | `notify.min_severity` | enum | `high` | `high/medium/low` 对应「仅高危/高危+中危/全部」 |
| 通知 | `notify.digest` | enum | `realtime` | `realtime/hourly` |
| 通知 | `notify.recipients` | string[] | `[]` | 邮箱，本期仅记录与展示 |
| 通知 | `notify.channels` | object | `{inapp:true,email:false,webhook:false}` | 邮件/Webhook 置灰（P2） |
| 会话与安全 | `session.idle_timeout_minutes` | int | 30 | 管理员会话超时 |
| 会话与安全 | `quota.default_unit` | enum | `token` | `token/request` |
| 会话与安全 | `quota.period` | enum | `calendar_month` | 只读 |
| 会话与安全 | `retention.days` | int | 180 | 只读，实际以配置文件为准 |
| 检测策略 | `dlp.fail_mode` | enum | `open` | `open/closed` |
| 检测策略 | `dlp.timeout_ms` | int | 2000 | 只读展示 |
| 环境 | `env.label` | enum | `demo` | `demo/prod`，影响顶栏角标与导出前缀 |
| 环境 | `gateway.base_url` | string | — | 只读展示，由 `.env` 推导 |

### 12.3 冲突与一致性

- 启动时对比 DB 与 `config.yaml`：同名不同值写入 `config_conflicts`（内存对象）并记系统事件；P12 顶部显示「配置差异」提示条（对应原型 `configNotice`），可查看并关闭。
- 界面保存后 `source=ui`，此后文件值不再覆盖，除非显式执行 `apply --from-file`。
- 需要重启的项（端口、时区、连接串）在界面只读，并提示「由部署参数管理，修改需重启」。
- 所有配置变更（界面或文件）写 `audit_logs`，含前后值（M8-7）。

### 12.4 `config.yaml` 建议内容

```yaml
server:
  console_port: 8080
  gateway_port: 4000
  timezone: Asia/Shanghai
  env_label: demo            # demo | prod
retention:
  calls_days: 180
  events_days: 180
  audit_days: 365            # 0 表示不自动清理
dlp:
  scan_max_bytes: 131072
  timeout_ms: 2000
  regex_timeout_ms: 100
  fail_mode: open            # open | closed
session:
  default_ban_minutes: 30
  fingerprint_ban_minutes: 15
  idle_timeout_minutes: 30
behavior:
  work_hours: "09:00-19:00"
  work_days: "1-5"
  baseline_days: 7
quota:
  default_unit: token        # token | request
  period: calendar_month
```

---

## 13. 审计与操作记录

### 13.1 原则

- 只追加，不修改、不删除；应用角色无 `UPDATE/DELETE` 权限（数据库层 `REVOKE` + 触发器兜底）。
- 记录「谁、何时、对什么、做了什么、改前改后、结果」。
- 管理员操作、部署脚本操作（`actor=deploy`）、系统自动动作（`actor=system`）统一入表。
- 页面 P10 只读；导出 CSV；筛选仅「时间范围 + 操作类型 + 对象搜索」（评审瘦身）。

### 13.2 操作类型

`key.issue`、`key.renew`、`key.revoke`、`key.update`、`member.create`、`member.update`、`member.disable`、`member.enable`、`dept.create`、`dept.update`、`dept.delete`、`dept.budget.update`、`rules.import`、`rules.activate`、`rules.rollback`、`rules.abandon`、`rules.toggle`、`behaviors.import`、`behaviors.update`、`behaviors.toggle`、`event.confirm`、`event.false_positive`、`event.batch`、`session.ban`、`session.unban`、`list.create`、`list.update`、`list.delete`、`channel.create`、`channel.update`、`channel.disable`、`credential.rotate`、`price.publish`、`settings.save`、`config.file_apply`、`admin.password`、`admin.bootstrap`、`deploy.upgrade`、`deploy.rollback`、`data.purge`。

### 13.3 事件处置时间线

- `event_actions(event_id, ts, actor, action, note, before_status, after_status)` 与 `events` 同步写；P7 抽屉按时间线展示。
- 批量处置为每条事件各写一条，另写一条 `event.batch` 汇总。

---

## 14. 可观测性

### 14.1 健康检查

| 端点 | 用途 | 检查内容 |
| --- | --- | --- |
| `/healthz` | 存活 | 进程可响应（不查依赖） |
| `/readyz` | 就绪 | DB `SELECT 1`、Redis `PING`、LiteLLM `/health/liveliness`、规则版本已加载 |
| `/metrics` | Prometheus | 见 14.3；仅内网或本机访问 |

### 14.2 日志

- 结构化 JSON，字段：`ts`、`level`、`service`、`request_id`、`event_id`、`key_alias`（脱敏为 `key_id` 前缀）、`dept_id`、`model`、`status`、`latency_ms`、`stage_ms{}`、`dlp{scanned,matched,action,truncated,degraded}`、`upstream_status`、`retries`。
- **禁止记录**：完整 prompt/completion、明文私钥、上游 Key、Cookie、请求体。
- 输出到 stdout（Docker 采集），`json-file` 驱动限制 `max-size=50m`、`max-file=5`。

### 14.3 指标

| 指标 | 类型 | 标签 |
| --- | --- | --- |
| `gov_requests_total` | counter | `route`、`status`、`code` |
| `gov_request_duration_seconds` | histogram | `stage`（auth/list/session/dlp_in/behavior/quota/upstream/dlp_out） |
| `gov_dlp_scan_duration_seconds` | histogram | `direction`、`engine` |
| `gov_dlp_errors_total` | counter | `reason` |
| `gov_events_total` | counter | `source`、`action`、`severity` |
| `gov_quota_denials_total` | counter | `quota_type` |
| `gov_banned_sessions` | gauge | — |
| `gov_outbox_pending` | gauge | `topic` |
| `gov_ledger_lag_seconds` | gauge | — |
| `litellm_up` | gauge | — |

- 不暴露任何比率类业务指标（覆盖率等）；成功率类技术指标仅用于运维面板，不进入产品页面。

### 14.4 运维可见性（界面外）

- 自检报告（JSON + 文本）落 `reports/`，P12 可读最近一次结论摘要。
- 部署与升级日志落 `logs/deploy-<ts>.log`。
- 不内置 Grafana/Prometheus 服务（Q20 下架监控界面）；`/metrics` 供部署方自行接入。

---

## 15. 安全与凭据管理

| 面 | 措施 |
| --- | --- |
| 管理员认证 | Argon2id（内存 64MB、迭代 3）；密码 ≥12 位含三类字符；首登强制改密；连续 5 次失败锁定 10 分钟 |
| 会话 | 随机 256-bit token 存 Cookie（HttpOnly、Secure、SameSite=Strict），服务端存哈希；30 分钟空闲超时（可配）；登出即失效 |
| CSRF | 双提交 Token（`X-CSRF-Token`）+ `Origin` 校验；仅接受 `application/json` |
| 私钥 | 明文仅在发放响应出现一次；库中只存 SHA-256；日志与事件不出现明文；列表只显示末 4 位 |
| 上游凭据 | AES-256-GCM 加密，KEK 来自 `secrets/kek`（600）或 `.env`；AAD 绑定 `credential_id + version`；轮换保留旧版本供解密，成功后置 `retired` |
| 内部调用 | gateway/admin → LiteLLM 使用 master key（环境变量注入，不写配置文件）；LiteLLM 端口不发布、管理 UI 关闭 |
| 网络 | 仅 4000/8080 发布；DB/Redis/LiteLLM 在 `internal` 网络；出向仅白名单域名；管理面可选 IP 白名单 |
| 容器 | 非 root（uid 10001）、`cap_drop: ALL`、`no-new-privileges`、只读根文件系统 + tmpfs；资源限额 |
| 输入 | 请求体 ≤1 MB；header 总量 ≤16 KB；会话 ID 正则校验；正则超时防 ReDoS；Markdown 导入大小/段数上限 |
| 数据 | 事件只存脱敏片段；导出 CSV 做公式注入转义（`=+-@` 前置 `'`）；备份可选 GPG 加密 |
| 审计 | 应用角色无审计表写改权限（仅 INSERT）；审计不可删；`data.purge` 需二次确认并自身写审计 |
| 供应链 | 镜像 digest 固定；离线包提供 `SHA256SUMS`；依赖锁定（`uv.lock` / `package-lock.json`）；构建在 CI 完成 |
| 传输 | 生产建议前置 Caddy/Nginx 终止 TLS（自签或内部 CA）；不绑定域名与证书（可移植要求） |

**不做的安全项**（本期明确）：SSO、多因素、多管理员分权、国密算法、KMS 托管、WAF、DLP 打码放行。

---

## 16. 性能与容量

### 16.1 时延预算（网关自身开销，不含上游）

| 阶段 | p50 | p95 | 备注 |
| --- | --- | --- | --- |
| 鉴权（Redis/库） | 1 ms | 3 ms | 缓存命中 |
| 名单 | <1 ms | 1 ms | 进程内全量 |
| 会话/封禁 | <1 ms | 2 ms | Redis |
| 入向 DLP（12 条规则、4 KB） | 3 ms | 15 ms | 正则 + AC |
| 行为统计（6 场景） | 1 ms | 3 ms | 1 次 pipeline |
| 额度/限流 | 1 ms | 2 ms | Redis |
| 出向 DLP（2 KB） | 2 ms | 10 ms | — |
| **合计新增** | **≤10 ms** | **≤40 ms** | 目标；上游 300–3000 ms 占主导 |

- CPU 密集的 DLP 扫描放线程池（`anyio.to_thread`），避免阻塞事件循环；20 rps 下单核足够。
- SSE 直通不缓冲整包，逐块转发；出向检测跳过的标注在首个响应头返回。

### 16.2 吞吐与资源

| 项 | 设计值 | 说明 |
| --- | --- | --- |
| 峰值 QPS | 20 | 日千级的 20 倍余量 |
| 网关实例 | 1（可水平扩到 2） | 无状态，Redis 共享 |
| 网关内存 | 300–500 MB | 规则集与名单常驻 |
| 控制面内存 | 250–400 MB | — |
| Postgres | 2 vCPU / 2 GB | shared_buffers 512MB |
| Redis | 0.5 vCPU / 256 MB | 实际 <64 MB |
| 单机规格 | 4 vCPU / 8 GB / 100 GB | 含镜像与备份 |

### 16.3 存储增长

| 数据 | 日增 | 180 天 |
| --- | --- | --- |
| `calls` | 1,000 行 ≈ 1.2 MB | ≈ 210 MB |
| `events` | ≤200 行 ≈ 0.3 MB | ≈ 55 MB |
| `audit_logs` | ≤100 行 | ≈ 30 MB |
| Redis | 窗口键按场景数 × 维度值，<10 MB | — |
| 应用日志 | 50 MB（轮转 5 份） | 250 MB |
| 镜像 + 备份 | ≈ 8 GB | — |

### 16.4 失效与降级

| 失效 | 影响 | 降级 |
| --- | --- | --- |
| Redis 不可用 | 无法判封禁/窗口/额度缓存 | 网关读 DB 直查（限流退化），`/readyz` 失败；请求仍可服务 |
| Postgres 不可用 | 无法鉴权/记账 | 返回 503 `internal_error`（安全优先）；已在内存的密钥可短暂服务（可配） |
| LiteLLM 不可用 | 无法调用模型 | 502 `upstream_error`；控制台仍可读 |
| worker 停止 | 记账积压 | outbox 堆积告警；恢复后按序补账（M7-3） |
| 规则加载失败 | DLP 不可用 | 保留旧版本；无旧版本时按 fail 策略 |

---

## 17. 风险与对策

| 编号 | 风险 | 影响 | 对策 |
| --- | --- | --- | --- |
| AR1 | LiteLLM 开源版接口/行为随版本变化 | 密钥同步失败、错误码漂移 | digest 锁定；所有调用收敛到 `litellm_client`；升级前契约测试；失败降级 `sync_pending` |
| AR2 | 前置网关 + LiteLLM 两跳增加时延与故障点 | 调用变慢/失败 | 本机网络，新增 ≤10ms；LiteLLM 健康探测；网关直接映射上游错误 |
| AR3 | 行为窗口依赖 Redis，重启丢窗口 | 短时漏报 | 窗口 TTL 重建；文档说明；关键场景可调大连续窗口 |
| AR4 | 指纹会话在 NAT 下误封 | 误伤同出口用户 | 默认短 TTL（15 分钟）；优先显式 `X-Session-Id`；页面标注「指纹会话」 |
| AR5 | 正则 ReDoS | 请求阻塞 | `regex` 超时 100ms；表达式长度上限；导入期编译校验 |
| AR6 | 额度并发超发 | 少量超限调用 | Redis 原子计数；容忍 1 个请求；页面与文档说明 |
| AR7 | 出向阻断已产生成本 | 账单与预期不符 | 明细标注 `dlp_blocked` + 方向；成本照计；口径写入页面脚注 |
| AR8 | 配置双通道不一致 | 行为与预期不符 | 优先级固定；启动比对并提示；变更全留痕 |
| AR9 | 单管理员凭据泄露 | 全系统失守 | 强密码 + 锁定 + 会话超时 + 操作审计；部署侧限制管理端口来源 |
| AR10 | 离线包体积大、交付慢 | 部署体验 | 镜像分层复用；`docker save` 压缩；MANIFEST 校验；提供分卷选项 |

---

## 18. 开发输入（里程碑与验收映射）

### 18.1 里程碑

| 阶段 | 内容 | 完成标志 |
| --- | --- | --- |
| M0 骨架 | 仓库结构、CI、迁移、Compose、健康检查、配置加载、日志/指标 | `deploy.sh install` 可起空壳，自检通过 |
| M1 组织与私钥 | 部门/人员、私钥发放/续期/回收、LiteLLM 双写、接入指引 | A-1、A-2 通过 |
| M2 数据面管线 | 鉴权、名单、会话、额度、限流、转发、错误码 | 手工 curl 全部错误码正确 |
| M3 DLP 规则 | 导入/校验/草稿/启用/回滚、入向与出向阻断/告警、试跑 | B-1～B-4 通过 |
| M4 行为引擎 | 指标、滑动窗口、连续窗口、多场景冲突、封禁联动 | C-1、C-2、E-1 通过 |
| M5 事件与名单 | 告警中心、处置、封禁 Tab、黑白名单、冲突提示 | D-1～D-3、E-2、F-2 通过 |
| M6 记录与配置 | 明细、复算、操作记录、模型与价目、系统与通知 | F-1、J-1～J-4 通过 |
| M7 打包 | 离线包、一键部署、自检、升级回滚、备份、部署手册 | G-1、G-2 通过 |

### 18.2 交付前必须自证的契约

1. 12 页所有按钮均有接口，无 mock 残留。
2. 任一 403/429 响应体字段与 7.3 一致，且 `X-Request-Id`/`X-Event-Id` 可回查。
3. 任选 20 条明细复算误差为 0；估算行有 `estimated=true`。
4. 规则草稿未启用时不影响请求；启用后立即生效；回滚后恢复。
5. 行为统计包含被规则阻断的请求（构造用例验证）。
6. 重启容器后：封禁仍有效、额度不丢、生效规则版本不变。
7. 断外网（除上游）可完成部署、登录、导入规则、发起调用。

---

## 19. 待确认事项

| 编号 | 事项 | 建议默认 | 影响 |
| --- | --- | --- | --- |
| A-1 | 行为规则导入后场景是否默认停用 | **默认停用**，需显式启用（与内容规则草稿态一致） | 8.7、P6 交互、C-1 |
| A-2 | 流式请求本期跳过出向内容检测 | **跳过并在响应头与明细中明示**（需求已将流式检测列入后续） | 2.3、8.5、二期边界 |
| A-3 | 指纹会话的默认封禁时长 | 15 分钟（显式会话 30 分钟） | 10.1、R3 |
| A-4 | 部门总额是否含子部门汇总 | **含**（按 `path` 前缀汇总） | 11.1、P3 展示 |
| A-5 | 出向阻断是否计入受管成本 | **计入**（上游已产生用量，原型明细口径一致） | 1.5、F-1 |

> 以上不阻塞开发：按建议默认实现，评审时如改动，仅影响标注的章节与页面文案。

---

## 附录 A 建议目录结构

```
001-LiteLLM-Token/
├── requirements/                     # 需求（已有）
├── prototype/                        # 原型与页面清单（已有）
├── architecture/                     # 本目录
│   ├── 001-LiteLLM-Token_架构说明_v0.1.md
│   └── 001-LiteLLM-Token_架构决策记录_v0.1.md
├── app/                              # 源码（全栈工程师）
│   ├── pyproject.toml
│   ├── uv.lock
│   ├── src/gov/
│   │   ├── common/                   # 配置、DB、Redis、错误、日志、指标、加解密、账期
│   │   ├── models/                   # SQLAlchemy 模型
│   │   ├── dlp/
│   │   │   ├── parser.py             # Markdown → 结构化
│   │   │   ├── compiler.py           # 正则/AC 编译与缓存
│   │   │   ├── matcher.py            # 入向/出向扫描
│   │   │   ├── mask.py               # 片段脱敏
│   │   │   └── behavior/             # 指标、窗口、连续判定
│   │   ├── governance/               # 管线各阶段（auth/lists/session/quota/ratelimit）
│   │   ├── gateway/                  # 数据面进程（app.py、middleware、upstream、errors）
│   │   ├── admin/                    # 控制面进程（app.py、api/、services/、auth）
│   │   ├── integrations/             # litellm_client、notify、export
│   │   ├── worker/                   # 任务与调度
│   │   └── migrations/               # Alembic
│   ├── web/                          # Vue 3 + TS + Vite
│   │   ├── src/{pages,components,stores,api,styles}
│   │   └── package.json
│   ├── tests/                        # 单元、契约、端到端
│   └── deploy/
│       ├── compose.yaml
│       ├── Dockerfile.admin
│       ├── Dockerfile.gateway
│       ├── .env.example
│       ├── config/config.yaml
│       ├── rules/                    # 默认规则包（草稿态导入）
│       ├── prices/                   # 内置价目表 v1
│       └── scripts/                  # init.sh / selfcheck.sh / backup.sh / restore.sh
├── qa/                               # 验收用例与报告
└── release/                          # 离线包构建产物与部署手册
```

**约束**：
- `app/` 内不出现项目代号前缀文件名，按语言惯例组织；对外文档仍按团队命名规范。
- 生成的 `config/litellm.generated.yaml`、`reports/`、`data/`、`logs/` 不提交仓库（`.gitignore`）。
- `app/deploy` 是唯一部署入口；`release/` 只存打包产物与手册，不存源码副本。

---

## 附录 B 错误码总表

| 场景 | HTTP | `code` | 事件 | 计费 | 计入受管调用 |
| --- | --- | --- | --- | --- | --- |
| 私钥不存在/停用/回收/过期 | 401 | `invalid_key` | 否 | 否 | 否 |
| 模型不在私钥范围 | 403 | `model_not_allowed` | 否 | 否 | 是 |
| 命中黑名单 | 403 | `blocklisted` | 是（名单） | 否 | 是 |
| 会话封禁 | 403 | `session_banned` | 否（已有事件） | 否 | 是 |
| 规则阻断（入向） | 403 | `dlp_blocked` | 是（规则） | 否 | 是 |
| 规则阻断（出向） | 403 | `dlp_blocked` | 是（规则） | **是** | 是 |
| 行为阻断 | 403 | `behavior_blocked` | 是（行为） | 否 | 是 |
| 私钥配额耗尽 | 429 | `quota_key` | 否（进超额记录） | 否 | 是 |
| 部门总额耗尽 | 429 | `quota_dept` | 否（进超额记录） | 否 | 是 |
| 限流超限 | 429 | `rate_limited` | 否 | 否 | 是 |
| 请求体过大 | 413 | `payload_too_large` | 否 | 否 | 否 |
| 上游失败/超时 | 502/504 | `upstream_error` | 是（系统，可选） | 否 | 是 |
| 内部异常 | 500 | `internal_error` | 是（系统） | 否 | 是 |
| 管理面会话失效 | 401 | `unauthenticated` | 否 | — | — |
| 管理面并发冲突 | 409 | `conflict` | 否 | — | — |
| 重复导入 | 409 | `duplicate_import` | 否 | — | — |

---

## 附录 C 变更记录

| 版本 | 日期 | 变更 | 原因 |
| --- | --- | --- | --- |
| v0.1 | 2026-12-29 | 首版：确定「自研治理网关 + 内置 LiteLLM」双进程架构、Postgres+Redis 存储、离线 Compose 交付、DLP 双引擎与两级额度实现、接口契约与数据模型 | 需求 v1.2 + 功能配置评审 v0.1 + 原型 v1.2 完成后进入架构设计 |
