from typing import TYPE_CHECKING, cast

import json
import os

import discord
from discord.ext import commands

from dcbot.domain.listing.service import ListingService
from dcbot.domain.ticket.service import TicketService
from dcbot.infrastructure.auth.service import UserAccountService
from dcbot.infrastructure.i18n.service import LocalizationService
from dcbot.infrastructure.channel.service import ChannelAdaptor
from dcbot.infrastructure.persistence.database import Database
from dcbot.domain.donation.service import DonationService

if TYPE_CHECKING:
    from dcbot.admin.web import AdminPanel


class DCBotResources:

    def __init__(
        self,
        guild_id: int,
        admin_ids: tuple[int],
        database: Database,
        auth_service: UserAccountService,
        localization_service: LocalizationService,
        channel_adaptor: ChannelAdaptor,
        local_file_adaptor,
        listing_service: ListingService,
        ticket_service: TicketService,
        donation_service: DonationService,
        admin_panel: "AdminPanel | None" = None
    ) -> None:
        self.guild_id = guild_id
        self.admin_ids = admin_ids
        self.database = database
        self.auth_service = auth_service
        self.localization_service = localization_service
        self.channel_adaptor = channel_adaptor
        self.local_file_adaptor = local_file_adaptor
        self.listing_service = listing_service
        self.ticket_service = ticket_service
        self.donation_service = donation_service
        self.admin_panel = admin_panel
        self.server_config = {}


class DCBot(commands.Bot):

    def __init__(self, resources: DCBotResources, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 将 database 作为 Bot 的核心属性持有
        self.resources = resources

    async def setup_hook(self) -> None:
        # 启动进程内管理面板（与 Bot 同事件循环、同数据库引擎）
        if self.resources.admin_panel is not None:
            await self.resources.admin_panel.start()

        self.add_listener(self.handle_donation_button, "on_interaction")

        guild = discord.Object(id=self.resources.guild_id)
        self.tree.copy_global_to(guild=guild)
        synced = await self.tree.sync(guild=guild)
        print(f"✅ 已成功同步 {len(synced)} 条斜杠指令到服务器: {self.resources.guild_id}")

        await super().setup_hook()

    async def handle_donation_button(self, interaction: discord.Interaction) -> None:
        if (
            interaction.type == discord.InteractionType.component
            and interaction.data
            and interaction.data.get("custom_id") == "persistent_donation_ticket_btn"
        ):
            from dcbot.presentation.controller.ticket import TicketController
            ticket_controller = self.get_controller(TicketController)
            await ticket_controller.create_donation_ticket(interaction)



    async def on_ready(self) -> None:
        guild = self.get_guild(self.resources.guild_id)
        if guild is None:
            guild = await self.fetch_guild(self.resources.guild_id)

        config_path = "/data/server_config.json" if os.path.isdir("/data") else "server_config.json"
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                self.resources.server_config = json.load(f)
            print(f"✅ Server config loaded from {config_path}")
        except FileNotFoundError:
            print("⚠️ server_config.json not found. Run /setup_channels or /set_channel.")
            self.resources.server_config = {}

        # await self.resources.listing_service.remove_default_category(guild=guild)
        await self.resources.listing_service.init_default_dc_channels(guild=guild)
        await self.resources.ticket_service.init_default_dc_channels(guild=guild)
        await self.resources.donation_service.init_default_dc_channels(guild=guild)
        await self.resources.auth_service.register_admin_users_from_repo()  # 注册管理员用户

        for cog in self.cogs.values():
            if hasattr(cog, "dynamic_items"):
                for item in cog.__getattribute__("dynamic_items"):
                    self.add_dynamic_items(item)  # 注册动态组件按钮

    async def close(self) -> None:
        """当 Bot 关闭（收到 SIGINT/SIGTERM 或被调用 bot.close()）时自动触发"""
        try:
            if self.resources.admin_panel is not None:
                await self.resources.admin_panel.stop()
            print("正在关闭数据库连接池...")
            await self.resources.database.close()
            print("数据库连接已安全关闭。")
        finally:
            # 必须调用父类 close，以优雅关闭 Discord WebSocket 连接
            await super().close()

    def get_controller[T](self, controller_class: type[T] | str) -> T:
        controller_name = controller_class.__name__ if isinstance(controller_class, type) else controller_class
        controller = self.get_cog(controller_name)
        if controller is None:
            raise RuntimeError(f"{controller_name} cog is not loaded")
        controller = cast(T, controller)
        return controller
