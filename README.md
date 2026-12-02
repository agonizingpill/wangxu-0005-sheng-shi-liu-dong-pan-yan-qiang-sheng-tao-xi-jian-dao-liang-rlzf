# wangxu-0005 绳时 · 流动攀岩墙绳套洗检到量

东湾青训巡演组带两张洗检工位随攀岩墙转场。团队用纸质日账统计当天回收到洗间的外护套件数，再由排班员按筐分到两张工位。休息日和零到量常被写成同一个数字，缺页会被当作无人来，工位最后十几分钟却可能放不下一整筐。系统把这些约束放进同一份洗检水班排程。记录只计算清洗工作量和预约容量。

## 运行

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://127.0.0.1:18424/health
curl -fsS http://127.0.0.1:18424/openapi.json
```

网关在本地 `18424`，直连 FastAPI 端口为 `19424`，PostgreSQL 端口为 `17924`。Nginx 转发 JSON 请求，FastAPI 维护日历、日账和预约，Python worker 计算需求，PostgreSQL 持久化原始数据及任务，Redis 用于服务心跳。数据库和 Redis 分别挂持久卷。

`.env.example` 包含 `GATEWAY_PORT`、`BACKEND_PORT`、`DB_PORT`、`DB_PASSWORD`、`JWT_SECRET` 和 `SEED_DEMO`。首次建号可通过 `DEMO_ADMIN_PASSWORD`、`DEMO_OPERATOR_PASSWORD`、`DEMO_VIEWER_PASSWORD` 设置密码。修改代码后可运行 `docker compose up -d --build --wait backend worker gateway`，停止服务用 `docker compose down`。依赖和迁移位于 `backend/requirements.txt` 与 `backend/migrations/`，领域代码在 `backend/domain/`。源代码按 MIT 许可提供。

| 账号 | 演示密码 | 职责 |
|---|---|---|
| `operator` | `operator-wangxu-demo` | 登当天日历及到量，提交预测，填写工位份额 |
| `admin` | `admin-wangxu-demo` | 配工位，确认配额，查审计 |
| `viewer` | `viewer-wangxu-demo` | 查场次、日账、预测、工位和配额 |

向 `POST /auth/login` 提交 JSON 字段 `username` 与 `password`，后续请求使用 `Authorization: Bearer <access_token>`。角色枚举见 `001_core.sql`、`core/access.py` 与领域路由。计划状态见 `030_station_quotas.sql` 与 `bookings.py`，开放与关闭规则见 `010_tour_calendar.sql`、`contracts.py`、`demand_series.py`，借样授权与作废见 `040_sample_shares.sql`、`sample_shares.py`、`forecasts.py`。

## 11 月 17 日排班

1. 15:10 在 `GET /stops` 选择慈溪东港青少年体育节场次 `CX-HARBOR-NOV`。
2. 15:15 查 `GET /stops/{id}/wash-days`，看到 11 月 1 日实收 0 件、4 日因转场关闭、8 日未登记、11 日开放但未填件数。
3. 15:30 按纸质账补 8 日开放与实收 37 件、11 日 35 件。日期从场次首日连续到目标日之前。计划关闭与实测 0 件分别登记。
4. 15:40 向 `POST /stops/{id}/estimates` 提交 11 月 18 日，异步任务产生 44.63 件预测和 5 件预留，整数预约量为 50 件。
5. 15:50 根据 `GET /stops/{id}/stations` 查看蓝工位可洗 32 件、绿工位可洗 36 件。通过 `POST /quota-plans` 开计划，给蓝工位预约 26 件、绿工位预约 24 件。
6. 16:20 班长确认。次日收洗 47 件时登记真实件数，已确认的配额保留原值供班后对账。

## 预测和容量

模型按营业日推进 Holt 水平和阻尼趋势。每天先预测下一开放日，再用实测到量更新水平与趋势。留最新 3 个开放日做逐日前推检验。早期数据用扩展窗口单步平均绝对误差选参数，近 3 日最大正向误差向上取整作为件数预留。计划需要的件数等于预测向上取整加预留。每个工位只允许完整的运行批次，容量为 `floor(班次可用分钟 / 每筐分钟) × 每筐件数`，预约的预占分钟按整筐向上取整。

历史卡采用确定性演示数据，两个明确关闭日不进入序列，实测零计入序列。缺日、缺到量和已统计的目标日拒绝新建预测。拟合数据快照随任务持久化，记录原始日期和件数。配额总数要覆盖 50 件且不得超过工位能力，确认后保留只读结论。

## 借样报量

新场次自有开洗日实收不足 12 天时仍可提交预测：按开洗日序号向领队授权的已结束场次借样，取同一序号实收的均值把序列补足到 12 个开放日。停洗日不占序号，实收 0 件照常计入均值。样本在接单时随快照固定并逐条留档（`estimate_samples`），任何一个序号凑不到授权样本就拒单。自有实收够 12 天的场次不借样，流程与原来一致。

| 接口 | 角色 | 说明 |
|---|---|---|
| `POST /stops/{id}/sample-authorization` | admin | 授权该已结束场次出借样本（幂等） |
| `DELETE /stops/{id}/sample-authorization` | admin | 撤权，并作废用过该站样本且未出数的单 |
| `GET /stops/{id}/sample-authorization` | 任意登录 | 查授权状态、经办人和时间 |

撤权与出数以入账先后为准：两边都靠行锁排队，先提交的一方生效。撤权后未出数的借样单置为 `void` 且不可恢复，worker 跑到这些单时记为失败；已出数的单和配额计划照常。重新授权后同一目标日可另开新单，作废的旧单保留原结论可查。`GET /estimates/{id}` 返回 `status`（`pending`/`succeeded`/`failed`/`void`）与 `sample_sources`（样本借自哪些场次、覆盖哪些序号）；`GET /stops/{id}/estimates` 列表同样带 `status` 与是否借样。

种子数据里的 `JX-NANHU-OCT`（2026 年 10 月 5–24 日，18 个开洗日实收，含 1 天 0 件、2 天停洗）已预置授权，可直接给新站借样。
