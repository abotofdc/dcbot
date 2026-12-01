import discord

from dcbot.infrastructure.channel.service import ChannelAdaptor
from dcbot.infrastructure.persistence.database import Database


class DonationService:

    def __init__(self, database: Database, channel_adaptor: ChannelAdaptor):
        self._guild: discord.Guild | None = None
        self._database = database
        self._channel_adaptor = channel_adaptor
        self._donation_channel: discord.TextChannel | None = None

    async def init_default_dc_channels(self, guild: discord.Guild) -> None:
        """初始化默认的 Discord 频道（捐助频道、公告频道等）。"""
        general_category = await self._channel_adaptor.create_category(guild=guild, category_name="General")

        channel_name = "💰donate-and-subs"
        channel = await self._channel_adaptor.create_public_channel_readonly(
            guild=guild,
            channel_name=channel_name,
            category=general_category
        )
        self._donation_channel = channel

    def get_donation_channel(self) -> discord.TextChannel | None:
        """获取捐助频道对象。"""
        return self._donation_channel