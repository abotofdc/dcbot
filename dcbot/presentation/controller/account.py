from discord import Interaction, Locale, app_commands
from dcbot.presentation.controller.base import BaseController

from dcbot.common.types import PermissionLevel, UserTradeDomain, UserTradeType
from dcbot.domain.listing.service import ListingService
from dcbot.infrastructure.auth.service import UserAccountService
from dcbot.infrastructure.i18n.service import LocalizationService
from dcbot.presentation.ui.panel.account_panel import AccountPanel, AccountPanelViewModel, ProfilePanel, ProfilePanelViewModel
from dcbot.presentation.ui.panel.review_panel import ReviewDetailPanel, ReviewDetailViewModel, ReviewPanel, ReviewViewModel
from dcbot.dcbot import DCBot

class AccountController(BaseController):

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

    # 账户信息面板
    @app_commands.command(name="account", description="View/Edit account info")
    async def account(self, interaction: Interaction) -> None:
        await self.render_account(interaction)

    async def render_account(self, interaction: Interaction) -> None:
        """渲染用户账户信息面板（个人资料 / 交易记录 / 订阅状态 / 语言切换）。"""
        _, cur_translator = await self.user_init(interaction)
        user = await self._account_service.get_user_info(interaction.user.id)
        view_model = AccountPanelViewModel(
            user_id=user.id, username=user.username, locale=Locale(user.language), created_at=user.created_at,
            total_donated=user.total_donated, total_trades=user.total_trades,
            monthly_trades_cur=user.monthly_trades_cur, monthly_trades_limit=user.monthly_trades_limit,
            daily_trades_cur=user.daily_trades_cur, daily_trades_limit=user.daily_trades_limit,
            concurrent_trades_cur=user.concurrent_trades_cur, concurrent_trades_limit=user.concurrent_trades_limit,
            monthly_listings_cur=user.monthly_listings_cur, monthly_listings_limit=user.monthly_listings_limit,
            daily_listings_cur=user.daily_listings_cur, daily_listings_limit=user.daily_listings_limit,
            concurrent_listings_cur=user.concurrent_listings_cur,
            concurrent_listings_limit=user.concurrent_listings_limit, is_banned=user.is_banned,
            vip_level=user.vip_level, permission=PermissionLevel(user.permission), translator=cur_translator,
            is_locale_auto_detect_enabled=user.is_locale_auto_detect_enabled,
            supported_locales=self._localization_service.get_supported_locales(),
            set_user_locale=self._account_service.set_user_locale, render_account=self.render_account,
            goto_review=self.render_review_panel
        )

        panel = AccountPanel(view_model)
        await panel.render(interaction)

    async def render_profile(self, interaction: Interaction, user_id: int) -> None:
        """渲染他人账户信息面板。"""
        _, cur_translator = await self.user_init(interaction)

        user = await self._account_service.get_user_info(user_id)
        view_model = ProfilePanelViewModel(
            user_id=user.id,
            username=user.username,
            created_at=user.created_at,
            total_donated=user.total_donated,
            is_banned=user.is_banned,
            vip_level=user.vip_level,
            forum_link=f"https://ownedcore.com/search?q={user.username}",
            translator=cur_translator,
        )

        panel = ProfilePanel(view_model)
        await panel.render(interaction)

    # 交易信用面板
    @app_commands.command(name="review", description="View your trading reviews")
    async def review(self, interaction: Interaction) -> None:
        await self.render_review_panel(interaction)

    async def render_review_panel(
        self,
        interaction: Interaction,
    ) -> None:
        """渲染用户交易信用面板（交易次数 / 评分 / 星级）。"""
        _, cur_translator = await self.user_init(interaction)

        view_model = ReviewViewModel(translator=cur_translator, search_review=self.render_review_detail)
        panel = ReviewPanel(view_model)
        await panel.render(interaction)

    async def render_review_detail(
        self, interaction: Interaction, user_id: int, trade_domain: UserTradeDomain, trade_type: UserTradeType,
        is_followup: bool = False
    ) -> None:
        """渲染用户交易信用详情面板（按交易领域和类型隔离的详细信息）。"""
        _, cur_translator = await self.user_init(interaction)

        review = await self._account_service.get_user_review(user_id, trade_domain, trade_type)
        view_model = ReviewDetailViewModel(
            trade_domain=trade_domain,
            trade_type=trade_type,
            total_trades=review.total_trades,
            total_score=review.total_score,
            star_1=review.star_1,
            star_2=review.star_2,
            star_3=review.star_3,
            star_4=review.star_4,
            star_5=review.star_5,
            translator=cur_translator,
        )

        panel = ReviewDetailPanel(view_model)
        await panel.render(interaction, is_followup=is_followup)
