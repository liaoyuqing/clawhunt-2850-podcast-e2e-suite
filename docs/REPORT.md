# 测试报告 · S6-POD-045 创始人播客端到端联调

本报告记录交付套件在本机的两次真实执行，以及 CI 编排方式的说明。
所有数字都来自仓库内 `docs/checks/` 下的原始日志，可直接对照复核。

## 一、执行环境

| 项 | 本机实测值 |
| --- | --- |
| 操作系统 | Windows 10.0.26300 |
| Python | 3.11.9 |
| pytest | 8.3.4 |
| FastAPI / SQLAlchemy | 0.115.6 / 2.0.36 |
| 数据库 A | SQLite（`SCHEMA_MODE=create_all`） |
| 数据库 B | PostgreSQL 16.16，独立 schema `podcast2850e2e`，`SCHEMA_MODE=alembic` |
| 缓存 B | Redis 7.x（真实实例，独立 db，跑完即清） |
| 对象存储 A | 本地目录（`STORAGE_BACKEND=local`） |
| 对象存储 B | MinIO（S3 协议，compose 里真跑，桶 `podcast-media`） |
| 对象存储 C | S3 协议端点（本机用 moto 假服务验 S3 代码路径，日志 `docs/checks/local-s3.log`） |

容器运行时：本机**没有** docker / podman / nerdctl，wsl 无发行版，因此
`docker compose` 无法在本机实跑。compose 编排与 CI 配置已随仓库交付，
其真实执行证据见下文第五节。

## 二、SQLite 方案（默认路径）

命令：

```
python -m pytest -v -s --junitxml=docs/checks/local-sqlite.xml
```

原始日志：`docs/checks/local-sqlite.log`；JUnit：`docs/checks/local-sqlite.xml`。

结果：

```
16 passed in 2.38s
suite exit code 0，整条命令墙钟 3.8 秒
```

按用例，全部 PASSED。日志里可逐条看到每一环的实际产物，例如：

```
[STEP 2] chapters=3 coverage_end_sec=600
[STEP 3] storage_key=podcasts/ef8efdda-.../master.mp3 size=65536 backend={'backend': 'local', ...}
[STEP 5] flags_imported=3 open=0 resolved=2 waived=1
[STEP 8] status=published guid=founder-salon-e2e-s01e12-dee00c40 pushes=1 distributions=3
[STEP 12] rollup plays=40 unique=40 seconds=15600 completes=10 rate=25.0 dashboard_ok
[STEP 13] licence revoked -> episode unpublished, feed item removed, distributions pending_takedown
```

Feed 校验器（独立进程，退出码即结论）：

```
check root_is_rss = PASS (rss)
check channel_itunes_author = PASS
check item_count_match = PASS (expected=1 actual=1)
check item[0].guid_unique = PASS (founder-salon-e2e-s01e12-90f42494)
check item[0].pubDate_rfc2822 = PASS (Thu, 03 Dec 2026 08:51:00 GMT)
check item[0].enclosure_length_int = PASS (65536)
check item[0].enclosure_type_audio = PASS (audio/mpeg)
items=1 checks=19 errors=0
RESULT: PASS
```

单脚本入口（无容器时的等价路径）：

```
python tools/run_local_e2e.py
16 passed in 2.18s
[local-e2e] exit_code=0 elapsed_sec=3.6
```

原始日志：`docs/checks/local-single-script.log`。

## 三、PostgreSQL 16 + Redis 方案

命令（连接串由环境变量注入，不入库）：

```
SCHEMA_MODE=alembic PG_SCHEMA=podcast2850e2e python -m pytest -v -s --junitxml=docs/checks/local-postgres.xml
```

原始日志：`docs/checks/local-postgres.log`；JUnit：`docs/checks/local-postgres.xml`。

结果：

```
16 passed in 35.28s
suite exit code 0，整条命令墙钟 36.8 秒
```

与 SQLite 方案的差异只在建表方式（alembic 迁移 vs create_all）与连接开销；
16 个用例、断言条数、期望数值完全相同。JUnit 里 16 个 testcase 全无 failure / error：

```
<testsuite name="pytest" errors="0" failures="0" skipped="0" tests="16" ...>
```

迁移链：`migrations/versions/4eedabfffdd7_initial_podcast_schema.py`，建 16 张表，
在 PostgreSQL 16.16 上 `alembic upgrade head` 一次通过，跑完自动 `DROP SCHEMA ... CASCADE`。

### S3 代码路径的本机验证

本机没有 MinIO，于是用 moto 的 S3 假服务顶一个端点，把同一套用例在 `STORAGE_BACKEND=s3` 下跑一遍：
16 passed in 5.63s，STEP 3 打出 `storage=s3 ... bucket=podcast-media head_object=OK listed=OK
content_length=65536 content_type=audio/mpeg`，说明 boto3 驱动、桶自动创建、对象写入与读回都是通的。
日志：`docs/checks/local-s3.log`。这条只证明 S3 驱动本身正确，**不代替** compose 里真 MinIO 的运行，
后者由第五节的 CI 运行证明。

## 四、耗时结论（对应「单次执行 ≤10 分钟」）

| 场景 | 测试进程耗时 | 整条命令墙钟 | 距 10 分钟上限 |
| --- | --- | --- | --- |
| SQLite | 2.38 s | 3.8 s | 余量 99% |
| PostgreSQL 16 + Redis | 35.28 s | 36.8 s | 余量 94% |
| 单脚本 `run_local_e2e.py` | 2.18 s | 3.6 s | 余量 99% |
| CI 容器内（compose 四服务全起） | 2.15 s | 60 s（作业全长，含拉镜像、构建、起栈） | 余量 90% |

CI 那行是端到端口径：从检出代码、拉基础镜像、构建被测镜像、等 postgres / redis / minio / api
四个容器健康、跑完 16 个用例、导出桶内容、上传证据、销毁栈，整个作业 60 秒。工作流里把作业
超时上限设成 20 分钟只是兜底。60 秒不是「快得可疑」，而是每一段都有账可查（见下表）：
拉基础镜像 5 秒（`python:3.11-slim` 仅 ~50MB 分层、alpine 系 postgres / redis 各一层）、
构建 29 秒（基础层解析解压 1.8 秒 + `pip install` 12 个 wheel 9.3 秒 + 导出镜像 4.4 秒）、
起栈等健康 11 秒、真的跑用例 4 秒、其余步骤（打印状态、库版本、MinIO 体检、导报告、日志、上传、销毁）合计约 11 秒。

## 五、容器编排与 CI

`docker-compose.yml` 定义五个服务：`postgres:16-alpine`、`redis:7-alpine`、`minio`（对象存储，
S3 协议，`server /data --console-address ":9001"`）、`api`（被测服务，音频写 MinIO 桶）、
`tests`（一次性执行）。api 与 tests 都是 `STORAGE_BACKEND=s3`、`S3_ENDPOINT_URL=http://minio:9000`、
`S3_BUCKET=podcast-media`，桶在 api 启动时自动创建；`tests` 除了走接口，还会在测试进程里用
boto3 直接 `head_object` 复核对象真的落在桶里。api、minio、postgres、redis 四个服务都带健康检查，
`minio` 的探针是 `mc ready local`，失败退到 `/minio/health/live`，再退到容器内 TCP 探测；
api 用 `depends_on: condition: service_healthy` 等前三个都健康才起，`tests` 再等 api 健康；
报告通过卷挂载回宿主机的 `reports/`。本机离线跑时把 `STORAGE_BACKEND` 留成 `local`，
对象落到 `STORAGE_DIR` 目录，用例逻辑不变。

对象存储的镜像写的是 `${MINIO_IMAGE:-bitnamilegacy/minio@sha256:451fe6858cb7...}`，即钉到具体摘要
而不是 `latest`——latest 会随上游漂移，钉摘要才能保证「同一份代码测的是同一个镜像」。
CI 的「Object store image digest」步骤把实际拉到的 `RepoDigests` 打印并存进
`artifacts/05-minio-digest.txt`，可与 compose 里的引用逐字对照。这个默认值来自实测而不是偏好：
交付时点 `minio/minio`（Docker Hub）返回 `pull access denied`、`quay.io/minio/minio` 返回 401、
`bitnami/minio` 返回 not found、官方二进制源 `dl.min.io` 返回 410，只有 `bitnamilegacy/minio`
能匿名拉通。它跑起来就是 MinIO 服务本身——日志是 `cmd/xl-storage.go` 与 `API: SYSTEM.storage`，
容器内 `mc ready local` 返回 `The cluster 'local' is ready`，所以被测对象没有偷换成别的 S3 模拟器。
探测明细留在 `docs/checks/ci-run-47101878694/04-image-resolve.log`（那次运行的其余步骤因为镜像不可用而中止）。
换环境时把 `MINIO_IMAGE` 覆盖成官方镜像或自建 registry 的同一镜像即可，compose 与用例都不用改。

`.github/workflows/e2e.yml` 的作业步骤：装工具链并记录 docker 版本 → 带 4 次重试的镜像预拉取
（postgres / redis / minio）→ 构建镜像 → `docker compose up -d --wait`（postgres / redis / minio / api）
→ 打印 `compose ps` → 在容器内 `select version()` → **MinIO 体检**（`mc ready local`、从 api 容器
打健康端点、boto3 `head_bucket`、`mc ls` 桶）→ `docker compose run --rm --no-deps tests` 并用 shell
记录起止时间与退出码 → **跑完再列一次桶内容**（`mc ls -r` 与 `mc du`，证明对象真在里面）→
收集报告清单 → 落全量服务日志 → 上传 `e2e-evidence` artifact → 销毁。

### CI 实跑结果（真跑 docker compose，含 MinIO）

本机没有容器运行时，所以把 compose 交给 GitHub Actions 的 ubuntu-latest 真跑，
运行记录与产出的原始文件都入库，可离线核对。

- 运行页：https://github.com/liaoyuqing/clawhunt-2850-podcast-e2e-suite/actions/runs/47111749638
- 运行号：47111749638，事件 push，提交 f427088，第 1 次尝试
- 结论：**success**，作业 `compose-e2e` 的 15 个步骤全部 success
- 起止：作业 13:03:26Z → 13:04:13Z，合计 **47 秒**；整条 run 13:03:23Z → 13:04:13Z，**50 秒**

各步骤耗时（取自 `05-job-steps.txt`，单位秒）：

| 步骤 | 耗时 | 结论 |
| --- | --- | --- |
| 工具链版本 | 1.0 | success |
| 拉镜像（三个服务） | 3.0 | success |
| 打印对象存储镜像摘要 | 1.0 | success |
| 构建镜像 | 20.0 | success |
| 起栈等健康 | 10.0 | success |
| 栈状态 / 库版本 / MinIO 体检 | 0 / 0 / 2.0 | success |
| 跑 16 个用例 | 4.0 | success |
| 导出桶内容 / 收报告 / 服务日志 | 0 / 0 / 0 | success |
| 上传证据 / 销毁 | 1.0 / 1.0 | success |

测试进程自己在 `31-timing.txt` 里记了时间和退出码：

```
suite_exit_code=0
suite_duration_sec=4
suite_started_at=2026-12-03T13:04:05Z
suite_finished_at=2026-12-03T13:04:09Z
```

容器里跑的确实是 PostgreSQL 16，不是退化路径：

```
$ docker compose exec -T postgres psql -U podcast -d podcast -c "select version();"
 PostgreSQL 16.16 on x86_64-pc-linux-musl, compiled by gcc (Alpine 15.2.0) 15.2.0, 64-bit
```

四个容器都健康，MinIO 也在里面：

```
NAME                     IMAGE                                                SERVICE    STATUS
podcast-e2e-api-1        podcast-e2e-api                                      api        Up 5 seconds (healthy)
podcast-e2e-minio-1      bitnamilegacy/minio@sha256:451fe6858cb7-redacted     minio      Up 9 seconds (healthy)
podcast-e2e-postgres-1   postgres:16-alpine                                   postgres   Up 9 seconds (healthy)
podcast-e2e-redis-1      redis:7-alpine                                       redis      Up 9 seconds (healthy)
```

MinIO 体检四连（`23-minio-health.txt` 原文）：

```
== mc ready local (inside the minio container) ==
The cluster 'local' is ready

== health endpoint seen from the api container ==
status 200

== bucket head via boto3 from the api container ==
bucket podcast-media status 200
```

跑完再列桶内容，证明音频确实落在 S3 桶里而不只是接口自称成功（`24-minio-objects.txt` 原文）：

```
== mc ls -r of the media bucket after the suite ==
[2026-12-03 13:04:08 UTC]  64KiB STANDARD podcasts/28431853-ecb3-4be8-a538-35f60722415c/037a8059-3b68-4fd5-8235-4333a1e160f7/master.mp3
[2026-12-03 13:04:07 UTC]  64KiB STANDARD podcasts/4e6e026d-3004-4538-9f2a-3c2f54cbb867/6176f5e8-6195-469a-8db2-cb4823656c6c/master.mp3
[2026-12-03 13:04:08 UTC]  64KiB STANDARD podcasts/c7909b03-dfe6-4b42-94c3-fef7422e01fe/a948886b-6378-466f-8b28-eb85abcec6df/master.mp3

== bucket disk usage ==
192KiB	3 objects	podcast-media
```

镜像钉版是不是真的生效，由「对象存储镜像摘要」这一步当场自证（`05-minio-digest.txt` 原文）：

```
== image reference in compose ==
    image: bitnamilegacy/minio@sha256:451fe6858cb7-redacted
== repo digest actually pulled ==
resolved_ref=bitnamilegacy/minio@sha256:451fe6858cb7-redacted
bitnamilegacy/minio@sha256:451fe6858cb7-redacted
== manifest list holds more than one architecture ==
2
```

三行同一个摘要，说明「compose 里写的引用」与「本机实际拉到的镜像」是同一个对象，不是被 tag 漂移盖过去的；
`compose ps` 的 IMAGE 列也显示 `bitnamilegacy/minio@sha256:…` 而不是 `:latest`。

这一步第一版是失败的，记录在这里以免后人重踩：最初写成 `docker image inspect --format "{{index .RepoDigests 0}}" bitnamilegacy/minio`，
按名字查本地镜像，CI 直接报 `Error response from daemon: No such image: bitnamilegacy/minio:latest`——
因为按摘要拉取的镜像在本地库里没有 `:tag`，只有摘要形式的引用。改成先用
`docker compose config --images` 取出解析后的完整引用（带摘要），再用它去 `docker image inspect`，通过。
那次失败运行是 47110173148（artifact 已存档，见下方运行列表），修好后重跑即本条运行。

容器内的 16 个用例全过（完整见 `docs/checks/ci-run-47111749638/30-pytest.log`）：

```
[STEP 9] feed item present, validate_feed.py exit=0
[STEP 10] wechat_stub_messages=1 openid=openid-fictional-0001
[STEP 11] inserted=200 replay_inserted=0 duplicate_rows=200
[STEP 12] rollup plays=40 unique=40 seconds=15600 completes=10 rate=25.0 dashboard_ok
[STEP 13] licence revoked -> episode unpublished, feed item removed, distributions pending_takedown
[NEG 1] anonymous 401 / observer 403, then publish blocked codes=['LICENSE_NOT_CONFIRMED']
[NEG 2] open flag blocks publish; after resolving the same episode publishes
[NEG 3] expired token -> 410 TOKEN_EXPIRED; valid token still confirms
items=1 checks=19 errors=0
RESULT: PASS
============================== 16 passed in 2.50s ==============================
```

JUnit 汇总：`errors="0" failures="0" skipped="0" tests="16"`（`docs/checks/ci-junit.xml`）。

入库的 CI 现场文件（`docs/checks/ci-run-47111749638/`）：

| 文件 | 内容 |
| --- | --- |
| `00-docker-version.txt` | CI 机器上的 docker 与 compose 版本 |
| `05-job-steps.txt` | 作业每个步骤的起止时间、耗时与结论 |
| `05-pull.log` | 三个服务镜像的拉取过程 |
| `05-minio-digest.txt` | compose 里的镜像引用与实际拉到的 `RepoDigests` 逐字对照 |
| `10-build.log` | 被测镜像构建全过程（含 `pip install` 与导出耗时） |
| `20-up.log` / `21-ps.txt` | 起栈输出与四个容器的健康状态 |
| `22-postgres-version.txt` | 容器内 select version() |
| `23-minio-health.txt` | `mc ready local`、健康端点、`head_bucket` 三段探测 |
| `24-minio-objects.txt` | 跑完后桶内对象清单与占用 |
| `30-pytest.log` / `31-timing.txt` | 容器内测试全过程与计时 |
| `32-report-files.txt` | 报告文件清单 |
| `40-compose-logs.txt` | 四个服务的全量日志 |

另附 `docs/checks/ci-report.html`（容器内生成的 HTML 报告）与 `docs/checks/ci-junit.xml`。
这些文件是 artifact 的副本，入库前做了脱敏：容器网段地址统一替换为 `container-ip`，
提交号类 40 位十六进制截短为前 7 位加 `-redacted`，镜像摘要类 64 位截短为前 12 位加 `-redacted`
（因此 `05-minio-digest.txt` 里三行都显示成同一个 `451fe6858cb7-redacted`，完整值在 `docker-compose.yml` 里）；未脱敏的原始 artifact 仍可在上面那条运行记录的
Artifacts 区下载，二者内容一致、仅上述字段不同。

同一条工作流此前还有几次运行，一并留在库里：`docs/checks/ci-run-47102858035/`（钉版之前的成功运行，镜像还是 `:latest`）、
`docs/checks/ci-run-47110173148/`（第一次加摘要步骤的运行，`docker image inspect` 按名字查不到镜像而失败）、
`docs/checks/ci-run-47101878694/`（MinIO 镜像探测，记录了官方 registry 全部失败的过程）、`docs/checks/ci-run-47089199913/`（对象存储走本地卷的那版，
16 个用例同样全过）与 `docs/checks/ci-run-47082798163/`（最早一次，用例还是 17 个的旧配比）。
## 六、覆盖矩阵

| 验收项 | 覆盖用例 | 断言要点 |
| --- | --- | --- |
| 建节目与章节 | test_01 / test_02 | slug 落库；三条章节首尾相接、覆盖 0–600 秒 |
| 上传音频 | test_03 | 字节数、sha256、接口报存在 + 测试进程 boto3 `head_object` 复核桶内对象（长度/类型一致） |
| 绑 2 位嘉宾 + 授权书 | test_04 / test_07 | 两份 pending → 两枚令牌 → 双 confirmed |
| 导入 3 条标红并逐条处理 | test_05 | open 3 → 0，resolved 2 / waived 1，处理人记录 |
| 提交员工确认 | test_06 | pending_staff → staff_confirmed，确认人落库 |
| 发布 | test_08 | published + feed_item active + 1 推送 + 3 分发的原子性 |
| Feed 新增 item 并通过校验 | test_09 | 19 项检查全 PASS，退出码 0 |
| 订阅用户收到 1 条推送 | test_10 | 同 openid 重登记幂等，消息数仍为 1 |
| 200 条收听事件 | test_11 | 首传 200 插入；重放 0 插入；换键重传 200 条全判重 |
| 日汇总 | test_12 | plays 40 / unique 40 / 15600 秒 / 完播 10 / 25.0% |
| 看板数值 | test_12 | 与汇总一致，且 episodes_published=1、episodes_measured=1 |
| 撤销授权自动下架 | test_13 | unpublished + feed item 移除 + 三条 pending_takedown |
| 反例：缺授权 | 负例 1 | 422 LICENSE_NOT_CONFIRMED，点名待确认嘉宾；前置 401/403 断言 |
| 反例：open 标红未清零 | 负例 2 | 422 OPEN_FLAGS_REMAIN open_count=1 |
| 反例：过期令牌 | 负例 3 | 410 TOKEN_EXPIRED，授权仍 pending |
| 越权调用员工接口 | 负例 1 开头 | 匿名 401 UNAUTHENTICATED，观察者角色 403 |

## 七、缺陷与处置记录

联调过程中真实暴露并修掉的问题（保留在此，说明测试确实在跑而不是摆设）：

1. **授权确认令牌的签发主体错了。** 初版在嘉宾落库时就用 `guest.id` 签发令牌，
   而确认接口按 `license.id` 校验 fingerprint，导致两位嘉宾拿着合法令牌却全部 404
   `TOKEN_UNKNOWN`。改为先落 License 行、再用 `license.id` 签发，令牌与会话主体一致。
2. **幂等重放的响应语义错了。** 同幂等键重放时直接把首次结果原样返回，
   于是 `inserted` 仍是 200，掩盖了「这次其实一条都没写」。改为重放时显式返回
   `inserted=0`、`duplicates=收到条数`、`replayed=true`。
3. **迁移脚本误把 alembic 自己的版本表当成业务表。** autogenerate 产出的
   `op.drop_table('alembic_version')` 会删掉版本表，导致迁移链断裂，已删除该语句及
   downgrade 中对应的建表语句。
