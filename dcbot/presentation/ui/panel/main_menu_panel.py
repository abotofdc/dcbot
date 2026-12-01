from dataclasses import dataclass
from typing import Any, Awaitable, Callable
import discord
from discord import Locale

from dcbot.common.types import CommonHandler, UserTradeDomain
from dcbot.presentation.ui.panel.locale_auto_detect_panel import LocaleAutoDetectPanel, LocaleAutoDetectPanelViewModel


@dataclass
class MainMenuPanelViewModel:
    user_id: int
    user_name: str
    user_locale: Locale
    interaction_locale: discord.Locale
    translator: Callable[..., str]
    discord_translator: Callable[..., str]
    is_locale_auto_detect_enabled: bool
    set_locale_to_discord: CommonHandler  # 用于处理语言切换的回调函数

    goto_account: CommonHandler  # 用于处理跳转到账户信息面板的回调函数
    goto_listing: Callable[[discord.Interaction[Any], UserTradeDomain], Awaitable[None]]  # 用于处理跳转到挂单列表面板的回调函数


class MainMenuPanel:

    def __init__(self, view_model: MainMenuPanelViewModel):
        self._view_model = view_model
        self.view = MainMenuPanelView(self._view_model)
        self.embed = self.build_embed()

    async def render(self, interaction: discord.Interaction) -> None:
        """渲染主菜单面板（集市 / 我的资料 / 交易记录 / 帮助）。"""
        await interaction.response.send_message(embed=self.embed, view=self.view, ephemeral=True)

        if (
            self._view_model.user_locale != self._view_model.interaction_locale
        ) and self._view_model.is_locale_auto_detect_enabled:
            locale_auto_detect_panel_view_model = LocaleAutoDetectPanelViewModel(
                cur_translator=self._view_model.translator,
                discord_translator=self._view_model.discord_translator,
                user_locale=self._view_model.user_locale,
                set_locale_to_discord=self._view_model.set_locale_to_discord,
            )
            locale_auto_detect_panel = LocaleAutoDetectPanel(locale_auto_detect_panel_view_model)
            await locale_auto_detect_panel.follow_render(interaction)

    def build_embed(self) -> discord.Embed:
        """构建主菜单的 Embed 消息模版。"""

        # 1. 获取国际化文本（若不用 i18n 也可以直接硬编码文本）
        translator = self._view_model.translator
        title = translator("menu")
        description = translator("menu.description")

        # 2. 创建主 Embed 结构
        embed = discord.Embed(title=f"🏛️ {title}", description=(f"**{description}**\n"), color=discord.Color.gold())

        # 3. 设置顶部的横幅大图 (Banner)
        # 提示：可以在这里引入配置文件或常量中的图片 URL
        # banner_url = "https://your-domain.com/assets/grand_exchange_banner.png"
        # embed.set_image(url=banner_url)

        # 4.（可选）如果需要插入某些信息字段 (Fields)
        # embed.add_field(name="XXX", value=f"`{user_name}`", inline=True)

        # 5. 设置底部页脚 (Footer) & 图标
        embed.set_footer(
            text=translator(
                "menu.user_info", username=self._view_model.user_name,
                language=translator(f"common.language.{self._view_model.user_locale.value}")
            )
        )
        return embed


class MainMenuPanelView(discord.ui.View):

    def __init__(self, view_model: MainMenuPanelViewModel):
        super().__init__(timeout=None)
        self._view_model = view_model

        translator = self._view_model.translator
        # 在实例化时，直接通过 self 动态修改 Select 的文本和选项
        self.select_market.placeholder = f"🛒 : {translator('menu.market')}"
        self.select_market.options = [
            *[
                discord.SelectOption(
                    label=f"🎮: {translator(f'common.trade_domain.{domain.value}')}",
                    value=domain.value,
                ) for domain in UserTradeDomain
            ]
        ]

        self.select_account.placeholder = f"👤 : {translator('account')}"
        self.select_account.options = [
            discord.SelectOption(
                label=f"⚙️: {translator('account.description')}",
                value="account",
            ),
        ]

        self.select_rules.placeholder = f"📜 : {translator('rules')}"
        self.select_rules.options = [
            discord.SelectOption(label=translator('rules.donation'), value="donation"),
            discord.SelectOption(label=translator('rules.server_rules'), value="server_rules"),
        ]

        self.select_help.placeholder = f"📖 : {translator('help')}"
        self.select_help.options = [
            discord.SelectOption(label=translator('help.how_to_trade'), value="how_to_trade"),
            discord.SelectOption(label=translator('help.faq'), value="faq"),
            discord.SelectOption(label=translator('help.about'), value="about"),
        ]

    # ------------------ Row 0: market Select ------------------
    @discord.ui.select(row=0)
    async def select_market(self, interaction: discord.Interaction, select: discord.ui.Select):
        if not select.values:
            return

        selected_value = select.values[0]
        # 根据选择的交易领域执行相应的操作
        domain = UserTradeDomain(selected_value)
        await self._view_model.goto_listing(interaction, domain)  # 调用回调函数跳转到对应的挂单列表面板

    # ------------------ Row 1: account Select ------------------
    @discord.ui.select(row=1)
    async def select_account(self, interaction: discord.Interaction, select: discord.ui.Select):
        if not select.values:
            return

        selected_value = select.values[0]
        if selected_value == "account":
            await self._view_model.goto_account(interaction)  # 调用回调函数跳转到账户信息面板

    # ------------------ Row 2: rules Select ------------------
    @discord.ui.select(row=2)
    async def select_rules(self, interaction: discord.Interaction, select: discord.ui.Select):
        selected_value = select.values[0]
        translator = self._view_model.translator

        if selected_value == "server_rules":
            title = translator('rules.server_rules')
            description = translator('rules.server_rules.description')
            embed = discord.Embed(title=title, description=description, color=discord.Color.gold())
            await interaction.response.send_message(embed=embed, ephemeral=True)

    # ------------------ Row 3: help Select ------------------
    @discord.ui.select(row=3)
    async def select_help(self, interaction: discord.Interaction, select: discord.ui.Select):
        selected_value = select.values[0]
        translator = self._view_model.translator

        if selected_value == "how_to_trade":
            title = translator('help.how_to_trade')
            description = translator('help.how_to_trade.description')
            embed = discord.Embed(title=title, description=description, color=discord.Color.gold())
            await interaction.response.send_message(embed=embed, ephemeral=True)
