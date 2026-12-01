"""ScheduleController：巡检时钟。

只负责「每个频段起一个定时循环，跑 SyncService 总线并记日志」，不含任何业务规则。
"""
import logging

from discord.ext import commands, tasks

from dcbot.application.sync import Band, SyncService

logger = logging.getLogger(__name__)


class ScheduleController(commands.Cog):
    # 频段 -> 间隔（分钟）。占位值，后续可移入 Config。
    INTERVALS = {Band.FAST: 1, Band.NORMAL: 5, Band.SLOW: 10}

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
        await self._run_band(Band.FAST)

    @tasks.loop(minutes=INTERVALS[Band.NORMAL])
    async def _normal_loop(self):
        await self.bot.wait_until_ready()
        await self._run_band(Band.NORMAL)

    @tasks.loop(minutes=INTERVALS[Band.SLOW])
    async def _slow_loop(self):
        await self.bot.wait_until_ready()
        await self._run_band(Band.SLOW)

    async def _run_band(self, band: Band) -> None:
        try:
            report = await self._sync.run(band)
            if report.failed:
                logger.warning("sync band=%s ok=%s failed=%s", band.value, report.ok, report.failed)
            else:
                logger.info("sync band=%s ok=%s", band.value, report.ok)
        except Exception:
            logger.exception("sync band=%s unexpected error", band.value)
