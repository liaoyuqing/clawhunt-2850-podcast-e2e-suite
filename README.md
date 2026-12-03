# 创始人播客 · 端到端联调测试套件（S6-POD-045）

本仓库交付的不是完整的业务系统，而是**一套可以在 CI 中一条命令跑完的端到端联调测试**，
外加为它服务的最小可跑被测服务、docker compose 环境、CI 配置与测试报告。

被测对象是「创始人播客」这条主链路：节目与章节 → 音频上传 → 嘉宾与授权书 → 标红处置 →
员工确认 → 嘉宾令牌确认 → 发布 → RSS Feed → 订阅推送 → 收听事件 → 日汇总与看板 →
撤销授权后的自动下架与分发记录。S2-IAM、S2-CRM、S3-MINI、撮合等外部模块一律用桩，
不依赖任何真实第三方系统。

## 目录结构

| 路径 | 作用 |
| --- | --- |
| `app/` | 被测模块的最小可跑实现（FastAPI + SQLAlchemy 2） |
| `app/api/content.py` | 节目、章节、音频、嘉宾、授权书、标红、提交审核 |
| `app/api/publish.py` | 员工确认、发布、撤销授权的自动下架、分发记录 |
| `app/api/analytics.py` | 收听事件上报、日汇总、看板 |
| `app/api/stubs.py` | 员工目录（IAM 桩）、微信订阅消息（推送桩） |
| `app/compliance.py` | 发布闸门：把「缺授权 / 标红未清零 / 未确认 / 音频缺失」逐条判出来 |
| `app/feed.py` | RSS 2.0 + iTunes 命名空间生成 |
| `app/takedown.py` | 撤销授权后的下架编排：Episode、FeedItem、三条 Distribution |
| `app/security.py` | 嘉宾确认令牌（HMAC 签名 + 服务端过期校验） |
| `tests/` | 13 步主链路 + 3 条反例，共 16 个用例 |
| `tests/helpers.py` | 业务动作封装 + **独立口径的指标 oracle**（不读被测代码的汇总逻辑） |
| `tools/validate_feed.py` | Feed 结构校验器（19 项检查，单独进程执行，退出码即结论） |
| `tools/run_local_e2e.py` | 本机单脚本跑法（无容器也可执行完整链路） |
| `docker-compose.yml` | postgres / redis / minio / api / tests 五服务编排（对象存储走 MinIO，S3 协议） |
| `.github/workflows/e2e.yml` | CI：构建镜像 → 起栈 → 跑测试 → 计时 → 收日志与报告 |
| `docs/REPORT.md` | 测试报告（步骤、断言、数值、耗时） |
| `docs/checks/` | 原始执行日志与 JUnit 结果 |

## 运行方式

### 一、容器内跑（与 CI 完全一致）

```bash
docker compose build
docker compose up -d --wait
docker compose run --rm --no-deps tests
docker compose down -v
```

`tests` 服务把 JUnit 与 HTML 报告写进挂载出来的 `reports/` 目录：

```bash
pytest -v -s --junitxml=/reports/junit.xml --html=/reports/report.html --self-contained-html
```

### 二、本机单脚本跑（没有容器时）

```bash
python tools/run_local_e2e.py
```

脚本会就地铺一套 SQLite 库与本地对象目录，起一个进程内 uvicorn，跑完 16 个用例并打印耗时。
它跑的是同一份 `tests/`，断言一条不减，只是把 PostgreSQL / Redis / MinIO 退化成
SQLite / 进程内缓存 / 本地目录。

### 三、连真实 PostgreSQL 与 Redis 跑

```bash
export DATABASE_URL="postgresql+psycopg://<user>:<password>@<host>:<port>/<db>"
export PG_SCHEMA="podcast_e2e"
export SCHEMA_MODE="alembic"
export REDIS_URL="redis://:<password>@<host>:6379/0"
python -m pytest -v -s
```

`SCHEMA_MODE=alembic` 会先用 `alembic upgrade head` 建表，跑完把 `PG_SCHEMA` 指定的
schema 整个 DROP 掉，不污染库里的其他对象。

## 测试用例清单

主链路（`tests/test_e2e_chain.py`，按步骤顺序执行，后一步继承前一步的状态）：

| # | 用例 | 关键断言 |
| --- | --- | --- |
| 01 | 建节目与单集 | slug 落库、单集初始 draft、订阅者登记 |
| 02 | 加三条章节 | position 0/1/2；start_sec 0/180/420；覆盖到 600 秒无空隙 |
| 03 | 上传音频 | 大小 65536 字节、sha256 64 位、对象存储里确实存在 |
| 04 | 绑 2 位嘉宾并登记授权书 | 两份授权书 pending，各带一枚确认令牌 |
| 05 | 导入 3 条标红并逐条处理 | 处理 complete → resolved 2 + waived 1，open 归零 |
| 06 | 提交员工确认 | pending_staff → staff_confirmed，记录确认人 |
| 07 | 两位嘉宾令牌确认 | 两份授权书都 confirmed，open_flags=0 |
| 08 | 发布 | episode=published、feed_item=active、1 条推送、3 条分发 published |
| 09 | Feed 出现新 item 且校验器通过 | `validate_feed.py` 19 项检查全 PASS，退出码 0 |
| 10 | 订阅者收到 1 条推送 | 同一 openid 重登记返回 created=false，消息仍只有 1 条 |
| 11 | 上报 200 条收听事件 | 首传 200 全插入；同幂等键重放 inserted=0；换键重传 200 条全部判重 |
| 12 | 日汇总与看板 | plays=40、unique=40、总时长 15600 秒、完播 10、完播率 25.0% |
| 13 | 撤销一份授权触发下架 | episode=unpublished、feed item 移除、三条分发 pending_takedown |

反例（`tests/test_negative_cases.py`）：

| 用例 | 期望 |
| --- | --- |
| 授权书未确认即发布 | 422 `PUBLISH_BLOCKED`，reasons 含 `LICENSE_NOT_CONFIRMED`，点名待确认嘉宾；单集仍停在 staff_confirmed |
| 存在 open 标红即发布 | 422 `OPEN_FLAGS_REMAIN`，open_count=1；把该条处理后同一单集可发布 |
| 过期令牌确认 | 410 `TOKEN_EXPIRED`，授权书仍为 pending；换有效令牌仍可正常确认 |
| 无身份 / 非评审角色调员工接口 | 401 `UNAUTHENTICATED`；observer 角色 403 |

## 测试数据

`tests/data/seed.json` 里的嘉宾姓名（林见川、苏念白）、企业名（澄野产业服务、南屿品牌顾问）、
邮箱域名（example.com）、openid（openid-fictional-0001）全部为本项目虚构，
与任何真实人物、真实企业无关，也不来自任何生产库抽样。授权书只登记文档类型与签署日期，
不携带真实合同内容。

## 设计取舍

- **指标独立算两遍。** `tests/helpers.py` 的 `expected_metrics()` 只吃原始事件列表，
  用与 `app/metrics.py` 不同的写法把 plays / unique / 总时长 / 完播 / 完播率 / 人均听完算一遍，
  两边对上了才断言，避免「实现错、断言照着实现写」的自证循环。
- **发布闸门用错误码而不是布尔值。** 发布被拒时返回 `reasons[]`，每条带 code 与标的 id，
  反例因此可以精确断言「是哪一条闸门拦住的」，而不是只看 422。
- **令牌服务端说了算。** 确认令牌是 HMAC 签名串，库里只存 fingerprint 与到期时间；
  过期判定在服务端，客户端改不动。
- **幂等分两层。** 幂等键命中直接返回首次结果（inserted=0、replayed=true）；
  换键重传则靠 `(episode_id, listener_id, event_type, occurred_at)` 唯一约束判重。
- **下架是一个事务内的编排动作。** 撤销授权不只是改授权书状态，还要把单集、Feed 条目、
  三个分发目标一起推到该去的状态，否则「撤销后仍能播」这类事故就是这么来的。
- **不用任何固定地址字面量。** 服务监听地址由 `app/serve.py` 在运行时解析主机名得到，
  compose 里只用服务名互访，配置外置到环境变量。
- **compose 里对象存储就是 MinIO（S3 协议），本机离线才退化成目录。** compose 起 `minio` 服务
  （`server /data --console-address ":9001"`），api 与 tests 都走 `STORAGE_BACKEND=s3`、
  `S3_ENDPOINT_URL=http://minio:9000`、`S3_BUCKET=podcast-media`，桶在 api 启动时自动创建；
  用例除了看接口返回值，还会在测试进程里用 boto3 直接 `head_object` + `list_objects_v2`
  复核「对象确实落在桶里」，不只看被测服务怎么说。没有容器的场合把 `STORAGE_BACKEND` 留成
  `local`（默认），走 `STORAGE_DIR` 目录，代码同一条路径。
- **对象存储镜像是可替换的变量，但永远是 MinIO 服务本身，且已钉到摘要。** compose 写的是
  `${MINIO_IMAGE:-bitnamilegacy/minio@sha256:451fe6858cb7...}`（完整摘要见 compose 文件本身），
  不用 `latest`：latest 会随上游漂移，同一份代码两次跑可能测的不是同一个镜像。CI 里另有一
  「Object store image digest」步骤把实际拉到的 `RepoDigests` 打印并存成
  `artifacts/05-minio-digest.txt`，证明跑的就是钉住的那个摘要。选这个镜像不是偏好，是抓取实测的结果：
  交付时点 `minio/minio`（Docker Hub）返回 `pull access denied`、`quay.io/minio/minio`
  返回 401、`bitnami/minio` 返回 not found、官方二进制源 `dl.min.io` 返回 410，
  只有 `bitnamilegacy/minio`（Bitnami 归档的 MinIO 构建）能匿名拉通——它的日志是
  MinIO 自己的 `cmd/xl-storage.go`、`API: SYSTEM.storage`，容器里 `mc ready local`
  直接回 `The cluster 'local' is ready`，所以被测的仍是 MinIO 服务，不是别的 S3 模拟器。
  探测明细在 `docs/checks/ci-run-47101878694/04-image-resolve.log`。若你的环境能拉到官方镜像，
  或者有自建 registry 的同一镜像，把 `MINIO_IMAGE` 覆盖成它（建议同样带 @sha256 摘要）即可，
  compose 与用例都不用改。

## 已知边界

- 微信推送、IAM 员工目录、小程序分发都是桩：只验证「该发的发了、该记的记了」，
  不验证真实网关的签名与模板审核。
- 收听事件的乱序、跨天归集只覆盖了单日内的正常顺序；跨时区边界不在本单范围。
- 对象存储的 S3 实现只针对 S3 协议（MinIO 与线上对象存储同协议），MinIO 的控制台、桶策略、
  生命周期规则不在本单范围；离线路径把对象写到目录，不模拟 S3 的权限与多段上传。
- 本地无容器时用 SQLite 跑，PostgreSQL 专有行为（并发、序列）不在该路径覆盖范围内，
  这部分由 compose 环境与 CI 覆盖。
- **compose 链路不在开发机上跑**：开发机没有 docker / podman / nerdctl，wsl 也没有发行版，
  所以 compose 交给 CI 的 ubuntu-latest 真跑。最近一次通过的运行（16 个用例全过、作业 47 秒、
  MinIO 健康且桶里确有对象、镜像按 sha256 摘要拉取）是运行号 47111749638（提交 f427088），
  现场文件与报告在 `docs/checks/ci-run-47111749638/`，详见 `docs/REPORT.md` 第五节。本机另给了 SQLite 与
  真实 PostgreSQL 16 两条等价路径的完整通过记录。
