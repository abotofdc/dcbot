"""管理面板服务层：对数据库的只读查询与高频管理写操作。

设计约定：
- 所有读写都复用现有的 `Database.session()` 与 Repository，不直接拼 SQL；
- 涉及 Discord 侧副作用的写操作（下架挂单、完结工单）复用 domain service；
- 与 Bot 同进程运行，因此不存在跨进程 SQLite 锁问题。
"""

import json
from datetime import datetime
from typing import Any, Optional

from dcbot.common.types import PermissionLevel
from dcbot.domain.listing.service import ListingService
from dcbot.domain.ticket.service import TicketService
from dcbot.domain.vip.policy import VIP, VIPTiers
from dcbot.error import ListingNotFoundError, TicketNotFoundError, UserNotFoundError
from dcbot.infrastructure.auth.service import UserAccountService
from dcbot.infrastructure.persistence.database import Database
from dcbot.infrastructure.persistence.models import ListingModel, TicketModel, UserModel, UserTradeReviewModel
from dcbot.infrastructure.persistence.repositories import ListingRepository, TicketRepository, UserRepository


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _parse_chat_archive(archive: str) -> list[dict[str, Any]]:
    """解析工单聊天存档 JSON 字符串为消息列表。

    chat_archive 由 ChannelAdaptor.archive_channel_chat 序列化得到，结构为
    ``[{"id", "author_id", "author_name", "content", "created_at", "attachments"}]``。
    Discord snowflake ID 可能超过 JS 安全整数范围，统一转为字符串返回。
    """
    if not archive:
        return []
    try:
        data = json.loads(archive)
    except (ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    messages: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        msg_id = item.get("id")
        author_id = item.get("author_id")
        messages.append({
            "id": str(msg_id) if msg_id is not None else None,
            "author_id": str(author_id) if author_id is not None else None,
            "author_name": item.get("author_name", ""),
            "content": item.get("content", ""),
            "created_at": item.get("created_at"),
            "attachments": item.get("attachments") or [],
        })
    return messages


def _user_to_dict(user: UserModel) -> dict[str, Any]:
    return {
        # Discord snowflake ID 可能超过 JS 安全整数范围，统一转字符串
        "id": str(user.id),
        "username": user.username,
        "language": user.language,
        "created_at": _iso(user.created_at),
        "listing_ttl_minutes": user.listing_ttl_minutes,
        "total_donated": user.total_donated,
        "total_trades": user.total_trades,
        "monthly_trades_cur": user.monthly_trades_cur,
        "monthly_trades_limit": user.monthly_trades_limit,
        "daily_trades_cur": user.daily_trades_cur,
        "daily_trades_limit": user.daily_trades_limit,
        "concurrent_trades_cur": user.concurrent_trades_cur,
        "concurrent_trades_limit": user.concurrent_trades_limit,
        "monthly_listings_cur": user.monthly_listings_cur,
        "monthly_listings_limit": user.monthly_listings_limit,
        "daily_listings_cur": user.daily_listings_cur,
        "daily_listings_limit": user.daily_listings_limit,
        "concurrent_listings_cur": user.concurrent_listings_cur,
        "concurrent_listings_limit": user.concurrent_listings_limit,
        "is_banned": user.is_banned,
        "vip_level": user.vip_level,
        "permission": user.permission,
        "is_locale_auto_detect_enabled": user.is_locale_auto_detect_enabled,
        "version": user.version,
    }


def _review_to_dict(review: UserTradeReviewModel) -> dict[str, Any]:
    return {
        "id": review.id,
        "user_id": str(review.user_id),
        "trade_domain": review.trade_domain,
        "trade_type": review.trade_type,
        "total_trades": review.total_trades,
        "total_score": review.total_score,
        "average": round(review.total_score / review.total_trades, 2) if review.total_trades else None,
        "star_1": review.star_1,
        "star_2": review.star_2,
        "star_3": review.star_3,
        "star_4": review.star_4,
        "star_5": review.star_5,
    }


def _listing_to_dict(listing: ListingModel) -> dict[str, Any]:
    return {
        "id": listing.id,
        "creater_id": str(listing.creater_id),
        "trade_domain": listing.trade_domain,
        "trade_type": listing.trade_type,
        "trade_intent": listing.trade_intent,
        "is_fixed_price": listing.is_fixed_price,
        "channel_id": str(listing.channel_id) if listing.channel_id is not None else None,
        "message_id": str(listing.message_id) if listing.message_id is not None else None,
        "detail": listing.detail,
        "amount": listing.amount,
        "rate": listing.rate,
        "method": listing.method,
        "edit_limit_cur": listing.edit_limit_cur,
        "edit_limit_max": listing.edit_limit_max,
        "is_active": listing.is_active,
        "created_at": _iso(listing.created_at),
        "closed_at": _iso(listing.closed_at),
        "expires_at": _iso(listing.expires_at),
    }


def _ticket_to_dict(ticket: TicketModel, include_archive: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": ticket.id,
        "lister_id": str(ticket.lister_id),
        "responder_id": str(ticket.responder_id),
        "monitor_id": str(ticket.monitor_id),
        "channel_id": str(ticket.channel_id) if ticket.channel_id is not None else None,
        "trade_domain": ticket.trade_domain,
        "trade_type": ticket.trade_type,
        "detail": ticket.detail,
        "amount": ticket.amount,
        "rate": ticket.rate,
        "method": ticket.method,
        "lister_rating": ticket.lister_rating,
        "lister_comment": ticket.lister_comment,
        "responder_rating": ticket.responder_rating,
        "responder_comment": ticket.responder_comment,
        "is_lister_close": ticket.is_lister_close,
        "is_responder_close": ticket.is_responder_close,
        "is_active": ticket.is_active,
        "is_lister_dispute": ticket.is_lister_dispute,
        "is_responder_dispute": ticket.is_responder_dispute,
        "created_at": _iso(ticket.created_at),
        "closed_at": _iso(ticket.closed_at),
        "expires_at": _iso(ticket.expires_at),
    }
    if include_archive:
        data["chat_archive"] = ticket.chat_archive
        data["chat_messages"] = _parse_chat_archive(ticket.chat_archive)
    return data


class AdminService:
    """管理面板业务服务：只读查询 + 高频管理写操作。"""

    def __init__(
        self,
        database: Database,
        listing_service: ListingService,
        ticket_service: TicketService,
        auth_service: UserAccountService,
    ) -> None:
        self._database = database
        self._listing_service = listing_service
        self._ticket_service = ticket_service
        self._auth_service = auth_service

    # ------------------------------------------------------------------
    # 只读查询
    # ------------------------------------------------------------------

    @staticmethod
    def get_meta() -> dict[str, Any]:
        """返回面板渲染下拉框所需的静态元数据（VIP 档位与权限级别）。"""
        return {
            "vip_tiers": [
                {
                    "level": tier.value.level,
                    "icon": tier.value.icon,
                    "name": tier.value.name,
                    "min_donated": tier.value.min_donated,
                }
                for tier in VIPTiers
            ],
            "permissions": [p.value for p in PermissionLevel],
        }

    async def list_users(
        self,
        *,
        user_id: Optional[int] = None,
        username: Optional[str] = None,
        is_banned: Optional[bool] = None,
        permission: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        async with self._database.session() as session:
            repo = UserRepository(session)
            users = await repo.list_users(
                user_id=user_id,
                username_like=username,
                is_banned=is_banned,
                permission=permission,
                limit=limit,
                offset=offset,
            )
            return [_user_to_dict(u) for u in users]

    async def get_user(self, user_id: int) -> dict[str, Any]:
        async with self._database.session() as session:
            repo = UserRepository(session)
            user = await repo.get_user(user_id)
            if not user:
                raise UserNotFoundError(user_id)
            reviews = await repo.list_reviews_by_user(user_id)
            data = _user_to_dict(user)
            data["reviews"] = [_review_to_dict(r) for r in reviews]
            return data

    async def list_reviews(
        self,
        *,
        user_id: Optional[int] = None,
        trade_domain: Optional[str] = None,
        trade_type: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        async with self._database.session() as session:
            repo = UserRepository(session)
            reviews = await repo.list_reviews(
                user_id=user_id,
                trade_domain=trade_domain,
                trade_type=trade_type,
                limit=limit,
                offset=offset,
            )
            return [_review_to_dict(r) for r in reviews]

    async def list_listings(
        self,
        *,
        is_active: Optional[bool] = None,
        creater_id: Optional[int] = None,
        trade_domain: Optional[str] = None,
        trade_type: Optional[str] = None,
        trade_intent: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        async with self._database.session() as session:
            repo = ListingRepository(session)
            listings = await repo.list_all(
                is_active=is_active,
                creater_id=creater_id,
                trade_domain=trade_domain,
                trade_type=trade_type,
                trade_intent=trade_intent,
                limit=limit,
                offset=offset,
            )
            return [_listing_to_dict(l) for l in listings]

    async def list_tickets(
        self,
        *,
        ticket_id: Optional[int] = None,
        is_active: Optional[bool] = None,
        dispute: Optional[bool] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        async with self._database.session() as session:
            repo = TicketRepository(session)
            tickets = await repo.list_all(
                ticket_id=ticket_id,
                is_active=is_active,
                dispute=dispute,
                limit=limit,
                offset=offset,
            )
            return [_ticket_to_dict(t) for t in tickets]

    async def get_ticket(self, ticket_id: int) -> dict[str, Any]:
        async with self._database.session() as session:
            repo = TicketRepository(session)
            ticket = await repo.get(ticket_id)
            if not ticket:
                raise TicketNotFoundError(ticket_id)
            return _ticket_to_dict(ticket, include_archive=True)

    # ------------------------------------------------------------------
    # 高频写操作
    # ------------------------------------------------------------------

    async def set_user_banned(self, user_id: int, banned: bool) -> dict[str, Any]:
        async with self._database.session() as session:
            repo = UserRepository(session)
            user = await repo.get_user(user_id)
            if not user:
                raise UserNotFoundError(user_id)
            user.is_banned = banned
            await session.flush()
            return _user_to_dict(user)

    async def set_user_vip(self, user_id: int, vip_level: int) -> dict[str, Any]:
        valid_levels = {tier.value.level for tier in VIPTiers}
        if type(vip_level) is not int or vip_level not in valid_levels:
            raise ValueError(f"vip_level must be one of {sorted(valid_levels)}")
        await self._auth_service.set_user_vip_level(user_id, VIP.tier_by_level(vip_level))
        async with self._database.session() as session:
            user = await UserRepository(session).get_user(user_id)
            if not user:
                raise UserNotFoundError(user_id)
            return _user_to_dict(user)

    async def add_user_donation(self, user_id: int, donation: float) -> dict[str, Any]:
        if type(donation) not in (int, float) or donation < 0:
            raise ValueError("donation must be a non-negative number")
        await self._auth_service.add_user_donation(user_id, float(donation))
        async with self._database.session() as session:
            user = await UserRepository(session).get_user(user_id)
            if not user:
                raise UserNotFoundError(user_id)
            return _user_to_dict(user)

    async def set_user_permission(self, user_id: int, permission: str) -> dict[str, Any]:
        allowed = {p.value for p in PermissionLevel}
        if permission not in allowed:
            raise ValueError(f"permission must be one of {sorted(allowed)}")
        async with self._database.session() as session:
            repo = UserRepository(session)
            user = await repo.get_user(user_id)
            if not user:
                raise UserNotFoundError(user_id)
            user.permission = permission
            await session.flush()
            return _user_to_dict(user)

    # ------------------------------------------------------------------
    # 挂单 / 工单管理写操作
    # ------------------------------------------------------------------

    async def deactivate_listing(self, listing_id: int) -> dict[str, Any]:
        """管理员强制下架挂单。"""
        listing = await self._listing_service.force_deactivate_listing(listing_id)
        return _listing_to_dict(listing)

    async def reactivate_listing(self, listing_id: int) -> dict[str, Any]:
        """管理员重新上架挂单。"""
        listing = await self._listing_service.reactivate_listing(listing_id)
        return _listing_to_dict(listing)

    async def set_ticket_dispute(self, ticket_id: int, dispute: bool) -> dict[str, Any]:
        """管理员强制修改工单争议状态。"""
        await self._ticket_service.force_set_dispute_status(ticket_id, dispute)
        return await self.get_ticket(ticket_id)

    async def close_ticket(self, ticket_id: int) -> dict[str, Any]:
        """管理员强制完结工单（前置条件：争议状态已取消）。"""
        closed = await self._ticket_service.force_close_ticket(ticket_id)
        data = await self.get_ticket(ticket_id)
        data["closed"] = closed
        return data