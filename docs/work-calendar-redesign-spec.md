# 工单日历改造规格（个人工作日历）

状态：需求已确认，待实现。日期：2026-12-06。

## 1. 目标

把现有只读月历改造成"苹果日历式"的个人工作日历，并加入员工筛选。

## 2. 现状（实现前必读）

- 路由：`invoice_tool/service_orders/calendar_map_routes.py` 的 `service_order_calendar()`，只接受 `year` / `month`，权限 `service_order_calendar.view`。
- 查询：`invoice_tool/service_orders/calendar_map_services.py`
  - `service_order_access_filters()`：外部管理员限 `client_id`；外部员工限 `user_service_orders`；内部角色不过滤。
  - `service_order_calendar_rows()`：日期口径为 `service_reports.actual_work_date`（无日报时退回 `service_orders.start_date`）。
  - `service_order_calendar_weeks()` / `assign_service_order_calendar_lanes()`：按周分配泳道，画出连续横带。
- 模板：`templates/service_order_calendar.html`（7×N 静态表，每格 44px 泳道，无 JS 交互）。
- 数据事实：`user_service_orders` 只在 `employees/user_services.py` 里为 `external_employee` 写入，**内部员工没有指派记录**。

## 3. 已确认口径（不得自行改动）

| # | 角色 | 可见范围 | 筛选控件 |
|---|------|---------|---------|
| 1 | 员工 employee | 仅本人在日报里报过工的日期 | 不渲染 |
| 2 | 外部员工 external_employee | 仅本人在日报里报过工的日期 | 不渲染 |
| 3 | 经理 manager | 全部工单 | 可见，可筛某人 |
| 4 | 管理员 admin | 全部工单 | 可见 |
| 5 | 外部管理员 external_manager | 仅 `g.user["client_id"]` 名下工单的报工日 | 不渲染 |
| 6 | 财务 finance | 同管理员（全部） | 可见（如实现成本高可先不渲染，需在交付说明中写明） |

- **筛选语义**：筛某人 = 只显示**他本人在日报里报过工的那些天**，不是他参与工单的全周期。
- **数据源**：只认 `service_reports` ⋈ `service_report_workers`（`user_id`），**不要**用 `user_service_orders` 判定参与关系。
- **筛选名单**：取当前可见范围内**有报工记录的人员**并去重，排除 `admin` 与 `external_manager`；不查 `users` 全表、不建白名单表。
- **控件可见性**：不可见即不输出 DOM，不能用 CSS 隐藏或 disabled。

## 4. 参数与计数

- 新增查询参数 `participant`（用户 id，非数字或越权时忽略并按原范围显示）。
- 必须服务端过滤，禁止前端过滤。
- `previous_month` / `next_month` 链接必须透传 `participant`。
- 顶部"X 个工单"、状态栏工单数、排期天数需按过滤后结果重算。
- 外部管理员越权传入其他客户人员 id 时，结果应为空或回落为自身范围，不得泄露数据。

## 5. 前端

### 紧凑态（窄屏 < 768px 默认）
- 每个日期格：日期数字 + 按工单状态着色的圆点，最多 3 个，超出显示 `+N`。
- 今天：深色实心圆底白字。非本月日期淡化。不出现任何工单文字。
- 底部图例：未开始 / 进行中 / 结算中 / 已关闭 四色。

### 展开态
- 点某日期 → 在网格**下方就地插入**当天工单列表（不做遮挡日期的浮层）。
- 列表头：`12月3日 星期四 · 3 个工单` + 「收起」。
- 每条：状态色竖条、站点名、客户单号（缺号沿用现有警告标记）、状态标签；多天工单标「第 N/M 天」。
- 点击条目跳 `service_order_detail`。
- 展开状态存 `localStorage`，刷新后恢复。

### 翻月
- 月历纵向连续堆叠，滚动到达边界时用 IntersectionObserver 增量加载相邻月份，避免整页刷新。
- 保留「上个月 / 本月 / 下个月」作为辅助，"今天"按钮常驻。
- 宽屏保留现有横带泳道视图，不强行套用紧凑版。

## 6. 入口

- 现场工作 `templates/field_work.html` 的 `data-panel="profile"`（「我的」）面板内加入口链接，指向日历页。
- 文案按角色：`employee` / `external_employee` → 「我的工作日历」；`manager` / `admin` / `external_manager` → 「工作日历」。
- 链接仅对拥有 `service_order_calendar.view` 的角色渲染。

## 7. 国际化

- 新增文案全部写入 `static/ui-i18n.js`（中 / 英 / 西 / 德 / 荷等现有语种）。
- 模板内禁止硬编码中文，`test_i18n_no_chinese.py` 会校验。

## 8. 明确不做

- 已指派未报工的空心圆点（用户未确认）。
- 月历导出 PDF / Excel。
- 拖拽改期等任何写操作。

## 9. 交付要求

- 新建 `feat/work-calendar` 分支提交并推送，**不合 main、不部署**。
- 补充/调整测试：日历范围过滤（六种角色）、`participant` 过滤与翻月透传、外部管理员越权、i18n。
- 交付时报告：改动文件清单、测试命令与结果、未覆盖项与已知风险。