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
