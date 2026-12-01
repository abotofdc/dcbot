"""用户与身份鉴权服务：识别用户身份，校验操作权限。"""

from dcbot.common.types import PermissionLevel, UserTradeDomain, UserTradeType
from dcbot.domain.vip.policy import VIP, VIPTier, VIPTiers
from dcbot.error import UserNotFoundError
from dcbot.infrastructure.persistence.database import Database
from dcbot.infrastructure.persistence.repositories import UserRepository
from discord import Locale
from dcbot.infrastructure.persistence.models import UserModel, UserTradeReviewModel


class UserAccountService:
    """用户与身份鉴权服务 (User & Auth Service)。"""

    WEB_ADMIN_ID = 0 # 预留的 Web 管理员 ID，用于区分 Web 管理员和 Discord 用户。

    def __init__(
        self,
        database: Database,
        admin_ids: tuple[int],
    ) -> None:
        """初始化用户鉴权服务。"""
        self._database = database
        self._admin_ids = admin_ids
        self._registered_admin_ids: set[int] = set()

    async def create_user_if_not_exists(self, user_id: int, username: str) -> None:
        """如果用户不存在，则在数据库中创建其记录。"""
        async with self._database.session() as session:
            user_repo = UserRepository(session)
            user = await user_repo.get_user(user_id)
            if not user:
                if user_id in self._admin_ids:
                    await user_repo.create(user_id=user_id, username=username, permission=PermissionLevel.ADMIN)
                    self._registered_admin_ids.add(user_id)
                else:
                    await user_repo.create(user_id=user_id, username=username, permission=PermissionLevel.USER)

                await self.set_user_vip_level_in_session(session, user_id, VIPTiers.VIP_1.value)  # 初始化为 VIP_0

    async def get_user_info(self, user_id: int) -> UserModel:
        """获取用户账户信息的视图模型。"""
        async with self._database.session() as session:
            user_repo = UserRepository(session)
            user = await user_repo.get_user(user_id)
            if not user:
                raise UserNotFoundError(user_id)
            return user

    async def get_user_review(
        self,
        user_id: int,
        trade_domain: UserTradeDomain,
        trade_type: UserTradeType
    ) -> UserTradeReviewModel:
        """获取用户交易评价的视图模型。"""
        """该业务本质上是统计, 因此归属到UserAccountService, 而不是ReviewService"""
        async with self._database.session() as session:
            user_repo = UserRepository(session)
            user = await user_repo.get_user(user_id)
            if not user:
                raise UserNotFoundError(user_id)

            review = await user_repo.get_user_review(user_id, trade_domain, trade_type)
            return review

    async def set_user_locale(self, user_id: int, locale: Locale) -> None:
        async with self._database.session() as session:
            user_repo = UserRepository(session)
            await user_repo.update_locale(user_id=user_id, locale=locale)

    async def is_user_banned(self, user_id: int) -> bool:
        """检查用户是否被封禁。"""
        async with self._database.session() as session:
            user_repo = UserRepository(session)
            user = await user_repo.get_user(user_id)
            if not user:
                return True  # 如果用户不存在，默认封禁
            return user.is_banned

    async def register_admin_users_from_repo(self) -> None:
        """加载所有管理员用户。"""
        async with self._database.session() as session:
            user_repo = UserRepository(session)
            admin_users = await user_repo.list_admin_users()
            self._registered_admin_ids = {user.id for user in admin_users}
            self._registered_admin_ids.add(self.WEB_ADMIN_ID)  # 将 Web 管理员 ID 添加到已注册的管理员集合中

    def get_registered_admin_ids(self) -> set[int]:
        """获取已注册的管理员用户ID集合。"""
        return self._registered_admin_ids

    # VIP
    async def set_user_vip_level(self, user_id: int, vip: VIPTier) -> None:
        """设置用户的VIP等级。"""
        async with self._database.session() as session:
            await self.set_user_vip_level_in_session(session, user_id, vip)

    async def set_user_vip_level_in_session(self, session, user_id: int, vip: VIPTier) -> None:
        user_repo = UserRepository(session)
        user = await user_repo.get_user(user_id)
        if not user:
            raise UserNotFoundError(user_id)

        user.vip_level = vip.level
        user.listing_ttl_minutes = vip.listing_ttl_minutes
        user.monthly_trades_limit = vip.monthly_trades_limit
        user.daily_trades_limit = vip.daily_trades_limit
        user.concurrent_trades_limit = vip.concurrent_trades_limit
        user.monthly_listings_limit = vip.monthly_listings_limit
        user.daily_listings_limit = vip.daily_listings_limit
        user.concurrent_listings_limit = vip.concurrent_listings_limit

        await session.flush()

    async def add_user_donation(self, user_id: int, donation: float) -> None:
        """增加用户的累计捐助金额，并更新VIP等级。"""
        async with self._database.session() as session:
            user_repo = UserRepository(session)
            user = await user_repo.get_user(user_id)
            if not user:
                raise UserNotFoundError(user_id)

            user.total_donated += donation
            vip = VIP.tier_by_donation(user.total_donated)
            user.vip_level = vip.level
            user.listing_ttl_minutes = vip.listing_ttl_minutes
            user.monthly_trades_limit = vip.monthly_trades_limit
            user.daily_trades_limit = vip.daily_trades_limit
            user.concurrent_trades_limit = vip.concurrent_trades_limit
            user.monthly_listings_limit = vip.monthly_listings_limit
            user.daily_listings_limit = vip.daily_listings_limit
            user.concurrent_listings_limit = vip.concurrent_listings_limit

            await session.flush()
