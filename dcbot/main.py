"""项目入口：初始化各层服务并启动 Discord Bot。"""

import asyncio
import logging
import secrets

import discord
from discord.ext import commands

from dcbot.config import Config
from dcbot.dcbot import DCBot, DCBotResources
from dcbot.admin.service import AdminService
from dcbot.admin.web import AdminPanel
from dcbot.application.sync import SyncService
from dcbot.domain.donation.service import DonationService
from dcbot.domain.listing.service import ListingService
from dcbot.domain.ticket.service import TicketService
from dcbot.infrastructure.auth.service import UserAccountService
from dcbot.infrastructure.file_storage.service import DownloadSettings, LocalFileAdaptor
from dcbot.infrastructure.i18n.service import LocalizationService
from dcbot.infrastructure.channel.service import ChannelAdaptor
from dcbot.infrastructure.persistence.database import Database
from dcbot.presentation.controller.account import AccountController
from dcbot.presentation.controller.admin import AdminController
from dcbot.presentation.controller.general import GeneralController
from dcbot.presentation.controller.listing import ListingController
from dcbot.presentation.controller.schedule import ScheduleController
from dcbot.presentation.controller.ticket import TicketController

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def build_bot(config: Config) -> commands.Bot:
    """按照分层架构组装各层服务，并注册指令控制器。"""

    # L3. 基础支撑与设施层
    database = Database(config.database_url)
    await database.init_models()

    auth_service = UserAccountService(database=database, admin_ids=config.admin_ids)
    localization_service = LocalizationService(database=database)
    channel_adaptor = ChannelAdaptor()
    local_file_adaptor = LocalFileAdaptor(
        path=config.file_storage_path, error_placeholder=config.error_placeholder, proxy_url=config.proxy_url, settings=DownloadSettings()
    )

    # L2. 交易业务领域层
    listing_service = ListingService(
        database=database, channel_adaptor=channel_adaptor, auth_service=auth_service, dry_run=config.dry_run
    )
    ticket_service = TicketService(
        database=database, channel_adaptor=channel_adaptor, local_file_adaptor=local_file_adaptor,
        auth_service=auth_service, ticket_ttl_minutes=config.ticket_ttl_minutes, dry_run=config.dry_run
    )

    donation_service = DonationService(
        database=database, channel_adaptor=channel_adaptor
    )

    # 进程内管理面板：与 Bot 同进程共享 database/service，避免跨进程 SQLite 锁
    admin_panel = None
    if config.admin_panel_enabled:
        admin_token = config.admin_panel_token or secrets.token_hex(16)
        if not config.admin_panel_token:
            logger.warning(
                "admin_panel_token 为空，本次已生成随机 token：%s（重启会变化，建议写入 dc_bot.json）",
                admin_token,
            )
        admin_service = AdminService(
            database=database, listing_service=listing_service, ticket_service=ticket_service, auth_service=auth_service
        )
        admin_panel = AdminPanel(
            admin_service=admin_service,
            host=config.admin_panel_host,
            port=config.admin_panel_port,
            token=admin_token,
            file_storage_path=config.file_storage_path,
        )

    resources = DCBotResources(
        guild_id=config.guild_id,
        admin_ids=config.admin_ids,
        database=database,
        auth_service=auth_service,
        localization_service=localization_service,
        channel_adaptor=channel_adaptor,
        local_file_adaptor=local_file_adaptor,
        listing_service=listing_service,
        ticket_service=ticket_service,
        donation_service=donation_service,
        admin_panel=admin_panel,
    )

    # L1. 交互与展示层
    intents = discord.Intents.default()
    intents.members = True
    bot = DCBot(resources=resources, command_prefix="!", intents=intents, proxy=config.proxy_url)

    general_controller = GeneralController(
        bot=bot,
        listing_service=listing_service,
        auth_service=auth_service,
        localization_service=localization_service,
    )
    account_controller = AccountController(
        bot=bot,
        listing_service=listing_service,
        auth_service=auth_service,
        localization_service=localization_service,
    )
    listing_controller = ListingController(
        bot=bot,
        listing_service=listing_service,
        auth_service=auth_service,
        localization_service=localization_service,
    )
    ticket_controller = TicketController(
        bot=bot,
        ticket_service=ticket_service,
        auth_service=auth_service,
        localization_service=localization_service,
    )
    admin_controller = AdminController(
        bot=bot,
        listing_service=listing_service,
        auth_service=auth_service,
        localization_service=localization_service,
        donation_service=donation_service
    )

    # 巡检总线：服务主动注册任务；渲染器从 presentation 注入，避免 domain -> presentation 反向依赖
    listing_service.set_listing_renderer(listing_controller.render_listing_headless)
    ticket_service.set_ticket_renderer(ticket_controller.render_ticket_panel)

    sync_service = SyncService()
    listing_service.register_sync_tasks(sync_service)
    ticket_service.register_sync_tasks(sync_service)

    schedule_controller = ScheduleController(bot=bot, sync_service=sync_service)

    await bot.add_cog(general_controller)
    await bot.add_cog(account_controller)
    await bot.add_cog(listing_controller)
    await bot.add_cog(ticket_controller)
    await bot.add_cog(admin_controller)
    await bot.add_cog(schedule_controller)

    @bot.event
    async def on_member_join(member: discord.Member):
        """Выдает роль Unverified новым участникам."""
        unverified_role = discord.utils.get(member.guild.roles, name="Unverified")
        if unverified_role:
            await member.add_roles(unverified_role)

    return bot


async def main() -> None:
    config = Config.from_json()

    try:
        bot = await build_bot(config)
        print("Bot starting...")
        # async with bot 会在退出时自动触发 bot.close()
        async with bot:
            await bot.start(config.discord_bot_token)
    except Exception as e:
        logger.exception("Bot encountered an error: %s", e)


if __name__ == "__main__":
    asyncio.run(main())
