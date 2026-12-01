from typing import Callable

import discord
from discord import Locale


class CommonEmbed(discord.Embed):

    @staticmethod
    def build_banned_embed(translator: Callable[..., str]):
        title = translator("warning.banned")
        description = f"⚠️ {translator('warning.banned.description')}"
        embed = discord.Embed(title=title, description=description, color=discord.Color.red())
        return embed


class CommonInteraction():

    @staticmethod
    async def handle_cancel(interaction: discord.Interaction) -> None:
        """处理语言切换取消的回调函数。"""
        await interaction.response.defer()
        await interaction.delete_original_response()
