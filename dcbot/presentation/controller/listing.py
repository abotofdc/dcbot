from typing import TYPE_CHECKING

import discord
from discord import Interaction
from dcbot.presentation.controller.base import BaseController

from dcbot.common.types import ListingDetail, ListingAmount, ListingRate, ListingMethod, UserTradeDomain, UserTradeIntent, UserTradeType
from dcbot.domain.listing.service import ListingService
from dcbot.infrastructure.auth.service import UserAccountService
from dcbot.infrastructure.i18n.service import LocalizationService
from dcbot.infrastructure.persistence.models import ListingModel
from dcbot.presentation.ui.panel.list_panel import ListApplyPanel, ListApplyPanelViewModel, ListPanel, ListPanelOperationButton, ListPanelViewModel
from dcbot.dcbot import DCBot

class ListingController(BaseController):
    dynamic_items = (ListPanelOperationButton,)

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

    # 挂单面板
    # @app_commands.command(name="listing", description="create your listings")
    # @app_commands.describe(domain="select the trade domain")
    # async def listing(
    #     self, interaction: Interaction, domain: UserTradeDomain
    # ) -> None:
    #     await self.render_listing_panel(interaction, domain)

    async def render_listing_apply_panel(self, interaction: Interaction, domain: UserTradeDomain) -> None:
        """渲染挂单创建申请面板（输入挂单描述、数量、价格和交易方式等信息）。"""
        _, cur_translator = await self.user_init(interaction)

        view_model = ListApplyPanelViewModel(
            translator=cur_translator, trade_domain=domain, trade_type=None, trade_intent=None, is_fixed_price=None,
            create_new_listing=self._listing_service.create_listing, render_new_listing=self.render_listing_panel
        )
        apply_panel = ListApplyPanel(view_model)
        await apply_panel.render(interaction)

    async def render_listing_panel(
        self, listing: ListingModel, channel: discord.TextChannel, interaction: Interaction, is_edit: bool = False,
        message: discord.Message | None = None
    ) -> None:
        """渲染挂单信息"""
        _, cur_translator = await self.user_init(interaction)

        user = await self._account_service.get_user_info(listing.creater_id)
        view_model = ListPanelViewModel(
            translator=cur_translator, user_id=interaction.user.id, user_created_at=user.created_at,
            total_donated=user.total_donated, total_trades=user.total_trades, vip_level=user.vip_level,
            list_id=listing.id, detail=ListingDetail(listing.detail), amount=ListingAmount(listing.amount),
            rate=ListingRate(listing.rate), method=ListingMethod(listing.method
                                                                ), trade_intent=UserTradeIntent(listing.trade_intent),
            is_fixed_price=listing.is_fixed_price, is_edit=is_edit, message=message
        )

        panel = ListPanel(view_model)
        message_id = await panel.render(channel, interaction)

        await self._listing_service.register_listing(channel.id, message_id, listing.id)

    async def render_listing_headless(self, listing: ListingModel, channel: discord.TextChannel) -> int:
        """无 interaction 渲染挂单面板（供巡检重发使用），返回 message_id。"""
        user = await self._account_service.get_user_info(listing.creater_id)

        guild = self._bot.get_guild(self._bot.resources.guild_id)
        name = user.username
        avatar_url = None
        if guild is not None:
            member = guild.get_member(listing.creater_id)
            if member is None:
                try:
                    member = await guild.fetch_member(listing.creater_id)
                except discord.NotFound:
                    member = None
            if member is not None:
                name = member.display_name
                avatar_url = member.display_avatar.url

        view_model = ListPanelViewModel(
            translator=lambda *a, **k: "",  # headless 不回执，translator 不使用
            user_id=listing.creater_id,
            user_created_at=user.created_at,
            total_donated=user.total_donated,
            total_trades=user.total_trades,
            vip_level=user.vip_level,
            list_id=listing.id,
            detail=ListingDetail(listing.detail),
            amount=ListingAmount(listing.amount),
            rate=ListingRate(listing.rate),
            method=ListingMethod(listing.method),
            trade_intent=UserTradeIntent(listing.trade_intent),
            is_fixed_price=listing.is_fixed_price,
            is_edit=False,
            message=None,
        )
        panel = ListPanel(view_model)
        return await panel.render_headless(channel, name, avatar_url)
