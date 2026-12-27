# PP Field AI TestFlight 与 Unlisted App 准备

本文只说明打包与分发准备，不执行生产部署，也不提交 App Store 审核。

## 1. 账号与标识

- Apple Developer Program 团队：Individual，Team ID `GSG66467ML`。
- Bundle ID：`com.prasinospower.fieldai`。
- 显示名称：PP Field AI。
- 版本号：`MARKETING_VERSION = 1.0`，`CURRENT_PROJECT_VERSION = 1`。

复制 `ios/Config/Signing.xcconfig.example` 后在本机填写 Team，不要把证书、私钥或配置文件提交到仓库。

## 2. 权限与隐私

`Info.plist` 已包含：

- 相机 `NSCameraUsageDescription`
- 相册读取 `NSPhotoLibraryUsageDescription`
- 相册写入 `NSPhotoLibraryAddUsageDescription`
- 使用期间定位 `NSLocationWhenInUseUsageDescription`
- Face ID `NSFaceIDUsageDescription`
- 本地网络 `NSLocalNetworkUsageDescription`

`PrivacyInfo.xcprivacy` 声明位置、照片和邮箱仅用于 App 功能，不做追踪。

后台上传使用 Background URLSession。`UIBackgroundModes` 含 `fetch` 与 `processing`，任务标识为 `com.prasinospower.fieldai.upload`。

出口合规：`Info.plist` 设置 `ITSAppUsesNonExemptEncryption` 为 `false`。App 只使用 HTTPS，按 Apple 问卷申报标准加密豁免。

## 3. TestFlight 步骤

1. 在 Xcode 选择 Any iOS Device，Archive。
2. Organizer 中 Distribute App → App Store Connect → Upload。
3. 在 App Store Connect 创建 App 记录，填写隐私问卷与出口合规。
4. 处理完构建后，添加内部测试员。内部测试通常无需完整审核。
5. 真机安装 TestFlight，使用**测试服务器**账号验证登录、拍照、离线补传和权限弹窗。
6. 不要把 TestFlight 构建指向未授权的生产写操作；现场试跑需单独获得授权。

## 4. Unlisted App

内部试跑稳定后，如需通过链接分发而不公开搜索：

1. 在 App Store Connect 选择 Unlisted App 分发。
2. 准备审核说明：企业内部现场维修工具，账号由公司发放。
3. 提供演示账号与测试服务器，不要提供生产管理员密码。
4. 审核备注写明相机、定位、相册、Face ID 的现场用途。

## 5. 真机验收清单

- 登录、账号停用、Face ID 解锁、退出登录。
- 相机连拍、前后摄、闪光灯、对焦、变焦、横竖屏。
- 标签多选与新增，水印内容与 PWA 对照。
- 飞行模式拍照后恢复网络，确认补传且无重复照片。
- 杀掉 App 后草稿仍在。
- 工单、台账、工时、日历、系统管理均在 App 内打开。
- 中英文系统语言下界面无混用未翻译文案。

## 6. 禁止事项

- 不在客户端写入 API 密钥、数据库密码或 `SECRET_KEY`。
- 不连接 `invoice_production` 或 `192.168.7.202` 做开发测试。
- 不把本分支合并到 `main`，除非负责人另行决定。
