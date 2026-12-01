"""仅供管理员使用的命令"""
import discord
from discord import app_commands

from dcbot.dcbot import DCBot
from dcbot.domain.donation.service import DonationService
from dcbot.domain.listing.service import ListingService
from dcbot.infrastructure.auth.service import UserAccountService
from dcbot.infrastructure.i18n.service import LocalizationService
from dcbot.presentation.controller.base import BaseController
from dcbot.presentation.ui.panel.donation_panel import DonationPanel


class AdminController(BaseController):
    """仅供管理员使用的命令"""

    def __init__(
        self,
        bot: DCBot,
        listing_service: ListingService,
        auth_service: UserAccountService,
        localization_service: LocalizationService,
        donation_service: DonationService
    ) -> None:
        self._bot = bot
        self._listing_service = listing_service
        self._account_service = auth_service
        self._localization_service = localization_service
        self._donation_service = donation_service

        super().__init__(bot, auth_service, localization_service)

    @app_commands.command(name="donation_panel", description="Show donation panel")
    @app_commands.default_permissions(administrator=True)  # 设置默认需要管理员权限
    async def donation_panel(self, interaction: discord.Interaction):
        channel = self._donation_service.get_donation_channel()
        if channel is None:
            await interaction.response.send_message("Donation channel is not set up yet.", ephemeral=True)
            return

        donation_panel = DonationPanel()
        await donation_panel.render(channel)
        await interaction.response.send_message("Donation panel has been sent to the donation channel.", ephemeral=True)
