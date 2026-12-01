# ScheduleController 与 SyncService（任务总线）设计

> 状态：设计稿（待评审）
> 关联代码：`dcbot/presentation/controller/schedule.py`（当前为占位骨架）

## 1. 背景与目标

`ScheduleController` 负责「数据库 ↔ Discord」之间的状态对账与巡检，具体三件事：

1. **删除**：DC 上有消息，但数据库里该记录已过期 / 不存在 → 删掉 DC 上的消息。
2. **重发**：数据库里有记录，但 DC 上找不到对应消息/频道 → 重发（重建）。
3. **过期**：巡视数据库，把超过有效期的记录置为「非活跃」等新状态。

这些动作触摸的「数据 / 记录 / DC 频道」都不属于调度器本身，调度器更像一根**公共总线**：它只负责「什么时候跑、跑谁」，不负责「怎么跑」。

### 非目标（Non-goals）

- 总线**不承载任何业务规则**：什么算过期、怎么渲染 embed、怎么归档 ticket，都不在总线里。
- 总线**不做重试/死信判定**：那是任务内部（各服务自己）的事，总线只记录成败。

## 2. 设计原则

1. **总线与业务解耦**：`SyncService` 只认识「无参 async 可调用对象」，不知道它到底干了什么。
2. **服务主动注册**：各领域服务把自己需要巡检的任务主动 `register` 进总线，总线被动持有。
3. **按频段（Band）调度**：任务只声明「我属于哪个频段」，具体间隔由频段统一决定。
4. **错误隔离**：总线对任务做 `try/except`，单任务失败不影响同频段其他任务；记录内隔离由任务内部负责。
5. **幂等收敛**：反复运行最终收敛到一致状态，不「删了又重发」振荡。

## 3. 总体结构

```text
+---------------------------------------------------------------------------+
|  Presentation                                                              |
|  ScheduleController（时钟）                                                 |
|    · 每个 Band 起一个 tasks.loop                                            |
|    · wait_until_ready() 后开始                                              |
|    · 调用 sync.run(band)，只负责记录日志/报告                                |
+------------------------------------+--------------------------------------+
                                     | run(band)
                                     v
+---------------------------------------------------------------------------+
|  application/sync.py —— SyncService（任务总线，零业务依赖）                   |
|    register(fn, *, band, name)                                            |
|    run(band) -> BandReport                                                 |
|    内部：一张 {Band: [RegisteredTask]} 的表，逐个 await，捕获异常              |
+------------------------------------+--------------------------------------+
         ^ register(...)              ^ register(...)
         |                            |
+--------+----------+    +------------+--------+
| ListingService     |    | TicketService       |   （domain 层，业务规则所在地）
|  register_sync_tasks|    |  register_sync_tasks|
+--------------------+    +---------------------+
```

- `SyncService` 不依赖 `discord`、不依赖任何领域服务，只依赖 `typing` / `collections` / `logging`。
- `ScheduleController` 是唯一知道「频段 → 间隔」并拥有 Discord 定时循环的地方。
- 领域服务持有业务规则，并通过 `register_sync_tasks(bus)` 把自己需要巡检的任务塞进总线。

## 4. SyncService：任务注册总线

### 4.1 API

```python
# dcbot/application/sync.py
from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Awaitable, Callable

logger = logging.getLogger(__name__)


class Band(str, Enum):
    """频段：只表示「多久跑一次」，不含业务含义。"""
    FAST = "fast"        # 高频：纯 DB 状态迁移（便宜）
    NORMAL = "normal"    # 中频：触达 Discord 的对账（受限流）
    SLOW = "slow"        # 低频：频道历史扫描（昂贵）


# 总线对任务的唯一要求：一个无参 async 可调用对象。
# 它不关心任务访问了什么、做了什么、返回了什么。
TaskFn = Callable[[], Awaitable[None]]


@dataclass
class RegisteredTask:
    name: str
    band: Band
    fn: TaskFn


@dataclass
class TaskResult:
    name: str
    status: str          # "ok" | "failed"
    error: str = ""


@dataclass
class BandReport:
    band: Band
    started_at: datetime
    finished_at: datetime
    results: list[TaskResult] = field(default_factory=list)

    @property
    def ok(self) -> int:
        return sum(1 for r in self.results if r.status == "ok")

    @property
    def failed(self) -> int:
        return sum(1 for r in self.results if r.status == "failed")


class SyncService:
    """任务注册总线：只负责「按时运行注册进来的任务」，不关心任务语义。"""

    def __init__(self) -> None:
        self._tasks: dict[Band, list[RegisteredTask]] = defaultdict(list)

    def register(self, fn: TaskFn, *, band: Band, name: str) -> None:
        """服务主动塞入自己的任务。同名任务后注册的覆盖先注册的。"""
        self._tasks[band] = [t for t in self._tasks[band] if t.name != name]
        self._tasks[band].append(RegisteredTask(name=name, band=band, fn=fn))

    async def run(self, band: Band) -> BandReport:
        """运行某个频段下的所有任务，逐个 await，隔离异常。"""
        report = BandReport(band=band, started_at=datetime.now(timezone.utc))
        for task in list(self._tasks[band]):
            try:
                await task.fn()
                report.results.append(TaskResult(name=task.name, status="ok"))
            except Exception as e:  # 总线只记录与隔离，不做重试/死信判定
                logger.exception("sync task failed: band=%s task=%s", band.value, task.name)
                report.results.append(TaskResult(name=task.name, status="failed", error=str(e)))
        report.finished_at = datetime.now(timezone.utc)
        return report
```

### 4.2 频段（Band）

| Band | 建议间隔 | 承载的任务 | 说明 |
|---|---|---|---|
| `FAST` | 1–2 分钟 | `listing.expire` | 纯 DB，几乎零成本 |
| `NORMAL` | 5–15 分钟 | `listing.reconcile`、`ticket.reconcile` | 触达 Discord，受限流 |
| `SLOW` | 每小时（可调） | `listing.orphan_scan` | 频道历史扫描，昂贵 |

> 间隔是 `ScheduleController` 的常量（后续可移入 `Config`），总线本身不关心间隔。

### 4.3 总线「不知道」什么

- 不知道任务是挂单还是工单，不知道它写了哪个表、删了哪个频道。
- 不知道异常是「瞬时可重试」还是「永久失败」——这些语义由任务内部自行消化（比如任务内部捕获 429 后直接 `return`，下一轮再跑）。
- 不做 `dry_run`、不做限流：这些是各服务在构建闭包时自己读配置、自己闭包捕获的。

## 5. 注册与装配流程

每个领域服务暴露 `register_sync_tasks(bus)`，在组装处（`build_bot`）统一触发一次：

```python
# domain/listing/service.py
def register_sync_tasks(self, bus: "SyncService") -> None:
    bus.register(self._expire_pass,      band=Band.FAST,   name="listing.expire")
    bus.register(self._reconcile_pass,   band=Band.NORMAL, name="listing.reconcile")
    bus.register(self._orphan_scan,      band=Band.SLOW,   name="listing.orphan_scan")

# domain/ticket/service.py
def register_sync_tasks(self, bus: "SyncService") -> None:
    bus.register(self._reconcile_pass,   band=Band.NORMAL, name="ticket.reconcile")
```

```python
# dcbot/main.py —— build_bot 内（组装点）
from dcbot.application.sync import SyncService, Band

sync_service = SyncService()
listing_service.register_sync_tasks(sync_service)
ticket_service.register_sync_tasks(sync_service)

schedule_controller = ScheduleController(bot=bot, sync_service=sync_service)
await bot.add_cog(schedule_controller)
```

`ScheduleController` 只做「定时 + 跑总线 + 记日志」：

```python
# dcbot/presentation/controller/schedule.py
from discord.ext import tasks
from dcbot.application.sync import Band, SyncService

class ScheduleController(commands.Cog):
    INTERVALS = {Band.FAST: 1, Band.NORMAL: 10, Band.SLOW: 60}  # 分钟，占位可调

    def __init__(self, bot: commands.Bot, sync_service: SyncService):
        self.bot = bot
        self._sync = sync_service
        self._fast_loop.start()
        self._normal_loop.start()
        self._slow_loop.start()

    async def cog_unload(self):
        self._fast_loop.cancel()
        self._normal_loop.cancel()
        self._slow_loop.cancel()

    @tasks.loop(minutes=INTERVALS[Band.FAST])
    async def _fast_loop(self):
        await self.bot.wait_until_ready()
        await self._sync.run(Band.FAST)      # 报告可在此打印/落日志

    @tasks.loop(minutes=INTERVALS[Band.NORMAL])
    async def _normal_loop(self):
        await self.bot.wait_until_ready()
        await self._sync.run(Band.NORMAL)

    @tasks.loop(minutes=INTERVALS[Band.SLOW])
    async def _slow_loop(self):
        await self.bot.wait_until_ready()
        await self._sync.run(Band.SLOW)
```

> 说明：`tasks.loop` 会在上一次迭代结束前不重复触发，天然避免同一频段内并发重入。若担心两个 Band 同时触达 Discord 相互抢配额，可给 `NORMAL`/`SLOW` 任务共享一个 `asyncio.Semaphore`（在任务闭包内、或复用 `ChannelAdaptor` 已有的节流锁）。

## 6. 各服务注册的任务（三遍扫描）

业务规则全部写在服务的私有方法里，总线看不见。

### 6.1 `listing.expire`（FAST，纯 DB）

```python
async def _expire_pass(self) -> None:
    now = datetime.now(timezone.utc)
    async with self._database.session() as session:
        listing_repo = ListingRepository(session)
        user_repo = UserRepository(session)
        async for listing in listing_repo.iter_active_expired(now):  # is_active AND expires_at < now
            await self._expire_listing(session, user_repo, listing)  # 复用 inactive_listing 的 DB 部分
    # 消息删除不在这一遍做，交给 NORMAL 频段的 reconcile
```

- 只改 DB：`is_active=False`、`closed_at=now`、回滚 `concurrent_listings_cur`。
- 必须与现有 `inactive_listing`（`domain/listing/service.py`）共享同一段「置非活跃 + 回滚计数」实现，只去掉权限校验，避免两套计数逻辑漂移。

### 6.2 `listing.reconcile`（NORMAL，触达 DC）

```python
async def _reconcile_pass(self) -> None:
    # —— 删除侧：记录已非活跃 / 消息仍存在 ——
    async for listing in self._iter_inactive_with_message():
        await self._delete_listing_message(listing)   # 复用现有 _delete_listing_message_by_id/_by_mix

    # —— 重发侧：记录活跃 / 消息丢失 ——
    async for listing in self._iter_active():
        if listing.message_id is None or await self._message_missing(listing):
            await self._repost_listing(listing)        # headless render + register_listing
```

- `_message_missing` 只把 `discord.NotFound` 判为「真丢失」；429 / 5xx / 超时一律视为「暂缓」，本轮跳过，避免刷屏。
- `_repost_listing` 走无 interaction 渲染（见第 7 节），成功后立即 `register_listing` 回写 `message_id`。

### 6.3 `listing.orphan_scan`（SLOW，历史扫描）

```python
async def _orphan_scan(self) -> None:
    for channel in self._listing_channels():
        async for msg in channel.history(limit=None):
            list_id = parse_listing_id_from_components(msg)  # "button:{op}:{id}" -> id
            if list_id is None:
                continue
            if await self._listing_absent_or_inactive(list_id):
                await msg.delete()
            # 顺带去重：同 list_id 出现多条消息时，只保留最新一条
```

- 关联键复用挂单按钮 `custom_id`（`button:{op}:{list_id}`，见 `presentation/ui/panel/list_panel.py`），无需额外注册表。
- 这一步顺带兜底「send 后、register 前崩溃」产生的重复/无主消息。

### 6.4 `ticket.reconcile`（NORMAL，触达 DC）

```python
async def _reconcile_pass(self) -> None:
    # —— 过期自动完结（管理员语义）——
    async for ticket in self._iter_active_expired(now):          # is_active AND expires_at < now AND NOT dispute
        await self._auto_complete_ticket(ticket)

    # —— 孤儿频道 GC ——
    await self._gc_orphan_ticket_channels()                      # is_active=False 但频道还在

    # —— 频道丢失重建 ——
    async for ticket in self._iter_active():
        if await self._channel_missing(ticket.channel_id):
            await self._rebuild_ticket_channel(ticket)
```

- `_auto_complete_ticket`：复用 `close_ticket` 的**管理员分支**（归档聊天 → 删频道 → 双方默认 5 分/默认评论 → 回滚 `concurrent_trades_cur` → 发完成面板）。用 `version` 乐观锁 + 二次 `is_active` 校验防止重复完结。
- `_rebuild_ticket_channel`：重建私密频道 + 重发 `TicketPanel`（本身已无 interaction，见 `presentation/ui/panel/ticket_panel.py`）+ 更新 `ticket.channel_id`。**不重复计数、不再走 `create_ticket`**。

## 7. 渲染解耦（重发的前置）

当前 `ListPanel.render()` 强依赖 `Interaction`：

- `interaction.response.send_message(...)` 发回执；
- `build_embed()` 用 `interaction.user` 取头像/昵称。

重发没有 interaction，因此需拆出无 interaction 路径：

```python
# presentation/ui/panel/list_panel.py
class ListPanel:
    async def render_headless(self, channel: discord.TextChannel) -> int:
        """无 interaction：只 channel.send(embed, view)，返回 message_id。"""
        return (await channel.send(embed=self.embed, view=self.view)).id

    def build_embed(self, lister) -> discord.Embed:
        """头像/昵称改取 lister（discord.Member/User），不再取 interaction.user。"""
```

- 现有 `render_listing_panel`（interaction 路径）继续用，仅把 `build_embed` 数据源从 `interaction.user` 换成 lister。
- ViewModel 里已带 lister 的 `created_at/total_donated/total_trades/vip_level`，只差头像与昵称。
- 领域层不直接 import 面板：通过注入一个渲染器协议（`ListingRenderer`），由组装点把 `ListPanel.render_headless` 接线给 `ListingService`，保持 domain → presentation 不反向依赖。

## 8. 数据模型与配置改动

```python
# infrastructure/persistence/models.py
DEFAULT_LISTING_TTL_MINUTES = 10080  # 占位：7 天，具体值待定

class UserModel(Base):
    # 挂单有效期（每用户，按 VIP/捐赠分级时逐用户可调）
    listing_ttl_minutes: Mapped[int] = mapped_column(Integer, default=DEFAULT_LISTING_TTL_MINUTES)

class ListingModel(Base):
    # 过期时间：创建时快照 = created_at + 用户当时 listing_ttl_minutes
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

class TicketModel(Base):
    # 过期时间：创建时 = created_at + config.ticket_ttl_minutes
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
```

```python
# config.py
ticket_ttl_minutes: int   # 全局工单有效期
```

- 挂单：`expires_at` 在创建时**快照**（改用户 TTL 不追溯存量挂单），见 `ListingService.create_listing` 写 `expires_at = now + user.listing_ttl_minutes`。
- 工单：`expires_at` 在创建时 = `now + config.ticket_ttl_minutes`。
- `TicketService` 构造增加 `ticket_ttl_minutes: int` 入参（由 `build_bot` 从 `config` 传入）。

## 9. 错误处理 / 收敛 / 安全

| 关注点 | 策略 |
|---|---|
| 总线级隔离 | `run(band)` 对每个任务 `try/except`，单任务失败不影响其余 |
| 记录级隔离 | 各服务任务内部对每条 listing/ticket 单独 `try/except`，逐条推进 |
| 删除安全 | 只删「非活跃 / 无记录」的消息，绝不删 active 挂单消息 |
| 重发安全 | 只有 `discord.NotFound` 才判「真丢失」并重发；429/5xx/超时跳过 |
| 竞态 | 复用 `version` 乐观锁 + `StaleDataError` 重试（`database.py`） |
| 收敛 | 重发成功即回写 `message_id`，下一轮稳定；同 `list_id` 去重靠 `orphan_scan` |
| 不无限重试 | 任务内部对连续失败 N 次的记录置「隔离/告警」，总线不管 |

## 10. 可观测性

- 每遍 `run(band)` 产出 `BandReport`（`ok` / `failed` 计数 + 每条任务的错误信息），由 `ScheduleController` 落日志。
- `dry_run` 作为**服务级**开关（各服务读 `Config` 后闭包捕获），只算 diff、打印动作，不真删真发。
- （可选）新增 `/sync now [band]` 管理命令，手动触发并回显 `BandReport`，便于测试服反复验证收敛。

## 11. 边界与风险

- **重启竞态**：`send` 后、`register` 前崩溃会残留无主消息 → 由 `orphan_scan` 同 `list_id` 去重兜底。
- **挂单过期 vs 开 ticket 竞态**：`create_ticket` 已有 `is_active` 校验 + 版本锁，天然安全。
- **过期释放并发额度**：`expire_listing` 必须回滚 `concurrent_listings_cur`，否则过期挂单永久占用额度。
- **SQLite 局部索引**：`has_same_listing` 用 `is_active=True` 过滤，过期后同参数挂单自动可重发，无需额外处理。
- **工单自动完结副作用大**（评分/计数/@人/删频道），上线前务必用 `dry_run` + 测试服多轮验证。

## 12. 实施顺序

1. **硬前置**：加 `expires_at` / `listing_ttl_minutes` / `ticket_ttl_minutes`（模型 + 配置 + 创建时写入）。
2. **渲染解耦**：`ListPanel.render_headless` + `build_embed(lister)`，并定义 `ListingRenderer` 协议接线。
3. **总线**：`application/sync.py`（`SyncService` / `Band` / `Report`）。
4. **领域原语**：`ListingService`、`TicketService` 补齐 `_expire_pass` / `_reconcile_pass` / `_orphan_scan` 及 `register_sync_tasks`。
5. **接线**：`ScheduleController` 改为跑总线；`build_bot` 里 `register_sync_tasks` + 传 `sync_service`。
6. **验证**：`dry_run` + 测试服反复跑，观察报告收敛稳定后再放开真实操作。

## 13. 开放问题

- `DEFAULT_LISTING_TTL_MINUTES` 与 `ticket_ttl_minutes` 的具体默认值。
- `NORMAL` / `SLOW` 的具体间隔（当前为占位值）。
- 是否需要 `/sync now` 管理命令。
