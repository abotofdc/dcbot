# dcbot

一个面向多领域代打/交易场景的 Discord Bot，采用分层架构（Presentation / Domain / Infrastructure）组织交互层、业务逻辑和基础设施，并内置一个进程内 Web 管理面板。

## 项目简介

项目已实现完整的交易闭环：用户通过斜杠指令打开主菜单，在不同业务领域/类型的频道下发布挂单（WTB/WTS），其他用户应单后自动创建私密工单频道进行磋商，双方确认后工单关闭并写入交易信用统计。账户、权限、VIP 限额、i18n 多语言、定时巡检、管理后台等配套能力均已落地。

## 已实现功能

* Discord 斜杠指令：`/ping`、`/menu`、`/account`、`/review`、`/donation_panel`（管理员）
* 主菜单面板：市场入口、账户入口、交易记录入口
* 账户面板：用户名、注册时间、交易/挂单限额用量、VIP 等级、权限状态、语言切换
* 语言自动检测：Discord 客户端语言与账户语言不一致时弹出切换提示
* 挂单子系统：按业务领域 × 业务类型 × 交易意图三维频道树发布/编辑/下架挂单，支持每日/每月/并发限额、去重校验、编辑次数限制、到期自动失效
* 工单子系统：应单后创建私密频道、聊天记录实时归档、双方评分与评论、双方确认后关闭、争议标记/取消、超时自动关闭并兜底评分
* 信用统计：按用户 × 领域 × 类型记录 1-5 星分布与总评分，供 `/review` 查询
* VIP 等级体系：VIP_0 ~ VIP_7 共 8 级，不同等级对应不同挂单/交易限额（见 [domain/vip/policy.py](dcbot/domain/vip/policy.py)）
* 定时巡检总线：FAST/NORMAL/SLOW 三频段任务调度，处理过期回收、孤频道/孤消息清理等
* SQLite（可替换为任意 SQLAlchemy 异步后端）异步持久化，启动时自动建表
* 进程内管理 Web 面板：只读查询、关键写操作、工单聊天记录导出

## 当前开发状态

以下能力仍是最小化/占位实现：

* 捐赠系统（[domain/donation/service.py](dcbot/domain/donation/service.py)）：目前只负责初始化一个只读的捐赠频道并渲染 VIP 门槛展示，尚未实现捐赠流水的记录与校验，`total_donated` 需人工/外部方式写入
* VIP 等级目前只有静态策略定义（[domain/vip/policy.py](dcbot/domain/vip/policy.py)），没有独立的自动升降级 service，相关判断分散在各业务 service 中

## 软件架构

```text
+-----------------------------------------------------------------------------------+
|                         1. 交互与展示层 (Presentation)                             |
|                                                                                   |
|  +-----------------------------------+   +-------------------------------------+  |
|  | Discord Slash Commands            |   | UI Panel                            |  |
|  | (Controller - 路由与请求处理)       |   | (View/Modal - 面板与按钮)            |  |
|  +-----------------------------------+   +-------------------------------------+  |
+-----------------------------------------------------------------------------------+
                                         │
                             [依赖 / 接口调用 - DTO]
                                         │
+-----------------------------------------------------------------------------------+
|                   2. 交易业务领域层 (Domain)                                       |
|                        *纯业务逻辑，无 Discord API 依赖*                           |
|                                                                                   |
|  +------------------------+   +------------------------+   +--------------------+ |
|  | 挂单子系统              |   | 工单子系统              |   | 捐赠子系统 (占位)    | |
|  | (Listing Service)      |   | (Ticket Service)       |   | (Donation Service) | |
|  +------------------------+   +------------------------+   +--------------------+ |
|                                                                                   |
|  +------------------------+                                                       |
|  | VIP 策略                |                                                       |
|  | (vip/policy.py)        |                                                       |
|  +------------------------+                                                       |
+-----------------------------------------------------------------------------------+
                                         │
                           [领域事件 / 领域接口声明]
                                         │
+-----------------------------------------------------------------------------------+
|                      3. 基础支撑与设施层 (Infrastructure)                           |
|                                                                                   |
|  +----------------------------------+   +--------------------------------------+  |
|  |     Discord 频道适配器            |   |      鉴权/用户服务                    |  |
|  | (channel/service.py)             |   | (auth/service.py)                    |  |
|  +----------------------------------+   +--------------------------------------+  |
|  |      本地化/i18n服务              |   |       文件存储服务                    |  |
|  | (i18n/service.py)                |   | (file_storage/service.py)            |  |
|  +----------------------------------+   +--------------------------------------+  |
|  |      数据库与持久化                                                            |
|  | (persistence/database.py, models.py, repositories.py)                       |  |
|  +-------------------------------------------------------------------------------+
+-----------------------------------------------------------------------------------+

                          [应用层 - 定时巡检总线]
                   application/sync.py + controller/schedule.py
                          FAST / NORMAL / SLOW 三频段

                          [旁路模块 - 管理后台]
                   admin/service.py + admin/web.py (aiohttp)
```

## 模块说明

### 交互与展示层

只负责接收用户操作并渲染 Discord 视图，不直接写业务规则。

* [presentation/controller/general.py](dcbot/presentation/controller/general.py)：`/ping`、`/menu`
* [presentation/controller/account.py](dcbot/presentation/controller/account.py)：`/account`、`/review`
* [presentation/controller/admin.py](dcbot/presentation/controller/admin.py)：`/donation_panel`（管理员专用）
* [presentation/controller/listing.py](dcbot/presentation/controller/listing.py)：挂单发布/交互的事件路由
* [presentation/controller/ticket.py](dcbot/presentation/controller/ticket.py)：工单创建/交互的事件路由
* [presentation/controller/schedule.py](dcbot/presentation/controller/schedule.py)：FAST/NORMAL/SLOW 定时任务入口（详见 [docs/schedule-controller.md](docs/schedule-controller.md)）
* [presentation/ui/panel/](dcbot/presentation/ui/panel/)：主菜单、账户、挂单、工单、评价、捐赠、语言检测等各个面板与按钮/模态框

### 交易业务领域层

承载交易核心规则与状态流转，不依赖 Discord API。

* [domain/listing/service.py](dcbot/domain/listing/service.py)：挂单的创建、编辑、下架、过期、巡检与消息重建
* [domain/ticket/service.py](dcbot/domain/ticket/service.py)：工单的创建、评分、关闭、争议、超时兜底与巡检
* [domain/donation/service.py](dcbot/domain/donation/service.py)：捐赠频道初始化与门槛展示（占位）
* [domain/vip/policy.py](dcbot/domain/vip/policy.py)：VIP 等级与限额策略定义

### 基础支撑与设施层

封装 Discord API、语言资源、数据库与账户数据。

* [infrastructure/auth/service.py](dcbot/infrastructure/auth/service.py)：用户记录、权限、语言偏好、限额查询
* [infrastructure/channel/service.py](dcbot/infrastructure/channel/service.py)：Discord 频道/分类的创建、查找与清理
* [infrastructure/file_storage/service.py](dcbot/infrastructure/file_storage/service.py)：附件下载与本地存储
* [infrastructure/i18n/service.py](dcbot/infrastructure/i18n/service.py)：多语言 JSON 文案读取与占位符替换
* [infrastructure/persistence/database.py](dcbot/infrastructure/persistence/database.py)：异步数据库连接与建表
* [infrastructure/persistence/models.py](dcbot/infrastructure/persistence/models.py)：ORM 数据模型
* [infrastructure/persistence/repositories.py](dcbot/infrastructure/persistence/repositories.py)：数据访问层

### 应用层

* [application/sync.py](dcbot/application/sync.py)：任务总线，各 domain service 向其注册巡检任务，按 FAST/NORMAL/SLOW 频段调度

### 管理后台

* [admin/service.py](dcbot/admin/service.py)：只读查询与写操作的业务封装（复用 domain/service，不直接拼 SQL）
* [admin/web.py](dcbot/admin/web.py)：基于 aiohttp 的 HTTP API 与静态面板页面（[admin/panel.html](dcbot/admin/panel.html)）
* [admin/export.py](dcbot/admin/export.py)：工单聊天记录导出为静态网页 + 附件 zip（模板见 [admin/chat_export.html](dcbot/admin/chat_export.html)）

### 公共工具

* [common/types.py](dcbot/common/types.py)：领域共享的枚举/类型定义
* [common/dc_formatter.py](dcbot/common/dc_formatter.py)：Discord 展示文本格式化
* [common/dc_reply.py](dcbot/common/dc_reply.py)：统一的交互响应封装

## 数据模型

当前数据库包含以下核心表（定义见 [infrastructure/persistence/models.py](dcbot/infrastructure/persistence/models.py)）：

* `users`：用户基础信息、语言、交易/挂单限额（日/月/并发）、捐赠额、VIP 等级、权限、封禁状态
* `user_trade_reviews`：按 `(user_id, trade_domain, trade_type)` 维度统计 1-5 星分布与总评分
* `listings`：挂单信息（业务领域/类型/意图、价格、数量、支付方式、频道与消息 ID、有效期、编辑次数等）
* `tickets`：工单信息（双方 ID、监管管理员、业务快照、双方评分/评论、关闭/争议状态、聊天记录归档、TTL）

## 斜杠指令

* `/ping`：检查 Bot 是否在线
* `/menu`：打开主菜单
* `/account`：查看/编辑账户信息
* `/review`：查看交易信用记录
* `/donation_panel`：生成捐赠面板（仅管理员可用）

挂单与工单的创建/交互均通过主菜单与面板按钮触发，没有单独的斜杠指令入口。

## 本地化

多语言文案文件位于 [infrastructure/i18n/locales](dcbot/infrastructure/i18n/locales)，当前支持：

* `en-US`
* `zh-CN`

文案采用 JSON 嵌套键组织，支持占位符替换（如 `{username}`、`{language}`）。

## 启动方式

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置文件

首次启动时会按以下优先级查找配置文件：

1. `/etc/dc_bot/dc_bot.json`（容器/Linux 系统路径）
2. `./dc_bot.json`（当前工作目录）

若都不存在，程序会自动生成一个默认配置文件。参考模板见 [dc_bot_container_example.json](dc_bot_container_example.json)：

```json
{
    "discord_bot_token": "YOUR_BOT_TOKEN",
    "database_url": "sqlite+aiosqlite:///./dcbot.db",
    "proxy_url": "",
    "guild_id": 123456789012345678,
    "admin_ids": [],
    "file_storage_path": "./file_storage",
    "error_placeholder": "error.png",
    "ticket_ttl_minutes": 10080,
    "dry_run": false,
    "admin_panel_enabled": true,
    "admin_panel_host": "0.0.0.0",
    "admin_panel_port": 8888,
    "admin_panel_token": ""
}
```

字段说明：

* `discord_bot_token`：Discord Bot Token
* `database_url`：SQLAlchemy 异步数据库连接串，默认使用 SQLite
* `proxy_url`：可选代理地址
* `guild_id`：需要同步斜杠指令的服务器 ID
* `admin_ids`：管理员 Discord User ID 列表，这些用户会被赋予管理员权限
* `file_storage_path`：附件与聊天归档的本地存储根目录
* `error_placeholder`：出错时使用的占位图片文件名
* `ticket_ttl_minutes`：工单自动关闭的超时时间（分钟）
* `dry_run`：巡检任务的演练模式，`true` 时只计算差异不实际执行变更
* `admin_panel_enabled`：是否启用进程内管理面板
* `admin_panel_host` / `admin_panel_port`：管理面板监听地址与端口
* `admin_panel_token`：管理面板访问 token；留空时启动会生成随机 token 并打印到日志（重启会变化，建议写死）

### 3. 启动 Bot

```bash
python -m dcbot.main
```

或者直接运行：

```bash
python dcbot/main.py
```

容器化部署示例：

```bash
docker run -itd --net=host --restart=always -v D:\docker_mapped\dcbot\data:/data -v D:\docker_mapped\dcbot\conf:/etc/dc_bot --name dcbot dcbot-x86_64:0.0.1
```

## 管理面板

进程内管理面板随 Bot 一起启动（与 Bot 共享同一个 asyncio 事件循环与数据库引擎，不存在跨进程 SQLite 锁问题），默认监听 `admin_panel_host:admin_panel_port`（如 `http://0.0.0.0:8888`）。

访问方式：打开面板页面，在顶部填入 token 后保存（token 会存进浏览器 localStorage，通过 `X-Admin-Token` 请求头鉴权）。

已实现：

* 只读：用户列表/详情（含业务信用统计）、挂单列表/详情、工单列表/详情（含聊天归档）、业务信用统计列表（支持按用户/领域/类型筛选）
* 导出：已完结工单可一键导出聊天记录，生成含静态网页（文字/图片/视频）与附件的 zip 压缩包，解压后本地即可查看
* 高频写：封禁/解封用户、修改 VIP 等级、强制下架挂单、强制关闭工单

> 写操作全部复用 domain/service 业务逻辑，不直接拼 SQL。

## 项目结构

```text
dcbot/
    admin/          管理后台服务与 Web API
    application/    应用层（定时巡检总线）
    common/         公共类型与格式化工具
    domain/         交易领域逻辑（listing / ticket / donation / vip）
    infrastructure/ 基础设施实现（auth / channel / file_storage / i18n / persistence）
    presentation/   Discord 指令与 UI 面板
docs/             设计文档
tools/            辅助脚本
```

## 开发备注

* 主入口在 [dcbot/main.py](dcbot/main.py)，负责装配各层服务、挂载 Controller 并启动 Bot
* 启动时会自动初始化数据库表结构
* 账户记录会在用户首次使用 Bot 时自动创建
* 当前文档以现有代码为准，捐赠流水与 VIP 自动升降级逻辑尚未完整落地

## 许可证

未单独声明许可证，若你后续需要发布到公共仓库，建议补充 LICENSE 文件。

