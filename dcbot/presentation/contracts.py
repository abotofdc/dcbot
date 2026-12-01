from __future__ import annotations

from typing import Callable, Protocol

import discord

from dcbot.common.types import UserTradeDomain, UserTradeType
from dcbot.infrastructure.persistence.models import ListingModel


class ListingControllerProtocol(Protocol):
    async def render_listing_panel(
        self,
        listing: ListingModel,
        channel: discord.TextChannel,
        interaction: discord.Interaction,
        is_edit: bool = False,
        message: discord.Message | None = None,
    ) -> None:
        ...


class AccountControllerProtocol(Protocol):
    async def user_init(self, interaction: discord.Interaction) -> tuple[object, Callable[..., str]]:
        ...

    async def render_profile(self, interaction: discord.Interaction, user_id: int) -> None:
        ...

    async def render_review_detail(
        self,
        interaction: discord.Interaction,
        user_id: int,
        trade_domain: UserTradeDomain,
        trade_type: UserTradeType,
        is_followup: bool = False,
    ) -> None:
        ...


class TicketControllerProtocol(Protocol):
    async def create_ticket_panel(self, interaction: discord.Interaction, listing_id: int) -> None:
        ...

    async def create_complete_order_panel(self, channel: discord.TextChannel, ticket_id: int) -> None:
        ...
