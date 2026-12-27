# PP Field AI iOS

本目录是 PP Field AI 的原生 iOS 工程。业务、账号、权限和归档仍由现有 Flask 服务提供。历史套壳代码留在 `ios-app/`，不要把它当作当前发布工程。

## 打开与编译

需要 macOS 14+、Xcode 15+。

```sh
cd ios
open PPFieldAI.xcodeproj
```

如需用 XcodeGen 重建：

```sh
brew install xcodegen
cd ios
xcodegen generate
```

或：

```sh
python3 ios/scripts/generate_xcodeproj.py
```

1. 工程已使用 Automatic signing，Team ID 为 `GSG66467ML`。如需本机覆盖，可复制 `Config/Signing.xcconfig.example` 为 `Config/Signing.xcconfig`。
2. 在 Xcode 中选择 Signing & Capabilities，确认 Bundle ID `com.prasinospower.fieldai`。
3. 用测试服务器地址登录，不要把生产密码写进工程。

## 架构

- SwiftUI 负责登录、导航、相机、相册、离线队列。
- WKWebView 打开现有 `/field/` 与后台业务页。
- `static/field-native-bridge.js` 只在 App 内生效，浏览器和主屏幕 PWA 保持原行为。

详细计划见 `docs/ios-development-plan.md`，接口见 `docs/ios-api-reference.md`，分发见 `docs/ios-release-testflight.md`。
