"""SyncService：任务注册总线。

各领域服务把自己需要巡检的任务（无参 async 可调用对象）主动 register 进来，
总线只负责「按频段（Band）定时运行」并隔离异常、汇总报告，不关心任务语义。
"""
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
    finished_at: datetime | None = None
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
        # 目前没有动态注册/注销的需求，所有任务在启动时注册好后就不变了，所以用 dict[Band, list[RegisteredTask]] 来存储。也无需加锁。

    def register(self, fn: TaskFn, *, band: Band, name: str) -> None:
        """服务主动塞入自己的任务。同名任务后注册的覆盖先注册的。"""
        self._tasks[band] = [t for t in self._tasks[band] if t.name != name]
        self._tasks[band].append(RegisteredTask(name=name, band=band, fn=fn))

    def tasks(self, band: Band) -> list[RegisteredTask]:
        """返回某个频段下的任务快照（供测试/观测使用）。"""
        return list(self._tasks[band])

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
