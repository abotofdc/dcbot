from typing import Callable
from datetime import datetime
from typing import Awaitable
from dataclasses import dataclass
import discord
from discord import Color, Locale

from dcbot.common.dc_formatter import DCFormatter
from dcbot.common.types import CommonHandler, PermissionLevel
from dcbot.domain.vip.policy import VIP


# 用户自己的账户信息面板，展示用户的基本信息、交易统计、权限等，并提供语言切换和跳转到交易信用面板的功能。
@dataclass
class AccountPanelViewModel:
    """账户信息视图模型：作为 Model 到 View 的 DTO，隔离持久化模型与展示层。"""

    user_id: int
    username: str
    locale: Locale
    created_at: datetime

    total_donated: float
    total_trades: int

    monthly_trades_cur: int
    monthly_trades_limit: int
    daily_trades_cur: int
    daily_trades_limit: int
    concurrent_trades_cur: int
    concurrent_trades_limit: int

    monthly_listings_cur: int
    monthly_listings_limit: int
    daily_listings_cur: int
    daily_listings_limit: int
    concurrent_listings_cur: int
    concurrent_listings_limit: int

    is_banned: bool
    vip_level: int
    permission: PermissionLevel

    translator: Callable[..., str]

    is_locale_auto_detect_enabled: bool

    supported_locales: list[Locale]
    set_user_locale: Callable[[int, Locale], Awaitable[None]]  # 用于处理用户语言切换的回调函数
    render_account: Callable[[discord.Interaction], Awaitable[None]]  # 用于重新渲染账户信息面板的回调函数
    goto_review: CommonHandler  # 用于处理跳转到交易信用面板的回调函数


class AccountPanel:
    """账户信息面板：负责渲染用户档案"""

    def __init__(self, view_model: AccountPanelViewModel):
        self._view_model = view_model
        self.view = AccountPanelView(self._view_model)
        self.embed = self.build_account_embed()

    async def render(self, interaction: discord.Interaction) -> None:
        """渲染账户信息面板。"""
        await interaction.response.send_message(embed=self.embed, view=self.view, ephemeral=True)

    def build_account_embed(self) -> discord.Embed:
        """构建用户账户信息的 Embed 消息模版。"""

        translator = self._view_model.translator
        formatter = DCFormatter.dc_format_kv_line_small

        title = translator("account")
        embed = discord.Embed(title=f"👤 {title}", color=Color.gold())

        # 设置 Header 作者信息（包含左侧图标和标题名称）
        # embed.set_author(
        #     name="Grand Exchange",
        #     icon_url="https://example.com/ge_logo.png" # 替换为你的 GE 圆形 Logo URL
        # )

        # 设置右侧大缩略图 (Thumbnail)
        # embed.set_thumbnail(url="https://example.com/ge_logo.png") # 替换为右侧图片的 URL

        # 构造代码块内容，保持等宽字体并对齐冒号
        # 第一段：用户统计信息
        vip_tier = VIP.tier_by_level(self._view_model.vip_level)
        
        stats_text = "\n".join([
            formatter(translator('account.username'), f"<@{self._view_model.user_id}> [{vip_tier.icon} {vip_tier.name}]"),
            formatter(translator('account.total_donated'), f"${self._view_model.total_donated:.2f}"), "",
            formatter(translator('account.total_trades'), f"{self._view_model.total_trades}"),
            formatter(
                translator('account.monthly_trades'),
                f"{self._view_model.monthly_trades_cur} / {self._view_model.monthly_trades_limit}"
            ),
            formatter(
                translator('account.daily_trades'),
                f"{self._view_model.daily_trades_cur} / {self._view_model.daily_trades_limit}"
            ),
            formatter(
                translator('account.concurrent_trades'),
                f"{self._view_model.concurrent_trades_cur} / {self._view_model.concurrent_trades_limit}"
            ), "",
            formatter(
                translator('account.monthly_listings'),
                f"{self._view_model.monthly_listings_cur} / {self._view_model.monthly_listings_limit}"
            ),
            formatter(
                translator('account.daily_listings'),
                f"{self._view_model.daily_listings_cur} / {self._view_model.daily_listings_limit}"
            ),
            formatter(
                translator('account.concurrent_listings'),
                f"{self._view_model.concurrent_listings_cur} / {self._view_model.concurrent_listings_limit}"
            ), "",
            formatter(
                translator('account.is_banned'),
                translator('common.bool_status.true')
                if self._view_model.is_banned else translator('common.bool_status.false')
            ),
            formatter(translator('account.vip_level'), f"{self._view_model.vip_level}")
        ])

        # 第二段：时间
        time_text = formatter(
            translator('account.created_at'), self._view_model.created_at.strftime('%Y-%m-%d %H:%M:%S')
        )

        # 第三段：订阅状态（包括下划线标题和❌图标）
        # subscription_text = (
        #     f"__**Subscription**__\n"
        #     f"```yaml\n"
        #     f"Status         : ❌ None\n"
        #     f"Months Remaining: 0\n"
        #     f"Total Purchased: 0\n"
        #     f"Expires        : N/A\n"
        #     f"```"
        # )

        # 第四段：权限(仅向管理员显示)
        if self._view_model.permission == PermissionLevel.ADMIN:
            permission_text = formatter(
                translator('common.permission'), translator(f'common.permission.{self._view_model.permission.value}')
            )
        else:
            permission_text = ""

        # 组合描述内容（通过 description 属性一次性渲染）
        embed.description = "\n\n".join([stats_text, time_text, permission_text])
        return embed


class AccountPanelView(discord.ui.View):
    """账户信息面板的交互式 View：包含按钮和下拉菜单等组件。"""

    def __init__(self, view_model: AccountPanelViewModel):
        super().__init__(timeout=None)  # 设置为 None 表示不超时
        self._view_model = view_model

        translator = self._view_model.translator
        self.select_language.placeholder = f"🌐 : {translator('common.language')}"
        self.select_language.options = [
            discord.SelectOption(label=translator(f"common.language.{locale.value}"), value=locale.value)
            for locale in self._view_model.supported_locales
        ]

        self.button_review.label = translator("review")
        self.button_donate.label = translator("donate")

    # ------------------ Row 0: language Select ------------------
    @discord.ui.select(row=0)
    async def select_language(self, interaction: discord.Interaction, select: discord.ui.Select):
        """语言选择下拉菜单的回调函数。"""
        selected_value = select.values[0]

        if Locale(selected_value) in self._view_model.supported_locales:
            await self._view_model.set_user_locale(self._view_model.user_id, Locale(selected_value))
            await self._view_model.render_account(interaction)

    # ------------------ Row 1: review Button ------------------
    @discord.ui.button(row=1, style=discord.ButtonStyle.blurple, custom_id="review_button")
    async def button_review(self, interaction: discord.Interaction, button: discord.ui.Button):
        """交易信用按钮的回调函数。"""
        await self._view_model.goto_review(interaction)

    # ------------------ Row 1: donate Button ------------------
    @discord.ui.button(row=1, style=discord.ButtonStyle.green, custom_id="donate_button")
    async def button_donate(self, interaction: discord.Interaction, button: discord.ui.Button):
        """捐赠按钮的回调函数：创建私密工单频道。"""
        bot = interaction.client
        ticket_controller = bot.get_controller("TicketController")
        
        try:
            await ticket_controller.create_ticket_panel(interaction, listing_id=-1)
        except Exception as e:
            await interaction.response.send_message(
                f"🎫 Donation ticket feature is under construction. Error: {str(e)}",
                ephemeral=True
            )


# 别人的账户信息面板，展示其他用户的基本信息、交易信誉以及外部论坛好评链接
@dataclass
class ProfilePanelViewModel:
    user_id: int
    username: str
    created_at: datetime
    total_donated: float
    is_banned: bool
    vip_level: int
    forum_link: str
    translator: Callable[..., str]

class ProfilePanel:
    """他人账户信息面板：负责渲染其他用户档案"""

    def __init__(self, view_model: ProfilePanelViewModel):
        self._view_model = view_model
        self.embed = self.build_profile_embed()

    async def render(self, interaction: discord.Interaction) -> None:
        """渲染他人账户信息面板。"""
        await interaction.response.send_message(embed=self.embed, ephemeral=True)

    def build_profile_embed(self) -> discord.Embed:
        """构建他人账户信息的 Embed 消息模版。"""

        translator = self._view_model.translator
        formatter = DCFormatter.dc_format_kv_line_small

        title = translator("account.profile")
        embed = discord.Embed(title=f"👤 {title}", color=Color.gold())

        # 构造代码块内容，保持等宽字体并对齐冒号
        stats_text = "\n".join([
            formatter(translator('account.username'), f"<@{self._view_model.user_id}>"),
            formatter(translator('account.total_donated'), f"${self._view_model.total_donated:.2f}"),
            "",
            formatter(translator('account.is_banned'), f"{'Yes' if self._view_model.is_banned else 'No'}"),
            formatter(translator('account.vip_level'), f"{self._view_model.vip_level}"),
            "",
            formatter(translator('account.created_at'), f"{self._view_model.created_at.strftime('%Y-%m-%d %H:%M:%S')}"),
            "",
            formatter(translator('account.forum_feedback'), f"[Click here]({self._view_model.forum_link})" if self._view_model.forum_link else "N/A") # <--- ДОБАВЛЯЕМ ССЫЛКУ
        ])

        embed.description = stats_text
        return embed
