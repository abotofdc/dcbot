"""挂单管理子系统：管理挂单的完整生命周期（创建、校验、上架、锁定、完成、撤销）。"""
import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable

import discord

from dcbot.application.sync import Band, SyncService
from dcbot.common.types import ListingDetail, ListingAmount, ListingRate, ListingMethod, PermissionLevel, UserTradeDomain, UserTradeIntent, UserTradeType
from dcbot.error import DuplicateListingError, ListingNotFoundError, NoPermissionError, UserNotFoundError
from dcbot.infrastructure.auth.service import UserAccountService
from dcbot.infrastructure.channel.service import ChannelAdaptor
from dcbot.infrastructure.persistence.database import Database
from dcbot.infrastructure.persistence.models import ListingModel
from dcbot.infrastructure.persistence.repositories import ListingRepository, UserRepository

logger = logging.getLogger(__name__)


class ListingService:
    """挂单管理子系统 (Listing Subsystem)。"""

    _LISTING_BUTTON_RE = re.compile(r"button:(?:contract|delete|edit|info):(\d+)")

    def __init__(
        self, database: Database, channel_adaptor: ChannelAdaptor, auth_service: UserAccountService, dry_run: bool = False
    ) -> None:
        self._guild: discord.Guild | None = None
        self._database = database
        self._channel_adaptor = channel_adaptor
        self._auth_service = auth_service
        self._dry_run = dry_run
        # 无 interaction 的挂单渲染器（由组装点从 presentation 注入，避免 domain -> presentation 反向依赖）
        self._listing_renderer: Callable[[ListingModel, discord.TextChannel], Awaitable[int]] | None = None
        self._category_cache: dict[UserTradeDomain, discord.CategoryChannel] = {}
        self._channel_cache: dict[UserTradeDomain, dict[UserTradeType, dict[UserTradeIntent, discord.TextChannel]]] = {
            domain: {} for domain in UserTradeDomain
        }
        self._reverse_channel_map: dict[int, tuple[UserTradeDomain, UserTradeType, UserTradeIntent]] = {}

    def set_listing_renderer(self, renderer: Callable[[ListingModel, discord.TextChannel], Awaitable[int]]) -> None:
        """注入无 interaction 的挂单渲染器（巡检重发用）。"""
        self._listing_renderer = renderer

    async def init_default_dc_channels(self, guild: discord.Guild) -> None:
        """初始化默认的挂单频道分类和频道。"""
        self._guild = guild

        # 为每个业务领域创建一个分类
        for domain in UserTradeDomain:
            category = await self._channel_adaptor.create_category(
                guild=guild, category_name=f"♾️{domain.value}"
            )
            self._category_cache[domain] = category

        # 在每个分类下创建对应板块
        for domain in UserTradeDomain:
            category = self._category_cache.get(domain)
            if category is None:
                raise ValueError(f"Category for domain {domain} not found.")

            for trade_type in UserTradeType:
                for trade_intent in UserTradeIntent:
                    mark = "🔴" if trade_intent == UserTradeIntent.WTB else "🟢"
                    channel_name = f"{mark}{trade_type.value}-{trade_intent.value}"
                    channel = await self._channel_adaptor.create_public_channel_readonly(
                        guild=guild, category=category, channel_name=channel_name
                    )
                    self._channel_cache.setdefault(domain, {}).setdefault(trade_type, {})[trade_intent] = channel
                    self._reverse_channel_map[channel.id] = (domain, trade_type, trade_intent)

    # async def remove_default_category(self, guild: discord.Guild) -> None:
    #     """删除默认的挂单分类及其下的所有频道，仅供测试使用，生产环境请谨慎调用"""
    #     for domain in UserTradeDomain:
    #         await self._channel_adaptor.delete_category_recursively(
    #             guild=guild, category_name=f"{domain.value}-listings"
    #         )

    async def create_listing(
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
    ) -> tuple[ListingModel, discord.TextChannel]:
        """创建一条新的挂单记录"""
        async with self._database.session() as session:
            # 1. 检查交易/挂单次数是否达到上限
            user_repo = UserRepository(session)
            user = await user_repo.get_user(user_id)
            if not user:
                raise UserNotFoundError(user_id)
            if user.is_banned:
                raise NoPermissionError(user_id)
            if user.concurrent_listings_cur >= user.concurrent_listings_limit:
                raise NoPermissionError(user_id)  # 如果用户已达到同时存在的最大挂单数量，则不允许挂单
            if user.monthly_listings_cur >= user.monthly_listings_limit:
                raise NoPermissionError(user_id)  # 如果用户已达到每月挂单上限，则不允许挂单
            if user.daily_listings_cur >= user.daily_listings_limit:
                raise NoPermissionError(user_id)  # 如果用户已达到每日挂单上限，则不允许挂单
            if user.daily_trades_cur >= user.daily_trades_limit:
                raise NoPermissionError(user_id)  # 如果用户已达到每日交易上限，此时挂单也没有意义，因此不允许挂单
            if user.monthly_trades_cur >= user.monthly_trades_limit:
                raise NoPermissionError(user_id)  # 如果用户已达到每月交易上限，此时挂单也没有意义，因此不允许挂单

            user.concurrent_listings_cur += 1
            user.monthly_listings_cur += 1
            user.daily_listings_cur += 1

            # 2. 检查是否该用户名下是否存在完全相同的挂单
            listing_repo = ListingRepository(session)
            if await listing_repo.has_same_listing(
                user_id=user_id, trade_domain=trade_domain, trade_type=trade_type, trade_intent=trade_intent,
                is_fixed_price=is_fixed_price, detail=detail, amount=amount, rate=rate, method=method
            ):
                raise DuplicateListingError(
                    user_id=user_id, trade_domain=trade_domain.value, trade_type=trade_type.value,
                    trade_intent=trade_intent.value, detail=detail.value
                )

            # 3. 在数据库中创建新的挂单记录（过期时间 = 创建时刻 + 用户当时 TTL 快照）
            expires_at = datetime.now(timezone.utc) + timedelta(minutes=user.listing_ttl_minutes)
            listing = await listing_repo.create(
                creater_id=user_id, trade_domain=trade_domain, trade_type=trade_type, trade_intent=trade_intent,
                is_fixed_price=is_fixed_price, detail=detail, amount=amount, rate=rate, method=method,
                expires_at=expires_at
            )
            await session.flush()  # 确保在提交事务前，所有的更改都已刷新到数据库中

            # 4. 找到对应的频道
            channel = self._channel_cache.get(trade_domain, {}).get(trade_type, {}).get(trade_intent)
            if channel is None:
                raise ValueError(
                    f"Channel for domain {trade_domain}, type {trade_type}, intent {trade_intent} not found."
                )

            return listing, channel

    async def edit_listing(
        self,
        user_id: int,
        listing_id: int,
        rate: ListingRate,
        method: ListingMethod,
    ) -> tuple[ListingModel, discord.TextChannel, discord.message.Message | None]:
        """编辑挂单记录"""
        async with self._database.session() as session:
            # 1. 检查用户是否存在
            user_repo = UserRepository(session)
            user = await user_repo.get_user(user_id)
            if not user:
                raise UserNotFoundError(user_id)

            # 2. 检查挂单是否存在
            listing_repo = ListingRepository(session)
            listing = await listing_repo.get(listing_id)
            if not listing:
                raise ListingNotFoundError(listing_id)

            # 3. 检查用户是否有权限编辑该挂单
            if user.permission != PermissionLevel.ADMIN.value:
                if listing.creater_id != user_id:
                    raise NoPermissionError(user_id)

            # 4. 检查挂单是否已达到编辑次数上限
            if listing.edit_limit_cur >= listing.edit_limit_max:
                raise NoPermissionError(user_id)  # 如果挂单已达到最大编辑次数，则不允许编辑

            listing.edit_limit_cur += 1  # 增加编辑次数

            # 如果修改后导致挂单与其他挂单完全相同，则不允许编辑
            if await listing_repo.has_same_listing(
                user_id=listing.creater_id, trade_domain=UserTradeDomain(listing.trade_domain),
                trade_type=UserTradeType(listing.trade_type), trade_intent=UserTradeIntent(listing.trade_intent),
                is_fixed_price=listing.is_fixed_price, detail=ListingDetail(listing.detail),
                amount=ListingAmount(listing.amount), rate=rate, method=method
            ):
                raise DuplicateListingError(
                    user_id=user_id, trade_domain=listing.trade_domain, trade_type=listing.trade_type,
                    trade_intent=listing.trade_intent, detail=listing.detail
                )

            # 5. 更新挂单记录
            listing.rate = rate.value
            listing.method = method.value
            await session.flush()  # 确保在提交事务前，所有的更改都已刷新到数据库中

        if self._guild is None:
            raise ValueError("Guild is not set. Please initialize the guild before editing listings.")

        channel = None
        if listing.channel_id is not None:
            channel = await self._channel_adaptor.get_channel_by_id(self._guild, listing.channel_id)
        if channel is None:
            trade_domain = UserTradeDomain(listing.trade_domain)
            trade_type = UserTradeType(listing.trade_type)
            trade_intent = UserTradeIntent(listing.trade_intent)
            channel = self._channel_cache.get(trade_domain, {}).get(trade_type, {}).get(trade_intent)
        if channel is None:
            raise ValueError(
                f"Channel for domain {listing.trade_domain}, type {listing.trade_type}, intent {listing.trade_intent} not found."
            )

        message = None
        if listing.message_id is not None:
            message = await channel.fetch_message(listing.message_id)

        return listing, channel, message

    async def register_listing(self, channel_id, message_id, listing_id) -> None:
        """注册挂单消息的频道和消息ID"""
        async with self._database.session() as session:
            listing_repo = ListingRepository(session)
            listing = await listing_repo.get(listing_id)
            if not listing:
                raise ListingNotFoundError(listing_id)

            listing.channel_id = channel_id
            listing.message_id = message_id
            await session.flush()  # 确保在提交事务前，所有的更改都已刷新到数据库中

    async def get_owner_of_listing(self, listing_id: int) -> int:
        """获取挂单的创建者ID"""
        async with self._database.session() as session:
            listing_repo = ListingRepository(session)
            listing = await listing_repo.get(listing_id)
            if not listing:
                raise ListingNotFoundError(listing_id)

            return listing.creater_id

    def get_channel_info(self, channel_id: int) -> tuple[UserTradeDomain, UserTradeType, UserTradeIntent] | None:
        """根据频道ID获取对应的交易领域、类型和意图"""
        return self._reverse_channel_map.get(channel_id)

    async def inactive_listing(self, user_id: int, listing_id: int) -> None:
        """将挂单记录设为不活跃（即删除挂单消息，但保留数据库记录"""
        async with self._database.session() as session:
            # 1. 检查用户是否存在
            user_repo = UserRepository(session)
            user = await user_repo.get_user(user_id)
            if not user:
                raise UserNotFoundError(user_id)

            # 2. 检查挂单是否存在
            listing_repo = ListingRepository(session)
            listing = await listing_repo.get(listing_id)
            if not listing:
                raise ListingNotFoundError(listing_id)

            # 3. 检查用户是否有权限删除该挂单
            if user.permission != PermissionLevel.ADMIN.value:
                if listing.creater_id != user_id:
                    raise NoPermissionError(user_id)

            # 4. 将数据库中的挂单记录设为不活跃，并更新用户的当前挂单数量
            await self._deactivate_listing(session, listing, user)

        # 5. 删除挂单消息（如果存在），并将挂单设为不活跃
        # 接下来的操作须考虑数据库和discord可能不一致
        # 原则: 不管挂单是否活跃，是否注册，都应尽可能地删除挂单消息
        # 尝试通过channel_id和message_id删除挂单消息
        if await self._delete_listing_message_by_id(listing.channel_id, listing.message_id) is None:
            # 尝试通过trade_domain, trade_type, trade_intent找到对应的频道，通过message_id删除挂单消息
            trade_domain = UserTradeDomain(listing.trade_domain)
            trade_type = UserTradeType(listing.trade_type)
            trade_intent = UserTradeIntent(listing.trade_intent)
            channel = self._channel_cache.get(trade_domain, {}).get(trade_type, {}).get(trade_intent)
            await self._delete_listing_message_by_mix(channel, listing.message_id)
            # 如果还是找不到，目前就只能放弃删除挂单消息，等待巡检时删除

    async def force_deactivate_listing(self, listing_id: int) -> ListingModel:
        """管理员强制下架挂单：不校验所有权，回滚挂单所有者的并发计数。"""
        async with self._database.session() as session:
            listing_repo = ListingRepository(session)
            user_repo = UserRepository(session)
            listing = await listing_repo.get(listing_id)
            if not listing:
                raise ListingNotFoundError(listing_id)
            if not listing.is_active:
                return listing  # 已下架，幂等返回
            owner = await user_repo.get_user(listing.creater_id)
            await self._deactivate_listing(session, listing, owner)
        # 尽力删除 Discord 上的挂单消息；失败留给巡检兜底
        await self._delete_listing_message_best_effort(listing)
        return listing

    async def reactivate_listing(self, listing_id: int) -> ListingModel:
        """管理员重新上架挂单：置活跃、重置过期时间、回滚并发计数并重发消息。"""
        async with self._database.session() as session:
            listing_repo = ListingRepository(session)
            user_repo = UserRepository(session)
            listing = await listing_repo.get(listing_id)
            if not listing:
                raise ListingNotFoundError(listing_id)
            if listing.is_active:
                return listing  # 已在架，幂等返回
            owner = await user_repo.get_user(listing.creater_id)
            if not owner:
                raise UserNotFoundError(listing.creater_id)
            listing.is_active = True
            listing.closed_at = None
            listing.expires_at = datetime.now(timezone.utc) + timedelta(minutes=owner.listing_ttl_minutes)
            owner.concurrent_listings_cur += 1
            await session.flush()
        # 重发挂单消息（若消息已不存在）；失败留给巡检兜底
        await self._ensure_listing_message(listing)
        return listing

    async def _delete_listing_message_by_id(self, channel_id: int | None, message_id: int | None) -> int | None:
        if channel_id is None or message_id is None:
            return None

        if self._guild is None:
            return None

        channel = await self._channel_adaptor.get_channel_by_id(self._guild, channel_id)
        if channel is None:
            return None

        message = await channel.fetch_message(message_id)
        if message:
            await message.delete()
            return message_id
        return None

    async def _delete_listing_message_by_mix(
        self, channel: discord.TextChannel | None, message_id: int | None
    ) -> int | None:
        if message_id is None or channel is None:
            return None

        message = await channel.fetch_message(message_id)
        if message:
            await message.delete()
            return message_id
        return None

    # ------------------------------------------------------------------
    # 巡检（SyncService 总线）注册与三遍扫描
    # ------------------------------------------------------------------

    def register_sync_tasks(self, bus: SyncService) -> None:
        bus.register(self._expire_pass, band=Band.FAST, name="listing.expire")
        bus.register(self._reconcile_pass, band=Band.NORMAL, name="listing.reconcile")
        bus.register(self._orphan_scan, band=Band.SLOW, name="listing.orphan_scan")

    async def _deactivate_listing(self, session, listing: ListingModel, user) -> None:
        """置挂单非活跃并回滚用户的并发挂单计数（与 inactive_listing 共享同一实现）。"""
        listing.is_active = False
        listing.closed_at = discord.utils.utcnow()
        if user is not None:
            user.concurrent_listings_cur = max(0, user.concurrent_listings_cur - 1)
        await session.flush()

    async def _expire_pass(self) -> None:
        """FAST：纯 DB 过期扫描。只改状态与计数，消息删除交给 NORMAL 频段。"""
        now = datetime.now(timezone.utc)
        async with self._database.session() as session:
            listing_repo = ListingRepository(session)
            user_repo = UserRepository(session)
            expired = await listing_repo.list_active_expired(now)
            for listing in expired:
                try:
                    user = await user_repo.get_user(listing.creater_id)
                    await self._deactivate_listing(session, listing, user)
                    logger.info("listing.expire: id=%s, user_id=%s", listing.id, listing.creater_id)
                except Exception:
                    logger.exception("listing.expire failed: id=%s", listing.id)

    async def _reconcile_pass(self) -> None:
        """NORMAL：触达 Discord 的对账（删除侧 + 重发侧）。"""
        if self._guild is None:
            return

        # 删除：非活跃，但数据库中的消息定位仍在
        async with self._database.session() as session:
            repo = ListingRepository(session)
            inactive = await repo.list_inactive_with_message()
        for listing in inactive:
            try:
                await self._delete_listing_message_best_effort(listing)
                logger.info("listing.reconcile: delete id=%s", listing.id)
            except Exception:
                logger.exception("listing.reconcile delete failed: id=%s", listing.id)

        # 重发侧：活跃但消息丢失
        async with self._database.session() as session:
            repo = ListingRepository(session)
            active = await repo.list_active()
        for listing in active:
            try:
                await self._ensure_listing_message(listing)
                logger.info("listing.reconcile: repost id=%s", listing.id)
            except Exception:
                logger.exception("listing.reconcile repost failed: id=%s", listing.id)

    async def _orphan_scan(self) -> None:
        """SLOW：扫挂单频道历史，按按钮 custom_id 反解 list_id，删孤儿并去重。"""
        if self._guild is None:
            return

        found: dict[int, list[discord.Message]] = {}
        for channel in self._iter_listing_channels():
            async for msg in channel.history(limit=None):
                list_id = self._parse_listing_id_from_message(msg)
                if list_id is not None:
                    found.setdefault(list_id, []).append(msg)

        if not found:
            return

        async with self._database.session() as session:
            repo = ListingRepository(session)
            active_ids = await repo.get_active_ids(list(found.keys()))

        for list_id, msgs in found.items():
            if list_id not in active_ids:
                for m in msgs:
                    await self._safe_delete_message(m)
                    logger.info("listing.orphan_scan: delete orphan message=%s for list_id=%s", m.id, list_id)
            elif len(msgs) > 1:
                # 去重：同 list_id 只保留最新一条（按 message id 排序）
                for m in sorted(msgs, key=lambda m: m.id, reverse=True)[1:]:
                    await self._safe_delete_message(m)
                    logger.info("listing.orphan_scan: delete duplicate message=%s for list_id=%s", m.id, list_id)

    # ------------------------------------------------------------------
    # 巡检内部辅助
    # ------------------------------------------------------------------

    async def _delete_listing_message_best_effort(self, listing: ListingModel) -> None:
        if self._dry_run:
            logger.info("[dry_run] listing.delete id=%s", listing.id)
            return
        try:
            deleted = await self._delete_listing_message_by_id(listing.channel_id, listing.message_id)
        except discord.NotFound:
            deleted = None
        except Exception:
            logger.exception("listing delete by id failed: id=%s", listing.id)
            deleted = None

        if deleted is None:
            try:
                domain = UserTradeDomain(listing.trade_domain)
                ttype = UserTradeType(listing.trade_type)
                intent = UserTradeIntent(listing.trade_intent)
                channel = self._channel_cache.get(domain, {}).get(ttype, {}).get(intent)
                await self._delete_listing_message_by_mix(channel, listing.message_id)
            except discord.NotFound:
                pass
            except Exception:
                logger.exception("listing delete by mix failed: id=%s", listing.id)

    async def _ensure_listing_message(self, listing: ListingModel) -> None:
        channel = await self._resolve_listing_channel(listing)
        if channel is None:
            logger.warning("listing.reconcile: no channel for id=%s", listing.id)
            return

        if listing.message_id is not None:
            if not await self._message_missing(channel, listing.message_id):
                return  # 消息还在，无需重发

        if self._listing_renderer is None:
            logger.warning("listing.reconcile: no renderer for id=%s", listing.id)
            return
        if self._dry_run:
            logger.info("[dry_run] listing.repost id=%s", listing.id)
            return

        message_id = await self._listing_renderer(listing, channel)
        await self.register_listing(channel.id, message_id, listing.id)

    async def _resolve_listing_channel(self, listing: ListingModel) -> discord.TextChannel | None:
        if self._guild is None:
            return None
        if listing.channel_id is not None:
            try:
                channel = await self._channel_adaptor.get_channel_by_id(self._guild, listing.channel_id)
            except discord.NotFound:
                channel = None
            if channel is not None:
                return channel
        domain = UserTradeDomain(listing.trade_domain)
        ttype = UserTradeType(listing.trade_type)
        intent = UserTradeIntent(listing.trade_intent)
        return self._channel_cache.get(domain, {}).get(ttype, {}).get(intent)

    async def _message_missing(self, channel: discord.TextChannel, message_id: int) -> bool:
        try:
            await channel.fetch_message(message_id)
            return False
        except discord.NotFound:
            return True
        except Exception:
            # 瞬时错误（429/5xx/超时）本轮跳过，避免误重发
            return False

    def _iter_listing_channels(self) -> list[discord.TextChannel]:
        channels: list[discord.TextChannel] = []
        for type_map in self._channel_cache.values():
            for intent_map in type_map.values():
                channels.extend(intent_map.values())
        return channels

    def _parse_listing_id_from_message(self, message: discord.Message) -> int | None:
        for comp in message.components:
            for child in getattr(comp, "children", []):
                custom_id = getattr(child, "custom_id", None)
                if custom_id:
                    m = self._LISTING_BUTTON_RE.match(custom_id)
                    if m:
                        return int(m.group(1))
        return None

    async def _safe_delete_message(self, message: discord.Message) -> None:
        if self._dry_run:
            logger.info("[dry_run] orphan delete message=%s", message.id)
            return
        try:
            await message.delete()
        except discord.NotFound:
            pass
        except Exception:
            logger.exception("orphan delete failed: message=%s", message.id)
