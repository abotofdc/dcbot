from dataclasses import dataclass
from typing import Callable
from dcbot.presentation.ui.panel.common_component import CommonInteraction
import discord

from dcbot.common.types import CommonHandler


@dataclass
class LocaleAutoDetectPanelViewModel:
    cur_translator: Callable[..., str]
    discord_translator: Callable[..., str]
    user_locale: discord.Locale
    set_locale_to_discord: CommonHandler  # 用于处理语言切换的回调函数


class LocaleAutoDetectPanel:
    """语言自动检测面板。"""

    def __init__(self, view_model: LocaleAutoDetectPanelViewModel):
        self._view_model = view_model
        self.embeds = self.build_embeds()
        self.view = discord.ui.View()

        # 添加语言切换按钮
        switch_button = discord.ui.Button(
            label="✔",
            style=discord.ButtonStyle.green,
            custom_id="locale_switch_button",
        )
        switch_button.callback = self._view_model.set_locale_to_discord
        cancel_button = discord.ui.Button(
            label="❌",
            style=discord.ButtonStyle.red,
            custom_id="locale_cancel_button",
        )
        cancel_button.callback = CommonInteraction.handle_cancel
        self.view.add_item(switch_button)
        self.view.add_item(cancel_button)

    async def render(self, interaction: discord.Interaction) -> None:
        """渲染语言切换提示的 Embed 消息模版。"""
        await interaction.response.send_message(embeds=self.embeds, view=self.view, ephemeral=True)

    async def follow_render(self, interaction: discord.Interaction) -> None:
        """渲染语言切换提示的 Embed 消息模版（用于后续跟进消息）。"""
        await interaction.followup.send(embeds=self.embeds, view=self.view, ephemeral=True)

    def build_embeds(self) -> list[discord.Embed]:
        """构建语言切换提示的 Embed 消息模版。"""

        # 当前用户的语言偏好
        title = self._view_model.cur_translator("locale_auto_detect")
        description = self._view_model.cur_translator("locale_auto_detect.description")
        cur_embed = discord.Embed(title=f"💡 {title}", description=(f"**{description}**\n"), color=discord.Color.blue())

        # 检测到的 Discord 交互语言
        title = self._view_model.discord_translator("locale_auto_detect")
        description = self._view_model.discord_translator("locale_auto_detect.description")
        discord_embed = discord.Embed(
            title=f"💡 {title}", description=(f"**{description}**\n"), color=discord.Color.blue()
        )

        return [cur_embed, discord_embed]
