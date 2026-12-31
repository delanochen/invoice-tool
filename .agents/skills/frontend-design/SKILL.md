---
name: frontend-design
description: Apply invoice-tool design tokens and verify rendered screenshots when creating or editing web pages, layouts, templates, components, CSS, responsive behavior, ERP toolbars, or field PWA screens.
---

# Invoice Tool 前端设计

1. 从仓库根目录读取 `DESIGN.md` 与 `AGENTS.md`。涉及 ERP 按钮时读 `docs/erp-button-standard.md`。
2. 找到受影响的入口、状态和共用组件。复用 `static/design-tokens.css` 与已有样式。新样式的间距、字号、圆角和固定尺寸用令牌，沿用既有业务密度与响应式模式。
3. 执行 `node scripts/check-design-tokens.cjs HEAD`，修正本次新增违规。按需运行现有组件与行为测试。
4. 启动本地页面并渲染相关状态，使用 `node scripts/capture-design.cjs <url> <output-dir> <ready-selector>` 获取桌面、手机、横屏截图。交互状态可用 Playwright 打开组件后补拍。页面需要会话时只使用测试账号。
5. 逐张检查对齐、留白、视觉层级、页面溢出、控件截断和遮挡。涉及断点时检查边界两侧。自动修正并重新截图，直到通过。最终记录路径、视口、截图位置和未覆盖范围。真实路由无法启动时，可单独验证真实模板和样式的本地渲染，说明服务器集成验证仍待完成。

6. 现场 PWA 普通操作成功且结果可见时，仅更新界面，不显示顶部常驻成功提示；保留确认、异常、必要引导及处理中/待同步反馈。验收时检查成功后提示区域无占位、失败仍可见。
7. 独立标签管理页的长列表随页面滚动，不套用拍照标签选择弹窗的限高及内部滚动。

8. 现场 PWA 不引入 ERP 紧凑按钮 CSS；普通弹窗和动态操作使用现场触控按钮。管理标签使用 48×48 触控区和 24px 图标；相机标签层与视频重叠，面板透明、标签半透明。
9. 验收覆盖各主面板、子页、弹窗及运行时文案的中英文；用精确翻译键和本地化函数，主数据及用户原文不得被自动替换。
10. 手机端 PWA 导航必须遵循 DESIGN.md 的全系统统一契约，覆盖现场工作及管理端。检查 canonical manifest、安装 scope、两个 Worker 的作用域、旧缓存迁移、iframe 导航、登录重定向和新窗口链接及表单；运行 PWA 导航和 manifest 回归测试，并区分模拟 standalone 与真实 iPhone 安装态。保留桌面 ERP 布局、离线草稿；仅要求本地检查时禁止部署。
