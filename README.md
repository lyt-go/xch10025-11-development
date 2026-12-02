# 野生动物追踪与研究系统

生态学家、野外考察队员和数据分析师共同追踪野生动物活动轨迹，记录行为观测数据，分析种群迁徙规律后按研究周期汇总报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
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
| 物种登记 | `species_register` | 物种档案 | 物种名称、保护等级、分布区域 |
| 追踪设备 | `tracking_device` | 设备档案 | 设备编号、设备类型、佩戴对象 |
| 位置记录 | `location_record` | 位置数据 | 设备编号、经纬度、海拔高度 |
| 行为观测 | `behavior_observe` | 观测记录 | 观测对象、行为类型、起止时间 |
| 栖息地调查 | `habitat_survey` | 调查数据 | 调查区域、植被类型、水源距离 |
| 种群普查 | `population_census` | 普查记录 | 普查区域、目标物种、调查方法 |
| 迁徙路线 | `migration_track` | 迁徙路径 | 追踪个体、起点区域、途经区域 |
| 救护记录 | `rescue_record` | 救护档案 | 救护对象、发现地点、伤病情況 |
| 遗传样本 | `genetic_sample` | 样本档案 | 样本编号、来源个体、样本类型 |
| 巡护记录 | `patrol_record` | 巡护日志 | 巡护路线、巡护人员、发现情况 |
| 影像档案 | `photo_archive` | 影像记录 | 拍摄对象、拍摄地点、影像类型 |
| 研究成果 | `research_output` | 研究产出 | 成果标题、研究主题、作者团队 |
| 威胁评估 | `threat_assessment` | 评估报告 | 评估对象、威胁类别、威胁程度 |
| 装备管理 | `equipment_mgmt` | 装备档案 | 装备名称、装备类型、购入日期 |
| 公众宣教 | `public_education` | 宣教资料 | 资料名称、宣教主题、目标受众 |
| 合作项目 | `cooperation_project` | 项目档案 | 项目名称、合作机构、项目周期 |
| 数据分析 | `data_analysis` | 分析记录 | 分析主题、数据来源、分析方法 |
| 年度总结 | `annual_summary` | 总结报告 | 报告年份、覆盖物种、主要发现 |

## 宣教发布交接（公众宣教发布闭环）

`公众宣教` 新增「宣教发布交接」能力，补齐 **甲（原发布负责人）→ 对外宣教栏 → 工作台回执 → 乙（接手负责人）** 的发布链：

- 资料登记时自动生成稳定的**原稿编号**（`JY2026{资料id:04d}`），并可显式指定**采用评估编号**（某份 `threat_assessment` 签发记录）。
- 甲通过「送栏目发布」把正式稿送对外宣教栏，生成发布单（`publish_orders`）与依据快照；栏目侧用交付台账（`column_deliveries`）登记实际看到的原稿编号与受理结果，**收件与反馈分离**（可收下但暂不反馈）。
- 甲发起交接（`publish_handovers`）给乙，交接即时生效：资料当前负责人变更为乙，甲不能再就同一稿件发起新发布。
- 乙在「宣教发布交接台」（侧边栏入口 `/education-handover`）凭交接单发出，服务端依次校验：
  1. 同一稿件尚无可用回执（**一次发布最多一份可用回执**，重复反馈/重复发出幂等阻断）；
  2. 支撑评估仍为「已签发」的有效版本——评估被「申请更新」为`需更新`后，未发布稿件不得凭它发布；重新签发（版本号 +1）后可继续；
  3. 对外宣教栏台账中不存在同一原稿的已收下交付——若甲的正式稿已被栏目收下且未反馈，乙不得同稿再次送出，阻断响应带回栏目交付详情与原稿编号。
- 栏目反馈发布成功后生成唯一**发布交接回执**（`publish_receipts`），永久保留**实际办理人、依据签发记录 id/版本、发布内容快照**；交接续发的回执类型为「交接发布回执」，办理人是乙。
- 威胁评估记录版本化（`version` + `events` + `corrections`）。威胁评估页新增「签发记录实际引用与复核」面板（`ThreatAdoptionsPanel.vue`）：可核对每份签发记录被哪些资料、哪个版本实际采用；评估员可关联资料并登记`需复核`/`可维持`。`受理更正`只把**采用该更正版本**的资料纳入复核（`assessment_citations` / `assessment_reviews`），同主题但引用另一报告的资料保持原状态。

主要接口（均在 `/api/education` 下，威胁引用另有 `/api/threat_assessment/{id}/...` 别名）：

| 方法与路径 | 作用 |
| --- | --- |
| `GET /api/education/board?role=姓名` | 交接台全量数据与当前角色可接手队列 |
| `POST /api/education/handovers` | 发起交接 `{material_id, from_owner, to_owner, operator}` |
| `POST /api/education/handovers/{id}/takeover` | 乙确认接手 |
| `POST /api/education/handovers/{id}/send` | 乙凭交接发出（业务阻断返回 `ok:false` 与 `block.gate/reason`） |
| `POST /api/education/materials/{id}/submit` | 甲送栏目发布 `{operator, basis_assessment_id}` |
| `GET /api/education/materials/{id}/track` | 资料全链路追踪（发布单/交接/栏目交付/回执/引用/复核） |
| `POST /api/education/column/intake` | 模拟栏目收件 `{material_id, accepted, accept_status, note}` |
| `POST /api/education/column/deliveries/{id}/feedback` | 栏目反馈 `{result:"published"}`，生成唯一回执 |
| `GET /api/education/column/deliveries` | 栏目交付详情（含实际原稿编号） |
| `GET /api/education/threats/{aid}/adoptions` | 评估签发记录的实际引用与复核状态 |
| `POST /api/education/threats/{aid}/reviews` | 登记 `{material_id, conclusion:"需复核|可维持"}` |
| `POST /api/education/threats/{aid}/correction` | 评估受理更正，按版本限定复核范围 |

通用动作接口同样支持新流程：`POST /api/public_education/{id}/actions` 的 `提交送栏`、`发起交接`（附加 `values.to_owner`），以及 `POST /api/threat_assessment/{id}/actions` 的 `受理更正`、`签发报告`（重新签发自动升版本）；动作体可带 `operator` 标明办理人。

端到端场景核验脚本（启动后端后运行，覆盖题目全部流程与断言）：

```bash
cd backend && ./run.sh            # 另开终端
python3 -I scripts/verify_education_handover.py   # 仓库根目录执行，仅用标准库
```

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
