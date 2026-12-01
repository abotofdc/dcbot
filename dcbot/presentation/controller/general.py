from typing import TYPE_CHECKING, cast

import discord
from discord import Interaction, app_commands
from dcbot.presentation.controller.base import BaseController

from dcbot.domain.listing.service import ListingService
from dcbot.infrastructure.auth.service import UserAccountService
from dcbot.infrastructure.i18n.service import LocalizationService
from dcbot.presentation.ui.panel.main_menu_panel import MainMenuPanel, MainMenuPanelViewModel
from dcbot.dcbot import DCBot
from dcbot.presentation.controller.account import AccountController
from dcbot.presentation.controller.listing import ListingController


class GeneralController(BaseController):

    def __init__(
        self,
        bot: DCBot,
        listing_service: ListingService,
        auth_service: UserAccountService,
        localization_service: LocalizationService,
    ) -> None:
        self._bot = bot
        self._listing_service = listing_service
        self._account_service = auth_service
        self._localization_service = localization_service

        super().__init__(bot, auth_service, localization_service)

    # health check
    @app_commands.command(name="ping", description="Check if the bot is online")
    async def ping(self, interaction: Interaction) -> None:
        """检查 Bot 是否在线。"""
        print(
            f"Ping received from {interaction.user}, id: {interaction.user.id} in {interaction.guild}"
        )  # just for debug
        await interaction.response.send_message("Pong!", ephemeral=True)

    # 主菜单
    @app_commands.command(name="menu", description="Main Menu")
    async def main_menu(self, interaction: Interaction) -> None:
        await self.render_main_menu(interaction)

    async def set_locale_to_discord(self, interaction: Interaction) -> None:
        await self._account_service.set_user_locale(interaction.user.id, interaction.locale)
        await self.render_main_menu(interaction)

    async def render_main_menu(self, interaction: Interaction) -> None:
        """渲染主菜单（集市 / 我的资料 / 交易记录 / 帮助）。"""
        # for routing
        account_controller = self._bot.get_controller(AccountController)
        listing_controller = self._bot.get_controller(ListingController)

        # for i18n
        user_locale, cur_translator = await self.user_init(interaction)
        discord_translator = self._localization_service.translator(locale=interaction.locale)

        user = await self._account_service.get_user_info(interaction.user.id)
        view_model = MainMenuPanelViewModel(
            user_id=interaction.user.id, user_name=interaction.user.name, user_locale=user_locale,
            interaction_locale=interaction.locale, translator=cur_translator, discord_translator=discord_translator,
            is_locale_auto_detect_enabled=user.is_locale_auto_detect_enabled,
            set_locale_to_discord=self.set_locale_to_discord, goto_account=account_controller.render_account,
            goto_listing=listing_controller.render_listing_apply_panel
        )
        panel = MainMenuPanel(view_model)
        await panel.render(interaction)
