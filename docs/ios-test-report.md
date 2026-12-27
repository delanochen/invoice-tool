# PP Field AI iOS 测试报告

日期：2026-12-27  
分支：`feature/ios-app`  
基线：`main` @ `764f544`（v0.1.703）  
环境：先在 Linux 开发机完成静态契约与 PWA 回归；随后在 macOS + Xcode 27.2 上完成编译与模拟器启动。本地一次性 PostgreSQL 17，库名 `invoice_local`，主机 `127.0.0.1`。未连接 `invoice_production`，未连接 `192.168.7.202`。未上传 App Store Connect。

## 1. 已执行并通过

| 检查 | 结果 |
| --- | --- |
| `python3 -m unittest tests.test_ios_app_contract -v` | 5 项通过 |
| `node --test tests/field_native_bridge.test.cjs` | 3 项通过 |
| `node --test tests/field_album_picker.test.cjs tests/field_success_notice.test.cjs` | 通过 |
| `node --check static/field-work.js` | 通过 |
| `node --check static/field-native-bridge.js` | 通过 |
| `NODE_PATH=... node scripts/check-design-tokens.cjs HEAD` | 通过 |
| `pytest tests/test_ios_app_contract.py tests/test_field_repair_recognition.py test_pwa_manifest.py` | 通过 |
| `pytest test_field_work.py` 中与登录、会话、权限、上传去重、台账读取相关的用例 | 大部分通过 |

iOS 契约测试确认：

- 存在可打开的 `ios/PPFieldAI.xcodeproj`
- 源码包含 AVFoundation、Background URLSession、Vision、Core Location、Keychain、Face ID、WKWebView、SQLite
- Info.plist 含相机、相册、定位、Face ID 说明
- 工程内无生产库地址或硬编码密钥
- 浏览器路径仍保留 `getUserMedia` 与 IndexedDB

## 2. 现场回归

在补上测试库缺失的 `0337-manufacturer-warranty-info.sql` 之后：

```text
pytest test_field_work.py test_pwa_manifest.py tests/test_ios_app_contract.py tests/test_field_repair_recognition.py
66 passed, 11 failed, 3 skipped
```

失败项与 `main` 对照后，下列用例在未改 iOS 代码的 `main` 上同样失败，属于基线问题，不是本次 iOS 改动引入：

- `test_invalid_coordinates_time_image_and_owner_rejected`
- `test_legacy_invalid_photo_id_is_repaired_idempotently`
- `test_offline_capture_date_compression_and_worker_stable_filename`
- `test_original_watermark_option_skips_system_overlay`
- `test_repair_device_fields_follow_group_confirmation`
- `test_repair_work_content_saves_without_completing`
- `test_selected_photo_can_keep_its_original_watermark`
- `test_system_photo_picker_uses_a_direct_native_input_click`
- `test_closeout_form_and_contract`

另外，`tests_pg.py` 当前会应用 0335、0336、0338、0339，但不会自动应用 0337。全新测试库需要手工补 0337，否则 `/api/field/session` 会因缺少 `manufacturers.warranty_years` 失败。

`tests/field_photo_kind_switch.test.cjs` 与 `tests/field_role_groups.test.cjs` 在 `main` 上已有失败，本次未改那些既有断言。

## 3. macOS Xcode 编译与模拟器

环境：Xcode 27.2，iOS Simulator `iPhone 27.2`。Scheme `PPFieldAI`，Bundle ID `com.prasinospower.fieldai`，Deployment Target 16.0。Team `GSG66467ML`，Automatic signing。`MARKETING_VERSION = 1.0`，`CURRENT_PROJECT_VERSION = 1`。`ITSAppUsesNonExemptEncryption = false`。

| 检查 | 结果 |
| --- | --- |
| `xcodebuild -scheme PPFieldAI -configuration Release -destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO clean build` | 通过 |
| `xcodebuild -scheme PPFieldAI -configuration Debug -destination 'platform=iOS Simulator,name=iPhone 27.2' build` | 通过 |
| 模拟器安装并启动 `com.prasinospower.fieldai` | 通过，进入登录页 |
| `xcodebuild test` | 工程没有 XCTest target，scheme 未配置 Test action |

## 4. 未在本环境执行

必须在 iPhone 真机上完成：

1. 真机安装、登录、Face ID、权限弹窗
2. 原生相机连拍、前后摄、闪光灯、对焦、变焦、横竖屏
3. 水印与 PWA 对照
4. 飞行模式拍照、杀进程、恢复网络后的后台补传与防重
5. Vision 识别铭牌号、集装箱号、位置号，以及后台 AI 兜底
6. 工单、台账、工时、日历、系统管理均在 App 内打开
7. TestFlight 安装

## 5. 遗留问题

- 原生相机目前由 PWA 快门触发；独立原生取景层已实现，但仍需真机核对与网页流程的衔接。
- Background URLSession 的进程恢复只能在真机验证。
- 历史目录 `ios-app/` 仍保留，不作为当前发布工程。
- 未合并 `main`，未部署生产，未上传 TestFlight。
