from dataclasses import dataclass
from typing import Awaitable, Callable

import discord
from discord import Color
from dcbot.common.dc_formatter import DCFormatter
from dcbot.common.types import UserTradeDomain, UserTradeType
from dcbot.presentation.ui.panel.common_component import CommonInteraction


# credit检索部分
@dataclass
class ReviewViewModel:
    """用户业务信用视图模型：作为 Model 到 View 的 DTO，隔离持久化模型与展示层。"""

    translator: Callable[..., str]
    search_review: Callable[[discord.Interaction, int, UserTradeDomain, UserTradeType],
                            Awaitable[None]]  # 用于处理交易信用检索的回调函数


class ReviewPanel:
    """用户业务信用面板：负责渲染用户交易信用的查询条件框"""

    def __init__(self, view_model: ReviewViewModel):
        self._view_model = view_model
        self.view = ReviewPanelView(self._view_model)
        self.embed = self.build_review_embed()

    async def render(self, interaction: discord.Interaction) -> None:
        """渲染用户交易信用面板。"""
        await interaction.response.send_message(embed=self.embed, view=self.view, ephemeral=True)

    def build_review_embed(self) -> discord.Embed:
        """构建用户交易信用的 Embed 消息模版。"""
        translator = self._view_model.translator

        embed = discord.Embed(
            title=f"👤 {translator('review')}", description=translator('review.description'), color=Color.gold()
        )
        return embed


class ReviewPanelView(discord.ui.View):
    """用户业务信用面板的交互式 View：按trade_domain和trade_type隔离进行检索"""

    def __init__(self, view_model: ReviewViewModel):
        super().__init__(timeout=None)
        self._view_model = view_model
        self._cur_trade_domain = None
        self._cur_trade_type = None

        translator = self._view_model.translator
        self.select_trade_domain.placeholder = f"📚 : {translator('common.trade_domain')}"
        self.select_trade_domain.options = [
            discord.SelectOption(label=translator(f"common.trade_domain.{domain.value}"), value=domain.value)
            for domain in UserTradeDomain
        ]

        self.select_trade_type.placeholder = f"📖 : {translator('common.trade_type')}"
        self.select_trade_type.options = [
            discord.SelectOption(label=translator(f"common.trade_type.{trade_type.value}"), value=trade_type.value)
            for trade_type in UserTradeType
        ]

        self.button_search.label = "🔎"

    @discord.ui.select(row=0)
    async def select_trade_domain(self, interaction: discord.Interaction, select: discord.ui.Select):
        """交易领域选择器的回调函数。"""
        selected_domain = select.values[0]

        domain = UserTradeDomain(selected_domain)
        self._cur_trade_domain = domain
        await interaction.response.defer()

    @discord.ui.select(row=1)
    async def select_trade_type(self, interaction: discord.Interaction, select: discord.ui.Select):
        """交易类型选择器的回调函数。"""
        selected_type = select.values[0]

        trade_type = UserTradeType(selected_type)
        self._cur_trade_type = trade_type
        await interaction.response.defer()

    @discord.ui.button(row=2, style=discord.ButtonStyle.green)
    async def button_search(self, interaction: discord.Interaction, button: discord.ui.Button):
        """搜索按钮的回调函数：根据选择的交易领域和类型进行检索。"""
        if self._cur_trade_domain and self._cur_trade_type:
            await self._view_model.search_review(
                interaction, interaction.user.id, self._cur_trade_domain, self._cur_trade_type
            )
        else:
            await interaction.response.send_message(
                self._view_model.translator("review.search_warning"),
                ephemeral=True,
            )


# credit详情部分
@dataclass
class ReviewDetailViewModel:
    """用户业务信用详情视图模型：作为 Model 到 View 的 DTO，隔离持久化模型与展示层。"""

    trade_domain: UserTradeDomain
    trade_type: UserTradeType

    total_trades: int
    total_score: int
    star_1: int
    star_2: int
    star_3: int
    star_4: int
    star_5: int

    translator: Callable[..., str]


class ReviewDetailPanel:
    """用户业务信用详情面板：负责渲染用户交易信用的详细信息。"""

    def __init__(self, view_model: ReviewDetailViewModel):
        self._view_model = view_model
        self.embed = self.build_review_detail_embed()
        self.view = discord.ui.View()

        close_button = discord.ui.Button(
            label="✔",
            style=discord.ButtonStyle.green,
            custom_id="credit_detail_close_button",
        )
        close_button.callback = CommonInteraction.handle_cancel
        self.view.add_item(close_button)

    async def render(self, interaction: discord.Interaction, is_followup: bool = False) -> None:
        """渲染用户交易信用详情面板。"""
        if is_followup:
            await interaction.followup.send(embed=self.embed, view=self.view, ephemeral=True)
        else:
            await interaction.response.send_message(embed=self.embed, view=self.view, ephemeral=True)

    def build_review_detail_embed(self) -> discord.Embed:
        """构建用户交易信用详情的 Embed 消息模版。"""

        translator = self._view_model.translator
        formatter = DCFormatter.dc_format_kv_line_small

        title = f"👤 {translator('review')}"
        embed = discord.Embed(title=title, color=Color.gold())

        # 第一段：交易领域和类型
        category_text = "\n".join([
            formatter(
                translator('common.trade_domain'),
                translator(f'common.trade_domain.{self._view_model.trade_domain.value}')
            ),
            formatter(
                translator('common.trade_type'), translator(f'common.trade_type.{self._view_model.trade_type.value}')
            ),
        ])

        # 第二段：交易次数和评分
        stat_text = "\n".join([
            formatter(translator('review.total_trades'), f"{self._view_model.total_trades}"),
            formatter(
                translator('review.avg_trade_rating'),
                f"{self._view_model.total_score / self._view_model.total_trades:.2f}"
                if self._view_model.total_trades > 0 else "N/A"
            ),
            f"`⭐⭐⭐⭐⭐` : {self._view_model.star_5}",
            f"`⭐⭐⭐⭐⬛` : {self._view_model.star_4}",
            f"`⭐⭐⭐⬛⬛` : {self._view_model.star_3}",
            f"`⭐⭐⬛⬛⬛` : {self._view_model.star_2}",
            f"`⭐⬛⬛⬛⬛` : {self._view_model.star_1}",
        ])

        embed.description = "\n\n".join([category_text, stat_text])
        return embed
