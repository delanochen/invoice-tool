# PP Field AI iOS 开发计划

本文是 PP Field AI iOS App 第一阶段的技术架构分析与实施计划。分析基线为 `main` 上的现场 PWA `/field/`、Flask 业务 API 与历史目录 `ios-app/`。后续阶段按本文边界实施，不另建业务后台，也不删除现有 PWA。

## 1. 目标与约束

- 在现有仓库新增 `ios/`，交付可由 Xcode 打开编译的混合 App。
- 保留 Flask、PostgreSQL、桌面 ERP 与 PWA。iOS、PWA、桌面共用账户、权限、工单、设备、维修记录、照片和日报。
- 内部业务页必须在 App 内打开。
- 客户端不硬编码密钥、密码或服务器凭据。
- 测试只使用本地隔离环境，不连接 `invoice_production` 或 `192.168.7.202`。
- 开发分支为 `feature/ios-app`，不合并 `main`，不部署生产。

## 2. 现有系统盘点

### 2.1 后端与认证

- 登录：`POST /login`，表单字段 `email`、`password`，成功后写入 Flask 签名会话 Cookie，有效期 30 天。
- 无独立 Bearer Token。现场写操作依赖会话 Cookie 与 `GET /api/field/session` 返回的 `csrf`，请求头 `X-Field-Token`。
- 账号停用：`users.is_active = 0` 时登录失败；已登录会话在后续请求中被清空。
- 现场权限：菜单 `field_work` 且动作 `service_orders.view`；拍照上传另需 `service_reports.create`。
- 语言：会话 `language`，现场文案由 `static/field-i18n.js` 提供中/英/西语。

### 2.2 现场 PWA

入口 `/field/`，底部为拍照、工单、台账、我的。主要脚本：

| 文件 | 职责 |
| --- | --- |
| `templates/field_work.html` | 现场页面结构、相机层、标签区、台账与我的 |
| `static/field-work.js` | 工单选择、设备会话、拍照、IndexedDB 草稿、上传队列、定位校验、识别 |
| `static/field-watermark.js` | 左下角半透明品牌水印卡 |
| `static/field-sw.js` | 仅缓存页面外壳和静态资源，不缓存 API、照片、登录页 |
| `static/ios-pwa.js` | iOS Safari / 主屏幕 PWA 辅助 |

离线草稿当前写在浏览器 IndexedDB `prasinos-field-photos`。清理网页数据会丢失待传照片，这是 iOS 原生化的首要原因。

### 2.3 照片与水印规则

- 现场拍摄必须加水印；选图可保留原图或生成水印。
- 水印内容：站点、Prasinos Power 标识、Machine No.、Model、Location No.、Container No.、类型、备注、标签、Technician、带时区时间、地址、经纬度与精度、拍摄来源。
- 水印不显示工单号。工单号只出现在台账和归档路径。
- 客户端压缩最长边 1800、JPEG；服务端再次压缩最长边 1800、quality 78。
- 去重键：员工 ID + `client_id`。相同内容重试返回 `duplicate: true`；相同编号不同内容返回 409。
- 原始照片与拍摄元数据在客户端草稿中保留；服务端归档保存加水印压缩后的主图。

### 2.4 识别与定位

- 铭牌、集装箱号、位置号、手操器故障：`POST /api/field/recognize-equipment`，后台视觉模型优先，Tesseract 兜底。
- 现场文档写明集装箱号和位置号由员工确认；App 仍提供本地 Vision 候选，最终以员工确认为准。
- 定位仅前台使用。默认距离阈值 500 米，可由 `FIELD_DISTANCE_METERS` 调整。精度超过 100 米或工单无坐标时要求人工确认。连续两次可靠定位超出范围时弹窗。

### 2.5 历史 iOS 外壳

`ios-app/` 是早期 WKWebView 套壳，入口仍指向已废弃的 `/mobile-clock-in`，没有原生相机、SQLite、后台上传、Keychain 或 Face ID。生产路径已改为 PWA。新工程放在 `ios/`，不继续扩展该历史目录。

### 2.6 业务页复用入口

| 功能 | 入口 |
| --- | --- |
| 现场工作 / 拍照 / 台账 / 标签 | `/field/` 及 hash 子页 |
| 工单管理 | `/service-orders`、`/workspace?source=field` |
| 设备资料与维修记录 | `/field/` 设备会话与 `/api/field/orders/<id>/repair-records` |
| 批量整改 / 故障维修 | 现场 `job_mode` 为 `batch` / `repair` |
| 维修日报 | `/api/field/orders/<id>/chiller-reports` |
| 照片台账 | `/field/` 台账、`/reports/field-photos` |
| 我的工时 | `/reports/labor-hours` |
| 我的日历 | `/service-orders/calendar` |
| 系统管理 | `/field/#profile/management`、`/workspace?source=field` |
| PP Field AI 对话 | `/field-ai` |

## 3. 技术选型

### 3.1 结论：Swift / SwiftUI + WKWebView，不采用 Capacitor

| 维度 | SwiftUI + WKWebView | Capacitor |
| --- | --- | --- |
| 原生相机、Background URLSession、Vision、Keychain、Core Location | 直接使用系统框架，后台会话与进程恢复路径清晰 | 依赖插件封装，后台上传和任务恢复仍要写原生代码 |
| 与现有 Flask Cookie 会话 | WKWebView 与 `URLSession` 可共享 Cookie | 同样可行，但多一层 JS Bridge 运行时 |
| 现有仓库工具链 | 只需 Xcode / 可选 XcodeGen | 额外引入 Node、Capacitor CLI 与插件版本管理 |
| 未来 Android | 公共业务仍在 Flask/PWA；Android 可复用同一套 JS Bridge 契约 | 跨端壳更统一，但会把当前 Web 现场流程绑进第二套前端工程 |
| 现有历史代码 | 与 `ios-app/` 同属 WKWebView 路线，迁移成本低 | 需要重做工程与发布流程 |

本项目的难点是原生相机、后台上传、SQLite 队列和 Vision，不是再做一套跨端 UI。因此选择 **SwiftUI 原生壳 + WKWebView 业务页 + 明确的 JS Bridge**。公共业务规则继续留在 Flask 与 PWA；平台能力放在 `ios/`，并为 Android 预留同一 Bridge 方法名。

### 3.2 原生化边界

**原生实现**

1. 登录壳、服务器地址、Keychain、Face ID 解锁。
2. AVFoundation 相机：连拍、前后摄、对焦、变焦、闪光灯、横竖屏。
3. 取景框内透明标签区、半透明标签、多选与新增。
4. 按现有规则绘制水印，同时保留原图与元数据。
5. 相册、预览、批量选择、缩放、删除、保存、系统分享。
6. 文件系统 + SQLite 草稿与上传队列。
7. Background URLSession 上传、重试、进度、恢复、幂等防重。
8. Apple Vision 本地识别铭牌号、集装箱号、位置号；失败再走现有后台识别。
9. Core Location，沿用现有距离与精度规则。
10. 原生底部导航：拍照、工单、台账、我的。

**WebView 复用**

工单管理、设备资料页、批量整改与故障维修表单、维修记录、维修日报、照片台账详情、照片标签管理、我的工时、我的日历、系统管理。这些页面继续调用现有 API，不在 Swift 中重写业务校验。

### 3.3 JS Bridge 契约

PWA 在检测到 `window.webkit.messageHandlers.ppNative` 后启用 `static/field-native-bridge.js`。浏览器与主屏幕 PWA 不加载原生能力，行为保持不变。

| 方法 | 方向 | 用途 |
| --- | --- | --- |
| `ready` | Web → Native | 页面就绪，同步会话与待恢复草稿 |
| `capturePhoto` | Web → Native | 打开原生相机并返回 JPEG 与元数据 |
| `persistDraft` | Web → Native | 把草稿写入原生文件系统与 SQLite |
| `listDrafts` | Web → Native | 网页存储被清理后恢复草稿 |
| `deleteDraft` | Web → Native | 上传成功或用户删除后移除原生副本 |
| `enqueueUpload` | Web → Native | 交给后台上传队列 |
| `locate` | Web → Native | Core Location 单次定位 |
| `recognize` | Web → Native | Vision 本地识别，必要时回退服务器 |
| `shareFiles` | Web → Native | 系统分享 |
| `openInternal` | Web → Native | 强制内部链接留在 App 内 |

未来 Android 使用相同方法名，通过 `window.PPNativeAndroid` 注入。

## 4. 工程结构

```text
ios/
  README.md
  project.yml
  PPFieldAI.xcodeproj/
  Config/Signing.xcconfig.example
  PPFieldAI/
    App/ Auth/ Bridge/ Camera/ Photos/ Offline/
    Upload/ Vision/ Location/ Web/ UI/ Resources/
    Info.plist
    PrivacyInfo.xcprivacy
    PPFieldAI.entitlements
docs/
  ios-development-plan.md
  ios-api-reference.md
  ios-test-report.md
  ios-release-testflight.md
```

平台代码只放 `ios/`。PWA 仅增加 Bridge 探测与原生草稿镜像，不删除 IndexedDB 流程。

## 5. 分阶段实施

### 第一阶段：分析与计划

- 梳理 API、PWA 模块、原生化边界。
- 写出本文与 `docs/ios-api-reference.md`。

### 第二阶段：工程、登录、导航、Web 集成

- 建立可编译 Xcode 工程。
- 原生登录对接 `/login`，Cookie 写入共享存储。
- Keychain 保存服务器地址与会话材料；Face ID 解锁。
- 原生 Tab 导航；业务页 WKWebView 打开；拦截站外跳转。

### 第三阶段：相机、水印、相册

- AVFoundation 取景与拍摄控制。
- 透明标签区与半透明标签。
- 水印布局对齐 `field-watermark.js`。
- 相册预览、批量分享。

### 第四阶段：离线、后台上传、识别、定位

- SQLite 队列与文件存储。
- Background URLSession，使用 `client_id` 幂等。
- Vision + 后台 AI 兜底。
- Core Location 与异常恢复。

### 第五阶段：一致性、翻译、回归、测试报告

- 更新 `DESIGN.md` 与前端设计 Skill。
- 中英文案检查。
- 后端/Web 回归，确认 PWA 无破坏。
- 写出 `docs/ios-test-report.md`。

### 第六阶段：签名与分发准备

- 签名配置模板、隐私权限说明。
- TestFlight 与 Unlisted App 说明。

## 6. 安全

- 服务器地址由使用者填写，默认不写生产密码。
- 会话 Cookie 与可选登录凭据只进 Keychain。
- 上传必须带当前账号 Cookie 与 `X-Field-Token`。
- 账号切换时按 `user_id` 隔离草稿，禁止把上一账号照片传到新账号。
- 上传成功且服务器确认后才删除本机待传副本。
- 不在客户端保存后台 AI 密钥。

## 7. 验收与真机清单

Linux 环境可以完成代码、契约测试和文档，不能运行 Xcode 或 iPhone。下列项目必须在 macOS 上完成：

1. `xcodebuild -scheme PPFieldAI -destination 'generic/platform=iOS Simulator'` 编译通过。
2. 真机登录、Face ID、权限弹窗。
3. 原生相机连拍、前后摄、闪光灯、对焦变焦、横竖屏。
4. 水印内容与 PWA 对照。
5. 飞行模式拍照，恢复网络后后台补传，确认无重复照片。
6. 杀掉 App 后草稿仍在。
7. 铭牌 / 集装箱号 / 位置号本地识别与手工更正。
8. 工单、台账、工时、日历、系统管理均在 App 内打开。
9. TestFlight 安装与隐私权限文案。

## 8. 风险

- WKWebView 的 `getUserMedia` 在 iOS 上不稳定，因此现场拍摄改走原生相机。
- Background URLSession 需要在 AppDelegate 中恢复会话，不能只靠前台 `URLSession.shared`。
- HEIC 选图需转 JPEG 再走现有上传接口。
- 后台上传时若会话过期，队列保留并提示重新登录，不丢文件。
