# 非遗手工艺传承工作台

手工艺传承人、学徒和技艺保护专员共同管理技艺图谱、传承档案与作品认证，确保每一项非遗技艺有完整的师徒传承与作品记录。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 技艺分类 | `craft_category` | 技艺门类 | 门类名称、所属级别、申报批次 |
| 传承人档案 | `artisan` | 传承人 | 姓名、技艺方向、传承谱系 |
| 学徒培养 | `apprentice` | 学徒 | 学徒姓名、拜师日期、学习阶段 |
| 技艺图谱 | `skill_card` | 技艺卡片 | 技艺名称、工艺流程、核心原料 |
| 原材料管理 | `raw_material` | 原料批次 | 原料名称、产地来源、采购日期 |
| 工具器械 | `tooling` | 工具 | 工具名称、制作材质、维护周期 |
| 传习所管理 | `workshop` | 传习所 | 场所名称、所在地区、容纳人数 |
| 培训方案 | `training_plan` | 培训计划 | 课程名称、授课师傅、培训周期 |
| 作品创作 | `creation_work` | 作品 | 作品名称、所用技艺、创作周期 |
| 作品认证 | `authentication` | 认证 | 认证类型、评审专家、认证日期 |
| 展览策划 | `exhibition` | 展览活动 | 展览主题、展出地点、展期起止 |
| 资助经费 | `grant_fund` | 经费申请 | 申请项目、资助来源、获批金额 |
| 田野调查 | `field_survey` | 调查记录 | 调查地点、调查日期、访谈对象 |
| 数字化采集 | `digitization` | 数字资源 | 资源类型、采集设备、分辨率规格 |
| 出版成果 | `publication` | 出版物 | 出版物名称、编著者、出版社 |
| 知识产权 | `ip_right` | 权属登记 | 权利类型、权利人、登记日期 |
| 传承评估 | `evaluation` | 评估报告 | 评估对象、评估周期、评分结果 |
| 濒危抢救 | `emer_rescue` | 抢救项目 | 濒危等级、抢救方案、实施团队 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载真实业务差异并维持36题位容量。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 经费分项对账

资助经费页和传承评估页共用 `ReconcilePanel.vue`，后端实现在
`app/services/reconcile.py`、`app/routers/reconcile.py`，示例数据在
`app/reconcile_seed.py`。它把分季费用票据合并成可供传承评估认领的
评审对账批次，补齐「经费只能导出申请记录」的缺口。

关键规则：

- 批次生成时冻结票据明细快照；之后票据再补录，旧批次凭 `batch_no`
  重新导出与明细复算的合计、票据集合都不变。
- 实付与未取得支付确认的承诺款分栏，承诺款不计入实付合计；票据未收齐
  的金额单列待补。
- 一张确认票据在同一评估周期（费用季度）内只能计入一次实际支出，
  补评周期沿用原季票据，不能重复计入。
- 签认时同时提交补票请求：批次内未形成实付的承诺票据、未收齐票据会
  自动保留补审位置，也可为原季迟到票据手动补票；请求挂到承接的后续
  评估周期（如二季度补评），补票并入新批次后自动转为已补审。

主要接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/reconcile/cycles` | 评估周期及季度票据汇总 |
| GET | `/api/reconcile/cycles/{id}/receipts` | 单周期票据、批批次与待补事项 |
| GET | `/api/reconcile/cycles/{id}/export` | 导出原季实际票据（实付/承诺/待补分栏） |
| POST | `/api/reconcile/batches` | 合并票据生成评审对账批次（冻结快照） |
| GET | `/api/reconcile/batches/{no}` | 批次明细 |
| GET | `/api/reconcile/batches/{no}/export` | 凭旧编号重新导出合计与票据集合 |
| GET | `/api/reconcile/batches/{no}/recalculate` | 从明细复算历史金额并校验一致性 |
| POST | `/api/reconcile/batches/{no}/sign` | 传承评估签认，同时提交补票请求 |
| GET | `/api/reconcile/supplements` | 待补/已补审事项 |


领域：应用开发
子方向：web前端
