"""数据持久化服务：数据库读写操作 (DAO / ORM)。"""

from datetime import datetime
from typing import Optional
from discord import Locale
from sqlalchemy import or_, select

from dcbot.common.types import ListingAmount, ListingDetail, ListingMethod, ListingRate, PermissionLevel, TicketRating, UserTradeDomain, UserTradeType, UserTradeIntent
from dcbot.infrastructure.persistence.database import AsyncSession
from dcbot.infrastructure.persistence.models import (
    ListingModel,
    TicketModel,
    UserTradeReviewModel,
    UserModel,
)


class UserRepository:
    """用户表 (Users) 的数据访问对象。"""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_user(self, user_id: int) -> Optional[UserModel]:
        return await self._session.get(UserModel, user_id)

    async def list_users(
        self,
        *,
        user_id: Optional[int] = None,
        username_like: Optional[str] = None,
        is_banned: Optional[bool] = None,
        permission: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[UserModel]:
        """按条件分页查询用户（供管理面板使用）。"""
        stmt = select(UserModel)
        if user_id is not None:
            stmt = stmt.where(UserModel.id == user_id)
        if username_like:
            stmt = stmt.where(UserModel.username.like(f"%{username_like}%"))
        if is_banned is not None:
            stmt = stmt.where(UserModel.is_banned == is_banned)
        if permission is not None:
            stmt = stmt.where(UserModel.permission == permission)
        stmt = stmt.order_by(UserModel.id).limit(limit).offset(offset)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_reviews_by_user(self, user_id: int) -> list[UserTradeReviewModel]:
        """查询某用户的所有业务信用统计记录。"""
        stmt = select(UserTradeReviewModel).where(UserTradeReviewModel.user_id == user_id)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_reviews(
        self,
        *,
        user_id: Optional[int] = None,
        trade_domain: Optional[str] = None,
        trade_type: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[UserTradeReviewModel]:
        """按条件分页查询业务信用统计（供管理面板使用）。"""
        stmt = select(UserTradeReviewModel)
        if user_id is not None:
            stmt = stmt.where(UserTradeReviewModel.user_id == user_id)
        if trade_domain:
            stmt = stmt.where(UserTradeReviewModel.trade_domain == trade_domain)
        if trade_type:
            stmt = stmt.where(UserTradeReviewModel.trade_type == trade_type)
        stmt = stmt.order_by(
            UserTradeReviewModel.user_id,
            UserTradeReviewModel.trade_domain,
            UserTradeReviewModel.trade_type,
        ).limit(limit).offset(offset)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_admin_users(self) -> list[UserModel]:
        stmt = select(UserModel).where(UserModel.permission == PermissionLevel.ADMIN.value)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_user_review(
        self,
        user_id: int,
        trade_domain: UserTradeDomain,
        trade_type: UserTradeType
    ) -> UserTradeReviewModel:
        reviews = await self._session.scalars(
            select(UserTradeReviewModel).where(
                UserTradeReviewModel.user_id == user_id,
                UserTradeReviewModel.trade_domain == trade_domain.value,
                UserTradeReviewModel.trade_type == trade_type.value,
            )
        )
        result = reviews.all()
        if len(result) != 1:
            raise ValueError(
                f"Expected exactly one review for user_id={user_id}, trade_domain={trade_domain.value}, trade_type={trade_type.value}, but found {len(result)}."
            )
        return result[0]

    async def create(self, user_id: int, username: str, permission: PermissionLevel) -> UserModel:
        # 添加用户数据
        user = UserModel(id=user_id, username=username, permission=permission.value)
        self._session.add(user)

        # 添加用户业务信用数据（按业务类型隔离）
        for trade_domain in UserTradeDomain:
            for trade_type in UserTradeType:
                review = UserTradeReviewModel(
                    user_id=user_id,
                    trade_domain=trade_domain.value,
                    trade_type=trade_type.value,
                )
                self._session.add(review)

        await self._session.flush()  # 确保 user.id 被刷新到数据库
        return user

    async def update_locale(self, user_id: int, locale: Locale) -> None:
        user = await self._session.get(UserModel, user_id)
        if user:
            user.language = locale.value
            await self._session.flush()

    async def add_user_review_star(self, review: UserTradeReviewModel, stars: TicketRating) -> None:
        review.total_trades += 1
        review.total_score += stars.value
        if stars.value == 1:
            review.star_1 += 1
        elif stars.value == 2:
            review.star_2 += 1
        elif stars.value == 3:
            review.star_3 += 1
        elif stars.value == 4:
            review.star_4 += 1
        elif stars.value == 5:
            review.star_5 += 1
        await self._session.flush()


class ListingRepository:
    """挂单表 (Listings) 的数据访问对象。"""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, listing_id: int) -> Optional[ListingModel]:
        return await self._session.get(ListingModel, listing_id)

    async def list_all(
        self,
        *,
        is_active: Optional[bool] = None,
        creater_id: Optional[int] = None,
        trade_domain: Optional[str] = None,
        trade_type: Optional[str] = None,
        trade_intent: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ListingModel]:
        """按条件分页查询挂单（供管理面板使用）。"""
        stmt = select(ListingModel)
        if is_active is not None:
            stmt = stmt.where(ListingModel.is_active == is_active)
        if creater_id is not None:
            stmt = stmt.where(ListingModel.creater_id == creater_id)
        if trade_domain:
            stmt = stmt.where(ListingModel.trade_domain == trade_domain)
        if trade_type:
            stmt = stmt.where(ListingModel.trade_type == trade_type)
        if trade_intent:
            stmt = stmt.where(ListingModel.trade_intent == trade_intent)
        stmt = stmt.order_by(ListingModel.id.desc()).limit(limit).offset(offset)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def delete(self, listing: ListingModel) -> None:
        await self._session.delete(listing)
        await self._session.flush()

    async def has_same_listing(
        self,
        user_id: int,
        trade_domain: UserTradeDomain,
        trade_type: UserTradeType,
        trade_intent: UserTradeIntent,
        is_fixed_price: bool,
        detail: ListingDetail,
        amount: ListingAmount,
        rate: ListingRate,
        method: ListingMethod,
    ) -> bool:
        stmt = (
            select(ListingModel).filter_by(
                creater_id=user_id,
                trade_domain=trade_domain.value,
                trade_type=trade_type.value,
                trade_intent=trade_intent.value,
                is_fixed_price=is_fixed_price,
                detail=detail.value,
                amount=amount.value,
                rate=rate.value,
                method=method.value,
                is_active=True,
            )
        )
        result = await self._session.execute(stmt)

        if result.scalars().first():
            return True
        return False

    async def list_active(self) -> list[ListingModel]:
        stmt = select(ListingModel).where(ListingModel.is_active == True)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_active_expired(self, now: datetime) -> list[ListingModel]:
        stmt = select(ListingModel).where(
            ListingModel.is_active == True,
            ListingModel.expires_at.isnot(None),
            ListingModel.expires_at < now,
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def list_inactive_with_message(self) -> list[ListingModel]:
        stmt = select(ListingModel).where(
            ListingModel.is_active == False,
            ListingModel.message_id.isnot(None),
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_active_ids(self, ids: list[int]) -> set[int]:
        if not ids:
            return set()
        stmt = select(ListingModel.id).where(ListingModel.id.in_(ids), ListingModel.is_active == True)
        result = await self._session.execute(stmt)
        return set(result.scalars().all())

    async def create(
        self,
        creater_id: int,
        trade_domain: UserTradeDomain,
        trade_type: UserTradeType,
        trade_intent: UserTradeIntent,
        is_fixed_price: bool,
        detail: ListingDetail,
        amount: ListingAmount,
        rate: ListingRate,
        method: ListingMethod,
        expires_at: datetime,
    ) -> ListingModel:
        listing = ListingModel(
            creater_id=creater_id,
            trade_domain=trade_domain.value,
            trade_type=trade_type.value,
            trade_intent=trade_intent.value,
            detail=detail.value,
            amount=amount.value,
            rate=rate.value,
            method=method.value,
            is_fixed_price=is_fixed_price,
            is_active=True,  # 默认创建的挂单为激活状态
            closed_at=None,  # 初始状态下挂单未关闭
            expires_at=expires_at,  # 创建时快照：created_at + 用户当时 TTL
        )
        self._session.add(listing)
        await self._session.flush()  # 确保 listing.id 被刷新到数据库
        return listing


class TicketRepository:
    """交易记录表 (Tickets) 的数据访问对象。"""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, ticket_id: int) -> Optional[TicketModel]:
        return await self._session.get(TicketModel, ticket_id)

    async def list_all(
        self,
        *,
        ticket_id: Optional[int] = None,
        is_active: Optional[bool] = None,
        dispute: Optional[bool] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[TicketModel]:
        """按条件分页查询工单（供管理面板使用）。"""
        stmt = select(TicketModel)
        if ticket_id is not None:
            stmt = stmt.where(TicketModel.id == ticket_id)
        if is_active is not None:
            stmt = stmt.where(TicketModel.is_active == is_active)
        if dispute is not None:
            cond = or_(TicketModel.is_lister_dispute == True, TicketModel.is_responder_dispute == True)  # noqa: E712
            stmt = stmt.where(cond if dispute else ~cond)
        stmt = stmt.order_by(TicketModel.id.desc()).limit(limit).offset(offset)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_list_active(self) -> list[TicketModel]:
        stmt = select(TicketModel).where(TicketModel.is_active == True)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_list_active_expired(self, now: datetime) -> list[TicketModel]:
        stmt = select(TicketModel).where(
            TicketModel.is_active == True,
            TicketModel.is_lister_dispute == False,
            TicketModel.is_responder_dispute == False,
            TicketModel.expires_at.isnot(None),
            TicketModel.expires_at < now,
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_list_inactive_with_channel(self) -> list[TicketModel]:
        stmt = select(TicketModel).where(
            TicketModel.is_active == False,
            TicketModel.channel_id.isnot(None),
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_list_active_with_channel_id(self, channel_id: int) -> list[TicketModel]:
        stmt = select(TicketModel).where(
            TicketModel.is_active == True,
            TicketModel.channel_id == channel_id,
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def create(
        self,
        lister_id: int,
        responder_id: int,
        monitor_id: int,
        trade_domain: UserTradeDomain,
        trade_type: UserTradeType,
        detail: ListingDetail,
        amount: ListingAmount,
        rate: ListingRate,
        method: ListingMethod,
        expires_at: datetime,
    ) -> TicketModel:
        ticket = TicketModel(
            lister_id=lister_id,
            responder_id=responder_id,
            monitor_id=monitor_id,
            trade_domain=trade_domain.value,
            trade_type=trade_type.value,
            detail=detail.value,
            amount=amount.value,
            rate=rate.value,
            method=method.value,
            expires_at=expires_at,
        )
        self._session.add(ticket)
        await self._session.flush()
        return ticket
