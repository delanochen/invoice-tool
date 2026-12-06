# Prasinos Power 业务管理平台

Prasinos Power 内部使用的 Flask 业务平台，整合客户、合同、工单、现场工作日报、员工报销、客户结算、发票、工资核算、人员资料和现场照片管理。

生产站点：`https://invoice.prasinospower.com`

## 主要功能

- 客户、站点、合同、项目和工单管理，支持工单日历、地图、状态和人员分配。
- 现场工作日报、客户费用结算、发票审核、附件、邮件发送、收款核销和 Excel/ZIP 导出。
- 员工报销支持代填，分别保存费用归属员工和实际提交人。
- 薪酬按员工等级计算标准、交通、加班和假期工资，并拆分自驾、随行、租车驾驶、餐费和报告补贴；按时长计算的自驾及随行车补统一使用交通时薪。
- 现场工作 PWA 使用员工账号登录，支持固定工单、拍照前定位、断网草稿、恢复上传、照片压缩和按工单/日期归档。
- 设备照片支持 Machine Number OCR，以及人工确认的位置号、集装箱号和水泵保险编号；水印显示站点、Technician、设备信息、时间、地址与坐标。
- 照片台账保留工单、施工员、实际拍摄账号、拍摄时间、水印时间、上传时间、位置和文件路径；设备维修清单按设备批次汇总并支持 Excel 导出。
- 删除无业务单据关联的工单时检查并二次确认照片目录，确认后同时清理照片；当月新工单优先补用空缺编号。
- 员工注册要求地址和手机号，并保存中文、英语或西班牙语交流偏好；短信验证需要另行配置服务商。
- 员工资料附件和证书查询；更完整的证书分类、人员评价、人员报表和短信功能正在逐步加入。
- 角色、菜单和操作权限覆盖管理员、经理、财务、内部员工、外部经理和外部员工。

## 生产部署

生产环境运行在 PVE 虚拟机中的 Debian：

```text
应用代码       /opt/invoice-tool
业务附件       /srv/invoice-tool/data
工单照片       /srv/invoice-tool/shared-photos
PostgreSQL卷    invoice-tool-postgresql-data
数据库备份     /srv/invoice-tool/backups/*.dump
容器端口       127.0.0.1:8088 → container:8000
公网入口       Cloudflare Tunnel → invoice.prasinospower.com
```

Docker Compose 由基础文件与 `deploy/docker-compose.postgresql.yml` 共同启动：

- `invoice-tool`：Flask/Gunicorn Web 应用。
- `invoice-tool-photo-worker`：照片整理、缩略图和重复文件处理。
- `invoice-tool-ai-interpret` / `invoice-tool-ai-review`：AI 附件解读与审核后台任务。
- `invoice-tool-postgres`：唯一数据库服务，仅连接内部 Docker 网络，不发布主机端口。
- `invoice-tool-cloudflared`：HTTPS 公网隧道，不直接暴露 Debian 的应用端口。

`invoice-tool-deploy.timer` 定期检查 GitHub `main` 分支。检测到新提交后，部署脚本会：

1. 使用 `pg_dump` 生成 PostgreSQL custom-format 备份并验证归档目录。
2. 将代码更新到指定 Git 提交。
3. 重新构建并启动容器。
4. 执行 HTTP 健康检查。
5. 健康检查失败时回滚代码并重新构建上一版本。

Debian 使用本仓库专用的 GitHub Deploy Key 拉取代码，不需要保存 GitHub 用户密码。

## 部署前安全基线与回滚

部署或迁移前，在当前部署工作区执行只读基线检查：

```bash
/bin/sh scripts/security-baseline.sh
```

脚本从自身位置推导项目目录，并优先使用环境变量、现有 `.env` 和 `docker-compose.yml`。它以只读方式核验 PostgreSQL 数据库名、运行角色、schema 版本、权限与外键状态，并检查 Git revision、Compose 配置、附件/照片目录及 Docker bind mount。输出区分 `PASS`、`WARNING` 和 `FAIL`；脚本不修改数据库、附件、`.env` 或容器配置。

部署或迁移前确认数据库与附件备份位置，并记录 Git revision。失败时恢复对应的代码 revision 和备份；在回滚验证完成前，不要删除旧目录或覆盖数据库。
## 配置与启动

复制环境变量示例并填写密钥：

```bash
cp .env.example .env
docker compose -f docker-compose.yml -f deploy/docker-compose.postgresql.yml up -d --build
```

主要环境变量：

```text
SECRET_KEY=
ADMIN_EMAIL=
ADMIN_PASSWORD=
CLOUDFLARE_TUNNEL_TOKEN=
POSTGRES_DATABASE=invoice_production
POSTGRES_VOLUME=invoice-tool-postgresql-data
POSTGRES_APP_ENV_FILE=/absolute/private/path/invoice-app.env
POSTGRES_OWNER_PASSWORD_FILE=/absolute/private/path/postgres-owner-password
DATA_HOST_DIR=/srv/invoice-tool/data
SHARED_PHOTOS_HOST_DIR=/srv/invoice-tool/shared-photos
GOOGLE_MAPS_BROWSER_API_KEY=
GOOGLE_GEOCODING_API_KEY=
```

SMTP、公司资料、水印时间调整密码和业务参数在系统设置页面维护。生产密钥只保存在 Debian 的 `.env`，不提交到 GitHub。

## 数据与照片

PostgreSQL 是生产、预发布、开发和测试的唯一数据库后端。数据库文件位于专用 Docker volume；业务附件和照片保存在 Debian 持久化目录。删除或重建应用容器不会删除数据库卷或 `/srv/invoice-tool` 中的业务文件。

数据库连接、迁移、备份恢复和测试隔离约束见 [`docs/database-architecture.md`](docs/database-architecture.md)。

现场照片保存结构：

```text
/srv/invoice-tool/shared-photos/
  工单编号/
    pictures/
      YYYY-MM-DD/
        YYYYMMDD_HHMMSS-u员工ID-照片UUID.jpg
```

照片先在手机 IndexedDB 中保存为待上传草稿，点击完成后上传。锁屏、关闭页面或断网时上传可能暂停，重新打开 PWA 并联网后可以继续。

## 历史说明

当前生产环境为 Debian `/opt` + `/srv` 架构，运行时不支持 SQLite 或旧 NAS 部署路径。`CHANGELOG.md` 与 PostgreSQL 切换记录保留历史事实，不代表仍可选择旧数据库后端。
## 地图

未配置 Google Maps 密钥时，系统使用 OpenStreetMap、U.S. Census Geocoder 和 Nominatim。配置浏览器及 Geocoding API Key 后，工单地图切换到 Google 地图。

## 验证

```bash
python -m pytest -q
```

数据库测试使用本机或 CI 的一次性 PostgreSQL（`INVOICE_TEST_DATABASE_URL`）。测试守卫拒绝数据库名 `invoice_production`，也拒绝主机 `192.168.7.202`。测试覆盖权限、审批、工单、报销、结算、工资、照片上传、离线元数据、归档和自动部署安全检查。PWA 相机、定位和主屏幕安装仍需在 iPhone/Android 真机上验证。

现场工作实现细节见 [`FIELD_WORK.md`](FIELD_WORK.md)。
