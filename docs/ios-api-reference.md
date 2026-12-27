# PP Field AI iOS API 参考

iOS App 复用现有 Flask 接口，不新增独立业务后台。除登录页外，现场接口均使用会话 Cookie。写操作另需 `X-Field-Token`。

基址由 App 内配置的服务器地址决定，例如 `https://invoice.example.com`。禁止在客户端写入密码或 API 密钥。

## 1. 认证

### `GET /login`

返回登录页。App 优先使用原生登录表单，不把登录流程交给 Safari。

### `POST /login`

`Content-Type: application/x-www-form-urlencoded`

| 字段 | 说明 |
| --- | --- |
| `email` | 登录邮箱，大小写不敏感 |
| `password` | 密码 |
| `language` | 可选，`zh` / `en` / `es` |

成功：`302`，`Set-Cookie` 写入会话，`session.permanent` 为 30 天。  
失败：仍返回登录页，页面含错误提示。账号未启用时提示等待批准。

App 根据响应是否建立会话、以及随后 `GET /api/field/session` 是否返回 200 判断登录结果。

### `GET /logout`

清除会话并保留语言，回到登录页。App 同时清除 Keychain 中的会话材料。

### `POST /language`

字段：`language`、`next`。

## 2. 现场会话

### `GET /api/field/session`

成功示例字段：

```json
{
  "user": {"id": 1, "name": "张三"},
  "csrf": "token",
  "technicians": [{"id": 1, "name": "张三"}],
  "orders": [],
  "version": "0.1.703",
  "ledger_orders": [],
  "can_capture": true,
  "create_order_url": "/service-orders/new",
  "distance_limit": 500
}
```

- `401`：未登录。
- `403`：无现场工作权限。
- 响应头含 `X-Field-Version`，`Cache-Control: no-store, private`。

后续写请求必须带：

```http
X-Field-Token: <csrf>
Cookie: <session>
```

## 3. 照片标签

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/field/photo-tags` | `{tags:[{id,label,active,last_used_at}]}` |
| POST | `/api/field/photo-tags` | JSON `{label}` 或 `{labels:[...]}`，单条最长 20 字 |
| PATCH | `/api/field/photo-tags/<id>` | JSON `{label}`，重名 409 |
| DELETE | `/api/field/photo-tags/<id>` | 停用标签 |
| POST | `/api/field/photo-tags/<id>/restore` | 恢复标签 |

拍照时最多选择 5 个标签。

## 4. 水印时间密码

### `POST /api/field/verify-watermark-password`

JSON `{password}`。与系统设置中的 `field_watermark_time_password` 比较。未配置或错误返回 403。

## 5. 照片上传

### `POST /api/field/photos`

`multipart/form-data`，文件字段名 `photo`，最大 40MB。需要 `service_reports.create`。

| 字段 | 说明 |
| --- | --- |
| `client_id` | 32 位十六进制；否则服务器按用户、工单、时间、批次和摘要重算 |
| `order_id` | 工单 ID |
| `captured_at` | ISO8601，必须带时区 |
| `watermark_at` | 水印显示时间 |
| `timezone_name` | IANA 时区 |
| `latitude` / `longitude` / `accuracy` | 定位 |
| `source` | `camera` 或 `file` |
| `watermark_source` | `system` 或 `original` |
| `watermark_opt_out` | 仅选图可为 `true`；现场拍摄必须为 `false` |
| `location_verified` | 拍照必须通过位置检查 |
| `note` / `tags` | 备注与标签 |
| `equipment_number` / `equipment_model` | 铭牌号与型号 |
| `position_number` / `container_number` | 位置号、集装箱号 |
| `pump_fuse_numbers` | 水泵保险编号 |
| `equipment_session` | 维修记录 ID |
| `batch_id` | 本组照片批次 |
| `repair_phase` | `before` / `after` |
| `photo_type` | `equipment` / `general` / `legacy` / `arrival` / `departure` / `safety` |
| `no_equipment_number` | `true` / `false` |
| `technician_user_id` | 施工员 |
| `location_note` | 位置确认说明 |
| `fault_note` / `work_content` | 故障与工作内容 |
| `filename_time` | 相机文件名时间 |
| `manual_capture_date` | 选图无法识别日期时补填 |
| `awaiting_watermark` / `client_watermarked` / `photo_role` | 水印状态 |

成功：

```json
{"ok": true, "id": 123, "capture_date": "2026-12-27", "capture_date_source": "camera"}
```

重复且内容相同：`{"ok": true, "id": 123, "duplicate": true}`。  
相同 `client_id` 不同内容或不同工单：409。  
需要补拍摄日期：`needs_capture_date: true`。

iOS 后台上传必须复用同一 `client_id`，以便回执丢失后安全重试。

### `POST /api/field/photos/rewatermark`

JSON：`batch_id`、设备字段、可选 `watermark_start`。按组重绘水印。

## 6. 设备识别

### `POST /api/field/recognize-equipment`

`multipart/form-data`，字段 `photo`，最大 10MB。可选 `mode`：

| mode | 结果 |
| --- | --- |
| 省略 | 铭牌：`candidates[]`、`equipment_model`、`source` |
| `container` | `container_number`、`check_digit_ok`、`candidates` |
| `position` | `position_number` |
| `controller_fault` | `fault_text` |

iOS 先用 Vision 本地识别。本地结果不足或模式为手操器故障时，再调用本接口。员工必须确认后才能写入设备会话。

## 7. 维修记录

### `GET /api/field/orders/<order_id>/repair-records`

返回该工单未完成维修 `{rows:[...]}`。记录属于工单，中途换人仍可见。

### `POST /api/field/orders/<order_id>/repair-records`

JSON 动作：

- 默认创建：`equipment_number`、`equipment_model`、`position_number`、`container_number`、`fault`、`job_mode`、`no_equipment_number`
- `update_device` / `save_work` / `complete` / `delete_pending`

`job_mode`：`batch` 为批量整改，`repair` 为故障维修。

## 8. 维修日报

| 方法 | 路径 |
| --- | --- |
| GET | `/api/field/orders/<id>/chiller-reports?date=&latest=1` |
| POST | `/api/field/orders/<id>/chiller-reports/export-jobs` |
| GET | `/api/field/chiller-report-export-jobs/<job_id>` |
| GET | `/api/field/chiller-report-export-jobs/<job_id>/download` |

导出任务 JSON：`{date, language}`，`language` 为 `english` 或 `original`。

## 9. 照片台账

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/field/photos` | 筛选查询，最多 2001 行 |
| GET | `/field/photos/<id>` | 预览，`thumb=1` 为缩略图 |
| GET | `/api/field/photos.xlsx` | 导出 |
| GET/POST | `/api/field/photos.zip` | 打包下载 |
| POST | `/api/field/photos/delete` | JSON `{token}` |
| POST | `/api/field/photos/<id>/type` | JSON `{photo_type}` |

读取范围沿用工单访问规则。

## 10. 维修清单

| 方法 | 路径 |
| --- | --- |
| GET | `/reports/field-repairs` |
| GET | `/api/field/repairs.xlsx` |
| POST | `/api/field/repairs/text` |
| GET | `/api/field/repairs/order/<order_id>?date=` |
| POST | `/api/field/repairs/delete` |
| POST | `/api/field/repairs/record/delete` |

## 11. 建单申请

### `POST /api/field/order-request`

JSON `{detail}`。无对应工单且无建单权限时使用，需要联网。

## 12. App 内打开的页面

| 页面 | 路径 |
| --- | --- |
| 现场工作 | `/field/` |
| 照片标签 | `/field/#profile/photo-tags` |
| 系统设置 | `/field/#profile/settings` |
| 系统管理 | `/field/#profile/management`、`/workspace?source=field` |
| 工单 | `/service-orders`、`/service-orders/<id>` |
| 我的工时 | `/reports/labor-hours` |
| 我的日历 | `/service-orders/calendar` |
| 照片台账后台 | `/reports/field-photos` |
| Field AI | `/field-ai` |

`tel:`、`mailto:`、地图链接可交给系统。其余 `http/https` 业务页留在 WKWebView。

## 13. 错误处理约定

- 网络失败：保留本机草稿，不删除文件。
- `401`：暂停上传，提示重新登录。
- `403`：权限或 Token 失效，保留草稿。
- `409`：停止该张自动重试，提示人工处理，避免覆盖。
- 账号切换：只上传当前 `user_id` 的队列。
