# 切片起止吸附句子边界与时长合规校验（S5-IP-021 / pid 2329）

对模型返回的切片做校验与修正：把起止时间吸附到 ASR 句子边界，按 30–60 秒规则扩展/收缩/丢弃，
过滤命中敏感标记的切片，处理重叠，重新分配字幕行时间码，并把通过的切片写入
`ip_output_versions`（`output_type=clip_script`）。核心逻辑是无 I/O 的纯函数。

## 1. 规则实现

| 规则 | 实现 |
| --- | --- |
| 句子边界 | 句末标点（`。！？!?；;…`，可带收尾引号/括号）或相邻 ASR 行停顿 ≥ 500 ms；同一行内按标点切句。给出逐字时间戳时优先用 word 边界，否则按字数比例插值。 |
| 吸附 | 起点回退到所触及句子的起点，终点前进到所触及句子的终点。 |
| 时长 | 吸附后 < 30 s：向后扩展到下一个句末，直到 ≥ 30 s；> 60 s：保留起点，终点回退到 ≤ 60 s 的最远句末；仍不在 [30 s, 60 s] 内则 `discard_reason=duration`。 |
| 敏感段 | 与 `pending` / `remove` / `need_license` 段落有交集则 `discard_reason=sensitive`；`keep` 不拦截。 |
| 重叠 | 按 rank 顺序处理；两条重叠长度超过较短切片时长的 50% 时，仅保留排名靠前的一条，另一条 `discard_reason=overlap`。 |
| 字幕行 | 保留切片覆盖的字幕行按可读字符数加权，重新铺满 `[start_ms, end_ms)`，逐行连续且严格递增。 |
| 写库 | 追加 `ip_output_versions` 新版本（`version_no` 单调递增，软删除行的版本号不回收），`payload` 为完整校验报告（JSONB）。 |

判定顺序固定为：吸附 → 时长 → 敏感段 → 重叠。这样“先补足时长再检查敏感段”的语义与需求第 2、3 条一致。

## 2. 技术栈与目录

Python 3.11 / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16；无境外数据 SDK，无网络调用。

```
app/clip_align.py     纯函数：切句、吸附、时长、敏感、重叠、字幕重排
app/persist.py        写库函数（追加版本 + 事务级 advisory lock）
app/api.py            POST /api/v1/ip/clip-validations
app/models.py         ip_output_versions 模型（id/org_id/site_id/审计列/软删除）
migrations/           Alembic 迁移（空库 upgrade head 建表）
scripts/demo.py       演示；scripts/create_database.py 建库
scripts/run_case_table.py / run_property_stats.py  生成 AC 证据
tests/                14 组构造用例、100 例属性测试、字幕时间码断言、API/DB 集成测试
```

## 3. 安装

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1 ；Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
```

依赖版本固定：FastAPI 0.165.2、SQLAlchemy 2.1.10、Alembic 1.20.1、psycopg 3.3.9、pytest 9.2.0。
未使用 hypothesis；100 例属性测试由固定种子的自研生成器完成（`tests/property_cases.py`，种子 `20261207 + case_index`）。

## 4. 建库与迁移

需要一个空的 PostgreSQL 16 数据库。用任意管理员连接创建（脚本只读环境变量，不落盘口令）：

```powershell
$env:IP_CLIP_ADMIN_DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@DB_HOST:5432/postgres"
python scripts/create_database.py --database clawhunt_2329
```

配置全部来自环境变量（无配置文件）：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `IP_CLIP_DATABASE_URL` | 无（必填） | 业务库连接串，形如 `postgresql+psycopg://USER:PASSWORD@DB_HOST:5432/clawhunt_2329` |
| `IP_CLIP_MIN_MS` / `IP_CLIP_MAX_MS` | 30000 / 60000 | 切片时长上下限 |
| `IP_CLIP_PAUSE_MS` | 500 | 停顿判句阈值 |
| `IP_CLIP_OVERLAP_RATIO` | 0.5 | 重叠比例阈值 |
| `IP_CLIP_TEST_DATABASE_URL` | 无 | 集成测试用一次性库（会被重建表） |

迁移（从空库实测）：

```powershell
$env:IP_CLIP_DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@DB_HOST:5432/clawhunt_2329"
python -m alembic upgrade head
python -m alembic current
```

实测输出：

```text
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 20261207_0001, create ip_output_versions
20261207_0001 (head)
```

迁移后表结构：`id uuid`、`org_id uuid`、`site_id uuid`、`output_type`、`source_task_id uuid`、
`version_no`、`payload jsonb`、`created_at`、`created_by`、`updated_at`、`deleted_at`，
唯一键 `(org_id, site_id, output_type, source_task_id, version_no)`。时间列均为 `timestamptz`，应用写入 UTC。

## 5. 测试

```bash
# 纯函数/API 测试（不需要数据库）
python -m pytest -q
# 含 PostgreSQL 16 集成测试（会重建测试库中的两张表）
$env:IP_CLIP_TEST_DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@DB_HOST:5432/clawhunt_2329_test"
python -m pytest -q
```

实测（PostgreSQL 16.16 集成库，`pytest -v --no-header -p no:warnings`）：

```text
167 passed in 8.64s
```

未配置 `IP_CLIP_TEST_DATABASE_URL` 时为 `165 passed, 2 skipped`（两条 DB 集成测试跳过）。

## 6. 演示

```bash
python scripts/demo.py
# 追加一条 ip_output_versions 版本（需要 IP_CLIP_DATABASE_URL）
python scripts/demo.py --persist
```

演示输入 8 个 10 秒句子，5 条候选切片加 1 个敏感段（30–35 s，`pending` / `contact`）。实测摘要（完整 JSON 见 `docs/evidence/demo-cli.log`）：

```text
stats: requested=5 kept=1 discarded=4
  P1 discarded  sensitive (contact)  [0, 40000] 40000 ms
  P2 discarded  duration
  P3 kept       [40000, 70000] 30000 ms  adjustment=extended
  P4 discarded  sensitive (contact)  [20000, 60000] 40000 ms
  P5 discarded  overlap (with P3)
persisted ip_output_versions version_no=1
persisted ip_output_versions version_no=2   # 第二次运行
```

## 7. HTTP 接口

```bash
python -m uvicorn app.main:app --port 8000
```

`POST /api/v1/ip/clip-validations` 请求体：`org_id`、`site_id`、`source_task_id`、
`subtitles[]`（`index/start_ms/end_ms/text/words[]`）、`requested_clips[]`（`clip_id/start_ms/end_ms/rank`）、
`sensitive_spans[]`（`start_ms/end_ms/disposition/label`）、`persist`。
返回 `report`（句子、逐切片结果、丢弃原因、统计）；`persist=true` 时额外返回 `output_version_id/version_no`。
`GET /healthz` 返回 `{"status":"ok"}`。租户/权限由网关层校验，本单只接收已鉴权的 `org_id/site_id`。

## 8. 验收标准对照

### AC1：12 组以上构造用例（pytest）

`tests/test_constructed_cases.py` 共 14 组（16 条切片期望），覆盖过短、过长、句中切断、重叠、含敏感段、
停顿边界、逐字时间戳、收缩后仍不足 30 秒、先补时长再查敏感。每组期望值按需求手算写死，逐字段比对。

```text
tests/test_constructed_cases.py::test_constructed_case_matches_expected[C01..C14]  PASSED
failures=0，14 组全部与期望一致
```

完整“期望 / 实际”表见 `docs/evidence/ac1-constructed-cases.log`；重新生成：
`python scripts/run_case_table.py`。

### AC2：保留切片时长 30–60 秒（属性测试 100 例）

`tests/test_property_duration.py` 用固定种子生成 100 个用例（每例 40–80 行字幕、5–12 条候选、0–5 个敏感段）。
逐例断言：保留切片 `30000 ≤ duration ≤ 60000`、两两重叠 ≤ 50%、不碰屏蔽敏感段、丢弃原因合法、结果可复现。

```text
examples=100
requested=848 kept=219 discarded=629
discard_duration=132 discard_sensitive=310 discard_overlap=187
kept_duration_min=30023 kept_duration_max=58949
result=PASS
```

完整统计见 `docs/evidence/ac2-property-100.log`；重新生成：`python scripts/run_property_stats.py`。

### AC3：字幕行时间码单调递增且落在切片范围内

`tests/test_subtitle_timecodes.py` 对 14 组构造用例、30 个随机用例逐切片断言：

- 每行 `clip.start_ms ≤ line.start_ms < line.end_ms ≤ clip.end_ms`；
- 行间连续（`left.end_ms == right.start_ms`）且行首严格递增；
- 首行起点等于切片起点、末行终点等于切片终点。

属性测试另累计 2600 次行相邻断言。`redistribute_lines` 还有两条固定数值单测（含加权分配 20000/10000 ms 的精确结果）。

## 9. 与上下游的对接点

本单独立可运行，不调用其他工单接口：

- **上游（ASR / 敏感扫描）**：调用方传入字幕行、候选切片和敏感段；逐字时间戳缺失时本模块按字数比例插值。
  对接字段见 `app/schemas.py` 与 `app/clip_align.py` 的 dataclass。
- **下游（切片渲染/发布）**：读取 `ip_output_versions.payload`（`schema_version=1`），
  取 `clips[].lines[]` 的时间码渲染字幕；被丢弃切片在 `clips[]` 中保留原因，便于上游重试。
- 未在本单实现鉴权、任务调度、对象存储与敏感扫描本体；这些属于相邻工单。

## 10. 已知边界

1. 字幕重分配按字符权重，不重新做强制对齐；切片边界处的整行字幕会整行保留，因此行文本可能包含窗口外少量语音。
2. 句内静音计入时长（按墙钟时间计算），需求未要求扣除。
3. 超过 60 秒的收缩保留起点、回退终点；若首句本身 ≥ 60 秒且无法切到 30–60 秒，直接 `duration` 丢弃。
4. 版本号只增不减，软删除行的版本号不回收；数据库唯一键包含软删除行。
5. 并发写入用事务级 advisory lock 串行化同一 `(org_id, site_id, source_task_id)`，跨进程有效；未做重试队列。
6. 本单不含数据保留/清理策略与历史版本查询接口。

## 11. 证据文件

```text
docs/evidence/ac1-constructed-cases.log   14 组构造用例期望/实际对照
docs/evidence/ac2-property-100.log        100 例属性测试统计
docs/evidence/pytest-full.log             167 passed 原始输出
docs/evidence/alembic-upgrade.log         空库迁移输出
docs/evidence/demo-cli.log                演示与写库输出
docs/evidence/db-verify.log               迁移后表与版本行核对
```
