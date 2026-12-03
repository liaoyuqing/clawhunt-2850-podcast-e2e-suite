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
| 对象存储 A/B | 本地目录（`STORAGE_BACKEND=local`） |

容器运行时：本机**没有** docker / podman / nerdctl，wsl 无发行版，因此
`docker compose` 无法在本机实跑。compose 编排与 CI 配置已随仓库交付，
其真实执行证据见下文第五节。

## 二、SQLite 方案（默认路径）

命令：

```
python -m pytest -v -s --junitxml=docs/checks/junit-sqlite.xml
```

原始日志：`docs/checks/local-sqlite.log`；JUnit：`docs/checks/junit-sqlite.xml`。

结果：

```
17 passed in 5.16s
suite exit code 0，整条命令墙钟 7.6 秒
```

按用例，全部 PASSED。日志里可逐条看到每一环的实际产物，例如：

```
[STEP 2] chapters=3 coverage_end_sec=600
[STEP 3] storage_key=podcasts/ef8efdda-.../master.mp3 size=65536 backend={'backend': 'local', ...}
[STEP 5] flags_imported=3 open=0 resolved=2 waived=1
[STEP 8] status=published guid=founder-salon-e2e-s01e12-90f42494 pushes=1 distributions=3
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
17 passed in 8.05s
[local-e2e] exit_code=0 elapsed_sec=11.6
```

原始日志：`docs/checks/local-single-script.log`。

## 三、PostgreSQL 16 + Redis 方案

命令（连接串由环境变量注入，不入库）：

```
SCHEMA_MODE=alembic PG_SCHEMA=podcast2850e2e python -m pytest -v -s --junitxml=docs/checks/junit-postgres.xml
```

原始日志：`docs/checks/local-postgres.log`；JUnit：`docs/checks/junit-postgres.xml`。

结果：

```
17 passed in 40.75s
suite exit code 0，整条命令墙钟 45.2 秒
```

与 SQLite 方案的差异只在建表方式（alembic 迁移 vs create_all）与连接开销；
17 个用例、断言条数、期望数值完全相同。JUnit 里 17 个 testcase 全无 failure / error：

```
<testsuite name="pytest" errors="0" failures="0" skipped="0" tests="17" ...>
```

迁移链：`migrations/versions/4eedabfffdd7_initial_podcast_schema.py`，建 16 张表，
在 PostgreSQL 16.16 上 `alembic upgrade head` 一次通过，跑完自动 `DROP SCHEMA ... CASCADE`。

## 四、耗时结论（对应「单次执行 ≤10 分钟」）

| 场景 | 测试进程耗时 | 整条命令墙钟 | 距 10 分钟上限 |
| --- | --- | --- | --- |
| SQLite | 5.16 s | 7.6 s | 余量 98% |
| PostgreSQL 16 + Redis | 40.75 s | 45.2 s | 余量 92% |
| 单脚本 `run_local_e2e.py` | 8.05 s | 11.6 s | 余量 98% |
| CI 容器内（compose） | 1.61 s | 53 s（作业全长，含构建与起栈） | 余量 91% |

CI 那行是端到端口径：从拉代码、构建镜像、等三个服务健康、跑完 17 个用例、上传证据、
销毁栈，整个作业 53 秒，同样在 10 分钟以内。工作流里的作业超时上限设成 20 分钟，
只是兜底，实测离上限还很远。

## 五、容器编排与 CI

`docker-compose.yml` 定义四个服务：`postgres:16-alpine`、`redis:7-alpine`、
`api`（被测服务，音频写本地卷）、`tests`（一次性执行）。
api 与 tests 都带健康检查，`tests` 用 `depends_on: condition: service_healthy` 等 api 起来，
报告通过卷挂载回宿主机的 `reports/`。

`.github/workflows/e2e.yml` 的作业步骤：装工具链并记录 docker 版本 → 构建镜像 →
`docker compose up -d --wait` → 打印 `compose ps` → 在容器内 `select version()` →
`docker compose run --rm --no-deps tests` 并用 shell 记录起止时间与退出码 →
收集报告清单 → 落全量服务日志 → 上传 `e2e-evidence` artifact → 销毁。

### CI 实跑结果（真跑 docker compose）

本机没有容器运行时，所以把 compose 交给 GitHub Actions 的 ubuntu-latest 真跑，
运行记录与产出的原始文件都入库，可离线核对。

- 运行页：https://github.com/liaoyuqing/clawhunt-2850-podcast-e2e-suite/actions/runs/47082798163
- 运行号：47082798163，事件 push，提交 241267e，第 1 次尝试
- 结论：**success**，作业 `compose-e2e` 12 个步骤全部 success
- 起止：作业 10:06:59Z → 10:07:52Z，合计 **53 秒**；整条 run 10:06:54Z → 10:07:53Z，**59 秒**

各步骤耗时（UTC）：

| 步骤 | 起 | 止 | 结论 |
| --- | --- | --- | --- |
| 工具链版本 | 10:07:06 | 10:07:11 | success |
| 构建镜像 | 10:07:11 | 10:07:30 | success |
| 起栈（等健康） | 10:07:30 | 10:07:43 | success |
| 栈状态 | 10:07:43 | 10:07:43 | success |
| 库版本 | 10:07:43 | 10:07:43 | success |
| 跑测试 | 10:07:43 | 10:07:46 | success |
| 收集报告 | 10:07:46 | 10:07:46 | success |
| 服务日志 | 10:07:46 | 10:07:46 | success |
| 上传证据 | 10:07:46 | 10:07:48 | success |
| 销毁 | 10:07:48 | 10:07:48 | success |

测试进程自己在 `artifacts/31-timing.txt` 里记了时间和退出码：

```
suite_exit_code=0
suite_duration_sec=3
suite_started_at=2026-12-03T10:07:43Z
suite_finished_at=2026-12-03T10:07:46Z
```

容器里跑的确实是 PostgreSQL 16，不是退化路径：

```
$ docker compose exec -T postgres psql -U podcast -d podcast -c "select version();"
 PostgreSQL 16.16 on x86_64-pc-linux-musl, compiled by gcc (Alpine 15.2.0) 15.2.0, 64-bit
```

栈起来三个服务，两个带健康检查，api 起来了 tests 才跑：

```
NAME                     IMAGE                SERVICE    STATUS
podcast-e2e-api-1        podcast-e2e-api      api        Up 5 seconds (healthy)
podcast-e2e-postgres-1   postgres:16-alpine   postgres   Up 9 seconds (healthy)
podcast-e2e-redis-1      redis:7-alpine       redis      Up 9 seconds (healthy)
```

容器内的 17 个用例全过，日志片段（完整见 `docs/checks/ci-run-47082798163/30-pytest.log`）：

```
collected 17 items
[STEP 8] status=published guid=founder-salon-e2e-s01e12-9025c57e pushes=1 distributions=3
[STEP 12] rollup plays=40 unique=40 seconds=15600 completes=10 rate=25.0 dashboard_ok
[STEP 13] licence revoked -> episode unpublished, feed item removed, distributions pending_takedown
items=1 checks=19 errors=0
RESULT: PASS
============================= 17 passed in 1.61s ==============================
```

JUnit 汇总：`errors="0" failures="0" skipped="0" tests="17"`（`docs/checks/ci-junit.xml`）。

入库的 CI 原始件（`docs/checks/ci-run-47082798163/`）：

| 文件 | 内容 |
| --- | --- |
| `00-docker-version.txt` | CI 机器上的 docker 与 compose 版本 |
| `10-build.log` | 镜像构建全过程 |
| `20-up.log` / `21-ps.txt` | 起栈输出与健康状态 |
| `22-postgres-version.txt` | 容器内 select version() |
| `30-pytest.log` / `31-timing.txt` | 容器内测试全过程与计时 |
| `32-report-files.txt` | 报告文件清单 |
| `40-compose-logs.txt` | 四个服务的全量日志 |
| `step-01` … `step-25` | 作业每个步骤的原始日志（含时间戳） |

另附 `docs/checks/ci-report.html`（容器内生成的 HTML 报告）与 `docs/checks/ci-junit.xml`。

## 六、覆盖矩阵

| 验收项 | 覆盖用例 | 断言要点 |
| --- | --- | --- |
| 建节目与章节 | test_01 / test_02 | slug 落库；三条章节首尾相接、覆盖 0–600 秒 |
| 上传音频 | test_03 | 字节数、sha256、对象存储存在性 |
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
| 反例：缺授权 | 负例 1 | 422 LICENSE_NOT_CONFIRMED，点名待确认嘉宾 |
| 反例：open 标红未清零 | 负例 2 | 422 OPEN_FLAGS_REMAIN open_count=1 |
| 反例：过期令牌 | 负例 3 | 410 TOKEN_EXPIRED，授权仍 pending |
| 越权调用员工接口 | 负例 4 | 401 UNAUTHENTICATED / 403 |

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
