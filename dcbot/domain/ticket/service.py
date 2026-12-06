import asyncio
import logging
import random
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable

import discord

import re

from dcbot.application.sync import Band, SyncService
from dcbot.common.types import TicketComment, TicketRating, UserTradeDomain, UserTradeType, ListingDetail, ListingAmount, ListingRate, ListingMethod
from dcbot.error import ListingNotActiveError, ListingNotFoundError, NoAdminUserError, NoPermissionError, SelfTradeError, TicketChannelCreationError, TicketChannelNotFoundError, TicketDisputeActiveError, TicketNotClosedError, TicketNotFoundError, UserLeaveError, UserNotFoundError, TicketChannelFullError
from dcbot.infrastructure.auth.service import UserAccountService
from dcbot.infrastructure.channel.service import ChannelAdaptor
from dcbot.infrastructure.file_storage.service import LocalFileAdaptor
from dcbot.infrastructure.persistence.database import Database
from dcbot.infrastructure.persistence.models import TicketModel, UserModel
from dcbot.infrastructure.persistence.repositories import ListingRepository, TicketRepository, UserRepository

logger = logging.getLogger(__name__)


class TicketService:
    TICKET_CHANNEL_MAX = 200
    MARKET_TICKET_CATEGORY_NAME = "Market Tickets"

    def __init__(
        self,
        database: Database,
        channel_adaptor: ChannelAdaptor,
        local_file_adaptor: LocalFileAdaptor,
        auth_service: UserAccountService,
        ticket_ttl_minutes: int,
        dry_run: bool = False,
    ) -> None:
        self._guild: discord.Guild | None = None
        self._database = database
        self._channel_adaptor = channel_adaptor
        self._local_file_adaptor = local_file_adaptor
        self._auth_service = auth_service
        self._ticket_ttl_minutes = ticket_ttl_minutes
        self._dry_run = dry_run
        # 无 interaction 的工单面板渲染器（由组装点从 presentation 注入）
        self._ticket_renderer: Callable[[TicketModel, discord.TextChannel], Awaitable[None]] | None = None

        self._ticket_category = None
        self._ticket_channel_cache: dict[int, discord.TextChannel] = {}
        self._ticket_channel_cache_lock = asyncio.Lock()  # 用于保护 _ticket_channel_cache 的锁

        self._completed_order_channel = None  # 用于存放已完成订单的频道

    def set_ticket_renderer(self, renderer: Callable[[TicketModel, discord.TextChannel], Awaitable[None]]) -> None:
        """注入无 interaction 的工单面板渲染器（巡检重建用）。"""
        self._ticket_renderer = renderer

    async def init_default_dc_channels(self, guild: discord.Guild) -> None:
        # 创建ticket分类
        self._guild = guild
        self._ticket_category = await self._channel_adaptor.create_category(
            guild=guild,
            category_name=self.MARKET_TICKET_CATEGORY_NAME
        )

        general_category = await self._channel_adaptor.create_category(guild=guild, category_name="General")
        self._completed_order_channel = await self._channel_adaptor.create_public_channel_readonly(
            guild=guild,
            channel_name="👌completed-orders",
            category=general_category
        )

    async def create_ticket(self,
                            listing_id: int,
                            responder_id: int) -> tuple[TicketModel,
                                                        discord.Member,
                                                        discord.TextChannel]:
        if self._guild is None or self._ticket_category is None:
            raise ValueError("Guild or ticket category is not initialized.")

        admin_ids = self._auth_service.get_registered_admin_ids()
        if len(admin_ids) == 0:
            raise NoAdminUserError()

        # 先随机选择一个管理员作为兜底的monitor
        monitor_id = random.choice(list(admin_ids))
        # 确认monitor的discord成员对象存在, 一般来说不会出现monitor离开服务器的情况
        monitor_member = await self._channel_adaptor.get_member_by_id(guild=self._guild, member_id=monitor_id)
        if monitor_member is None:
            for admin_id in admin_ids:
                # 如果随机选择的管理员不在服务器中，则尝试找到一个仍在服务器中的管理员作为monitor
                monitor_member = await self._channel_adaptor.get_member_by_id(guild=self._guild, member_id=admin_id)
                if monitor_member is not None:
                    monitor_id = admin_id
                    break
            if monitor_member is None:
                raise UserLeaveError(monitor_id)

        # 提前检查ticket channel数量是否已达上限，实际创建时再次检查
        async with self._ticket_channel_cache_lock:
            if len(self._ticket_channel_cache) >= self.TICKET_CHANNEL_MAX:
                raise TicketChannelFullError(self.TICKET_CHANNEL_MAX)

        async with self._database.session() as session:
            user_repo = UserRepository(session)
            listing_repo = ListingRepository(session)

            # 1. 获取挂单信息
            listing = await listing_repo.get(listing_id)
            if not listing:
                raise ListingNotFoundError(listing_id)
            # 校验挂单信息
            if not listing.is_active:  # 挂单已过期（如刚刚被关闭），则无法创建ticket
                raise ListingNotActiveError(listing_id)

            lister_id = listing.creater_id
            # 2. 获取lister和responder, 并检查他们的权限。
            # 注意此处抛出的异常可能是源于lister或responder的权限问题，因此需要明确指出是哪个用户没有权限
            lister = await user_repo.get_user(lister_id)
            responder = await user_repo.get_user(responder_id)

            if not lister:
                raise UserNotFoundError(lister_id)
            if not responder:
                raise UserNotFoundError(responder_id)
            if lister_id == responder_id:
                raise SelfTradeError(lister_id)  # 不允许用户与自己交易
            if lister.is_banned or responder.is_banned:
                raise NoPermissionError(lister_id if lister.is_banned else responder_id)

            # - lister 用量限制检查
            if lister.monthly_trades_cur >= lister.monthly_trades_limit:
                raise NoPermissionError(lister_id)
            if lister.daily_trades_cur >= lister.daily_trades_limit:
                raise NoPermissionError(lister_id)
            if lister.concurrent_trades_cur >= lister.concurrent_trades_limit:
                raise NoPermissionError(lister_id)
            # - responder 用量限制检查
            if responder.monthly_trades_cur >= responder.monthly_trades_limit:
                raise NoPermissionError(responder_id)
            if responder.daily_trades_cur >= responder.daily_trades_limit:
                raise NoPermissionError(responder_id)
            if responder.concurrent_trades_cur >= responder.concurrent_trades_limit:
                raise NoPermissionError(responder_id)

            # 3. 更新lister和responder的交易计数器
            lister.monthly_trades_cur += 1
            lister.daily_trades_cur += 1
            lister.concurrent_trades_cur += 1
            responder.monthly_trades_cur += 1
            responder.daily_trades_cur += 1
            responder.concurrent_trades_cur += 1
            # 因为交易还没完成，所以暂时不加total_trades

            # 4. 在数据库中创建ticket记录（过期时间 = 创建时刻 + 全局 TTL）
            ticket_repo = TicketRepository(session)
            expires_at = datetime.now(timezone.utc) + timedelta(minutes=self._ticket_ttl_minutes)
            ticket = await ticket_repo.create(
                lister_id=lister_id,
                responder_id=responder_id,
                monitor_id=monitor_id,
                trade_domain=UserTradeDomain(listing.trade_domain),
                trade_type=UserTradeType(listing.trade_type),
                detail=ListingDetail(listing.detail),
                amount=ListingAmount(listing.amount),
                rate=ListingRate(listing.rate),
                method=ListingMethod(listing.method),
                expires_at=expires_at,
            )

            session.add(ticket)
            await session.flush()  # 确保在提交事务前，所有的更改都已刷新到数据库中

        # 确认lister和responder的discord成员对象存在
        if lister_id == 0:
            lister_id = responder_id
            print(f"DEBUG: FIXED lister_id to {lister_id}")
        
        print(f"DEBUG: ACTUAL lister_id = {lister_id}, responder_id = {responder_id}")
        lister_member = await self._channel_adaptor.get_member_by_id(guild=self._guild, member_id=lister_id)
        responder_member = await self._channel_adaptor.get_member_by_id(guild=self._guild, member_id=responder_id)
        if lister_member is None:
            raise UserLeaveError(lister_id)
        if responder_member is None:
            raise UserLeaveError(responder_id)
        other_members = [
            await self._channel_adaptor.get_member_by_id(guild=self._guild,
                                                         member_id=admin_id)
            for admin_id in admin_ids
            if admin_id not in (lister_id, responder_id, monitor_id)
        ]
        members = [lister_member, responder_member, monitor_member] + [m for m in other_members if m is not None]

        # Получаем имя пользователя и категорию
        # Берем имена обоих пользователей
        lister_name = lister_member.name
        responder_name = responder_member.name
        # Объединяем их (например, lister-responder)
        combined_name = f"{lister_name}-{responder_name}"
        category_name = f"{ticket.trade_domain}-{ticket.trade_type}"
        ticket_channel_name = self.gen_ticket_channel_name(ticket.id, combined_name, category_name)
        async with self._ticket_channel_cache_lock:
            if len(self._ticket_channel_cache) >= self.TICKET_CHANNEL_MAX:
                raise TicketChannelFullError(self.TICKET_CHANNEL_MAX)  # 再次检查，确保不会超过上限

            channel = await self._channel_adaptor.create_private_channel(
                guild=self._guild,
                category=self._ticket_category,
                channel_name=ticket_channel_name,
                members=members,
            )
            if channel is None:
                raise TicketChannelCreationError()  # 如果创建失败，抛出异常

            self._ticket_channel_cache[ticket.id] = channel

        async with self._database.session() as session:
            ticket_repo = TicketRepository(session)
            ticket_id = ticket.id
            ticket = await ticket_repo.get(ticket_id)
            if not ticket:
                raise TicketNotFoundError(ticket_id)
            ticket.channel_id = channel.id
            await session.flush()

        return (ticket, lister_member, channel)

    async def create_donation_ticket(self, user_id: int) -> tuple[TicketModel, discord.Member, discord.TextChannel]:

        if self._guild is None or self._ticket_category is None:
            raise ValueError("Guild or ticket category is not initialized.")

        admin_ids = self._auth_service.get_registered_admin_ids()
        if len(admin_ids) == 0:
            raise NoAdminUserError()

        # Выбираем админа для мониторинга
        monitor_id = random.choice(list(admin_ids))
        monitor_member = await self._channel_adaptor.get_member_by_id(guild=self._guild, member_id=monitor_id)
        if monitor_member is None:
            for admin_id in admin_ids:
                monitor_member = await self._channel_adaptor.get_member_by_id(guild=self._guild, member_id=admin_id)
                if monitor_member is not None:
                    monitor_id = admin_id
                    break
            if monitor_member is None:
                raise UserLeaveError(monitor_id)

        # Создаем запись в базе (фейковое объявление)
        async with self._database.session() as session:
            ticket_repo = TicketRepository(session)
            expires_at = datetime.now(timezone.utc) + timedelta(minutes=self._ticket_ttl_minutes)
            
            # Создаем тикет с специальными данными для доната
            ticket = await ticket_repo.create(
                lister_id=user_id,  # Пользователь, который донатит
                responder_id=user_id,  # Тот же пользователь (для простоты)
                monitor_id=monitor_id,
                trade_domain=UserTradeDomain.WOWFOREVER_US,  # Заглушка
                trade_type=UserTradeType.ITEMS,  # Заглушка
                detail=ListingDetail("Donation Ticket"),
                amount=ListingAmount("0"),
                rate=ListingRate("0"),
                method=ListingMethod("Donation"),
                expires_at=expires_at,
            )
            session.add(ticket)
            await session.flush()

        # Создаем канал
        user_member = await self._channel_adaptor.get_member_by_id(guild=self._guild, member_id=user_id)
        if user_member is None:
            raise UserLeaveError(user_id)

        members = [user_member, monitor_member]
        ticket_channel_name = self.gen_ticket_channel_name(ticket.id, user_member.name, "donation")
        
        async with self._ticket_channel_cache_lock:
            channel = await self._channel_adaptor.create_private_channel(
                guild=self._guild,
                category=self._ticket_category,
                channel_name=ticket_channel_name,
                members=members,
            )
            if channel is None:
                raise TicketChannelCreationError()
            self._ticket_channel_cache[ticket.id] = channel

        async with self._database.session() as session:
            ticket_repo = TicketRepository(session)
            t = await ticket_repo.get(ticket.id)
            if t:
                t.channel_id = channel.id
                await session.flush()

        return ticket, user_member, channel

    async def create_custom_ticket(self, user_id: int, ticket_type: str) -> tuple[TicketModel, discord.Member, discord.TextChannel]:
        """Создает кастомный тикет (не привязанный к объявлению)."""
        if self._guild is None or self._ticket_category is None:
            raise ValueError("Guild or ticket category is not initialized.")

        admin_ids = self._auth_service.get_registered_admin_ids()
        if len(admin_ids) == 0:
            raise NoAdminUserError()

        monitor_id = random.choice(list(admin_ids))
        monitor_member = await self._channel_adaptor.get_member_by_id(guild=self._guild, member_id=monitor_id)
        if monitor_member is None:
            for admin_id in admin_ids:
                monitor_member = await self._channel_adaptor.get_member_by_id(guild=self._guild, member_id=admin_id)
                if monitor_member is not None:
                    monitor_id = admin_id
                    break
            if monitor_member is None:
                raise UserLeaveError(monitor_id)

        async with self._database.session() as session:
            ticket_repo = TicketRepository(session)
            expires_at = datetime.now(timezone.utc) + timedelta(minutes=self._ticket_ttl_minutes)
            
            ticket = await ticket_repo.create(
                lister_id=user_id,
                responder_id=user_id,
                monitor_id=monitor_id,
                trade_domain=UserTradeDomain.WOWFOREVER_US,
                trade_type=UserTradeType.ITEMS,
                detail=ListingDetail(f"Custom Ticket: {ticket_type}"),
                amount=ListingAmount("0"),
                rate=ListingRate("0"),
                method=ListingMethod("Custom"),
                expires_at=expires_at,
            )
            session.add(ticket)
            await session.flush()

        user_member = await self._channel_adaptor.get_member_by_id(guild=self._guild, member_id=user_id)
        if user_member is None:
            raise UserLeaveError(user_id)

        members = [user_member, monitor_member]
        clean_user = re.sub(r'[^a-zA-Z0-9а-яА-Я]', '', user_member.name)[:10].lower()
        clean_type = re.sub(r'[^a-zA-Z0-9]', '', ticket_type)[:10].lower()
        channel_name = f"ticket-{clean_user}-{clean_type}-{ticket.id}"
        
        async with self._ticket_channel_cache_lock:
            channel = await self._channel_adaptor.create_private_channel(
                guild=self._guild,
                category=self._ticket_category,
                channel_name=channel_name,
                members=members,
            )
            if channel is None:
                raise TicketChannelCreationError()
            self._ticket_channel_cache[ticket.id] = channel

        async with self._database.session() as session:
            ticket_repo = TicketRepository(session)
            t = await ticket_repo.get(ticket.id)
            if t:
                t.channel_id = channel.id
                await session.flush()

        return ticket, user_member, channel
    
    async def close_ticket(self, user_id: int, ticket_id: int) -> bool:
        """归档可能需要一定时间, 调用前需要defer"""
        async with self._database.session() as session:
            user_repo = UserRepository(session)
            ticket_repo = TicketRepository(session)

            ticket = await ticket_repo.get(ticket_id)
            if not ticket:
                raise TicketNotFoundError(ticket_id)

            channel = self._ticket_channel_cache.get(ticket.id)
            if channel is None:
                # 如果缓存中没有channel，则尝试从discord获取channel对象
                if self._guild is None:
                    raise ValueError("Guild is not initialized.")
                if ticket.channel_id is None:
                    raise ValueError("Ticket channel_id is None. Cannot retrieve channel.")
                channel = await self._channel_adaptor.get_channel_by_id(self._guild, ticket.channel_id)
                if channel is None:
                    raise TicketChannelNotFoundError(ticket.channel_id)  # 如果找不到channel，则抛出异常

            if user_id == ticket.lister_id:
                ticket.is_lister_close = True
                if ticket.lister_rating is None:
                    ticket.lister_rating = TicketRating.default().value  # 如果lister没有评分，则默认给5分
                if ticket.lister_comment is None:
                    ticket.lister_comment = TicketComment.default().value
            elif user_id == ticket.responder_id:
                ticket.is_responder_close = True
                if ticket.responder_rating is None:
                    ticket.responder_rating = TicketRating.default().value  # 如果responder没有评分，则默认给5分
                if ticket.responder_comment is None:
                    ticket.responder_comment = TicketComment.default().value
            elif user_id in self._auth_service.get_registered_admin_ids():
                ticket.is_lister_close = True
                ticket.is_responder_close = True
                if ticket.lister_rating is None:
                    ticket.lister_rating = TicketRating.default().value
                if ticket.lister_comment is None:
                    ticket.lister_comment = TicketComment.default().value
                if ticket.responder_rating is None:
                    ticket.responder_rating = TicketRating.default().value
                if ticket.responder_comment is None:
                    ticket.responder_comment = TicketComment.default().value  # 如果管理员关闭ticket，则默认给双方5分和默认评论
            else:
                raise NoPermissionError(user_id)
            await session.flush()

            if ticket.is_lister_dispute or ticket.is_responder_dispute:
                # 如果双方有一方处于争议状态，则不进行归档和删除channel的操作
                return False

            if ticket.is_lister_close and ticket.is_responder_close:
                # 如果双方都关闭了ticket，则归档聊天记录并删除ticket channel，更新双方状态信息
                lister = await user_repo.get_user(ticket.lister_id)
                responder = await user_repo.get_user(ticket.responder_id)
                lister_review = await user_repo.get_user_review(
                    ticket.lister_id,
                    UserTradeDomain(ticket.trade_domain),
                    UserTradeType(ticket.trade_type)
                )
                responder_review = await user_repo.get_user_review(
                    ticket.responder_id,
                    UserTradeDomain(ticket.trade_domain),
                    UserTradeType(ticket.trade_type)
                )

                # 逻辑上不可能出现这种情况，但为了防止出现意外情况，还是加上检查
                if lister is None or responder is None:
                    raise UserNotFoundError(ticket.lister_id if lister is None else ticket.responder_id)
                if ticket.lister_rating is None or ticket.responder_rating is None:
                    raise ValueError("Both lister and responder must have ratings before closing the ticket.")

                # 1. 存档聊天记录，更新ticket记录
                archive = await self._channel_adaptor.archive_channel_chat(
                    channel=channel,
                    downloader=self._local_file_adaptor.save_network_file
                )
                ticket.chat_archive = archive
                ticket.is_active = False  # 将ticket设为不活跃
                ticket.closed_at = discord.utils.utcnow()  # 设置ticket关闭时间
                # 2. 更新lister和responder的交易计数器
                lister.total_trades += 1
                responder.total_trades += 1
                lister.concurrent_trades_cur = max(0, lister.concurrent_trades_cur - 1)
                responder.concurrent_trades_cur = max(0, responder.concurrent_trades_cur - 1)
                # 3. 更新双方的review信息
                await user_repo.add_user_review_star(lister_review, TicketRating(ticket.lister_rating))
                await user_repo.add_user_review_star(responder_review, TicketRating(ticket.responder_rating))
                await session.flush()  # 确保在提交事务前，所有的更改都已刷新到数据库中
            else:
                return False  # 如果双方没有都关闭ticket或处于争议状态，则不进行归档和删除channel的操作

        # 4. 删除ticket channel
        async with self._ticket_channel_cache_lock:
            await self._channel_adaptor.delete_channel(channel=channel)
            if channel.id in self._ticket_channel_cache:
                del self._ticket_channel_cache[channel.id]
        return True

    async def update_ticket_rating(self, user_id: int, ticket_id: int, rating: TicketRating) -> None:
        async with self._database.session() as session:
            ticket_repo = TicketRepository(session)
            ticket = await ticket_repo.get(ticket_id)
            if not ticket:
                raise TicketNotFoundError(ticket_id)

            # 检查用户是否是lister或responder
            if user_id != ticket.lister_id and user_id != ticket.responder_id:
                raise NoPermissionError(user_id)

            # 更新评分和评论
            if user_id == ticket.lister_id:
                ticket.lister_rating = rating.value
            else:
                ticket.responder_rating = rating.value

            await session.flush()

    async def update_ticket_comment(self, user_id: int, ticket_id: int, comment: TicketComment) -> None:
        async with self._database.session() as session:
            ticket_repo = TicketRepository(session)
            ticket = await ticket_repo.get(ticket_id)
            if not ticket:
                raise TicketNotFoundError(ticket_id)

            # 检查用户是否是lister或responder
            if user_id != ticket.lister_id and user_id != ticket.responder_id:
                raise NoPermissionError(user_id)

            # 更新评论
            if user_id == ticket.lister_id:
                ticket.lister_comment = comment.value
            else:
                ticket.responder_comment = comment.value

            await session.flush()

    async def set_ticket_dispute_status(self, user_id: int, ticket_id: int, dispute: bool) -> bool:
        async with self._database.session() as session:
            ticket_repo = TicketRepository(session)
            ticket = await ticket_repo.get(ticket_id)
            if not ticket:
                raise TicketNotFoundError(ticket_id)

            if user_id == ticket.lister_id:
                ticket.is_lister_dispute = dispute
            elif user_id == ticket.responder_id:
                ticket.is_responder_dispute = dispute
            elif user_id in self._auth_service.get_registered_admin_ids():
                ticket.is_lister_dispute = dispute
                ticket.is_responder_dispute = dispute
            else:
                raise NoPermissionError(user_id)

            res = ticket.is_lister_dispute or ticket.is_responder_dispute
            await session.flush()

        channel = self._ticket_channel_cache.get(ticket_id)
        if channel is None and self._guild is not None and ticket.channel_id is not None:
            try:
                channel = await self._channel_adaptor.get_channel_by_id(self._guild, ticket.channel_id)
            except discord.NotFound:
                channel = None

        if channel is not None:
            if dispute:
                msg = f"⚠️ **Dispute opened by <@{user_id}>!** The other party has 24 hours to respond."
            else:
                msg = f"✅ **Dispute closed by <@{user_id}>.** You can continue trading."
            await channel.send(msg)

        return res

    async def force_set_dispute_status(self, ticket_id: int, dispute: bool) -> bool:
        """管理员强制修改工单争议状态（挂单方与接单方同时置为同一状态）。"""
        return await self.set_ticket_dispute_status(
            user_id=self._auth_service.WEB_ADMIN_ID,
            ticket_id=ticket_id,
            dispute=dispute
        )

    async def force_close_ticket(self, ticket_id: int) -> bool:
        """管理员强制完结工单；前置条件：争议状态已取消。"""
        return await self.close_ticket(user_id=self._auth_service.WEB_ADMIN_ID, ticket_id=ticket_id)

    def gen_ticket_channel_name(self, ticket_id: int, username: str, category: str) -> str:
        # Очищаем имя пользователя и категорию от недопустимых символов
        clean_user = re.sub(r'[^a-zA-Z0-9а-яА-Я]', '', username)[:10].lower()
        clean_cat = re.sub(r'[^a-zA-Z0-9]', '', category)[:10].lower()
        
        # Формат: ticket-username-category-id
        return f"ticket-{clean_user}-{clean_cat}-{ticket_id}"

    def get_completed_order_channel(self) -> discord.TextChannel:
        if self._completed_order_channel is None:
            raise ValueError("Completed order channel is not initialized.")
        return self._completed_order_channel

    async def get_completed_ticket_panel_data(self, ticket_id: int) -> tuple[TicketModel, UserModel, UserModel] | None:
        """获取已完成订单展示所需数据；若订单未完成则返回 None。"""
        async with self._database.session() as session:
            ticket_repo = TicketRepository(session)
            user_repo = UserRepository(session)

            ticket = await ticket_repo.get(ticket_id)
            if not ticket:
                raise TicketNotFoundError(ticket_id)

            if ticket.is_active or not (ticket.is_lister_close and ticket.is_responder_close):
                raise TicketNotClosedError(ticket_id)

            lister = await user_repo.get_user(ticket.lister_id)
            responder = await user_repo.get_user(ticket.responder_id)
            if not lister:
                raise UserNotFoundError(ticket.lister_id)
            if not responder:
                raise UserNotFoundError(ticket.responder_id)

            return ticket, lister, responder

    # ------------------------------------------------------------------
    # 巡检（SyncService 总线）注册与对账
    # ------------------------------------------------------------------

    def register_sync_tasks(self, bus: SyncService) -> None:
        bus.register(self._reconcile_pass, band=Band.NORMAL, name="ticket.reconcile")

    async def _reconcile_pass(self) -> None:
        """NORMAL：工单过期自动完结 + 孤儿频道 GC + 频道丢失重建。"""
        if self._guild is None:
            return
        now = datetime.now(timezone.utc)

        # 过期自动完结（管理员语义）
        async with self._database.session() as session:
            repo = TicketRepository(session)
            expired = await repo.get_list_active_expired(now)
        for ticket in expired:
            try:
                await self._auto_complete_ticket(ticket)
                logger.info("ticket.reconcile auto_complete success: id=%s", ticket.id)
            except Exception:
                logger.exception("ticket.reconcile auto_complete failed: id=%s", ticket.id)

        # 孤儿频道 GC
        await self._gc_orphan_ticket_channels()

        # 频道丢失重建
        async with self._database.session() as session:
            repo = TicketRepository(session)
            active = await repo.get_list_active()
        for ticket in active:
            try:
                await self._rebuild_ticket_channel(ticket)
                logger.info("ticket.reconcile rebuild success: id=%s", ticket.id)
            except Exception:
                logger.exception("ticket.reconcile rebuild failed: id=%s", ticket.id)

    async def _auto_complete_ticket(self, ticket: TicketModel) -> None:
        """系统自动按管理员身份完结过期工单（复用 close_ticket 的管理员分支语义）。"""
        channel = None
        async with self._database.session() as session:
            ticket_repo = TicketRepository(session)
            t = await ticket_repo.get(ticket.id)
            if t is None or not t.is_active:
                return  # 这是另一个session，因此t不存在是可能的
            if t.is_lister_dispute or t.is_responder_dispute:
                return  # 争议中不自动完结

            channel = self._ticket_channel_cache.get(t.id)
            if channel is None and self._guild is not None and t.channel_id is not None:
                try:
                    channel = await self._channel_adaptor.get_channel_by_id(self._guild, t.channel_id)
                except discord.NotFound:
                    channel = None

            await self._finalize_ticket_as_admin(session, t, channel)

        if channel is not None:
            await self._delete_ticket_channel(channel, ticket.id)

    async def _finalize_ticket_as_admin(self, session, ticket: TicketModel, channel) -> None:
        """完结工单：默认评分、归档聊天（可选）、置非活跃、回滚计数、更新双方评价。"""
        user_repo = UserRepository(session)
        lister = await user_repo.get_user(ticket.lister_id)
        responder = await user_repo.get_user(ticket.responder_id)
        if lister is None or responder is None:
            raise UserNotFoundError(ticket.lister_id if lister is None else ticket.responder_id)

        lister_review = await user_repo.get_user_review(
            ticket.lister_id,
            UserTradeDomain(ticket.trade_domain),
            UserTradeType(ticket.trade_type)
        )
        responder_review = await user_repo.get_user_review(
            ticket.responder_id,
            UserTradeDomain(ticket.trade_domain),
            UserTradeType(ticket.trade_type)
        )

        ticket.is_lister_close = True
        ticket.is_responder_close = True
        if ticket.lister_rating is None:
            ticket.lister_rating = TicketRating.default().value
        if ticket.lister_comment is None:
            ticket.lister_comment = TicketComment.default().value
        if ticket.responder_rating is None:
            ticket.responder_rating = TicketRating.default().value
        if ticket.responder_comment is None:
            ticket.responder_comment = TicketComment.default().value

        if channel is not None:
            archive = await self._channel_adaptor.archive_channel_chat(
                channel=channel,
                downloader=self._local_file_adaptor.save_network_file
            )
            ticket.chat_archive = archive

        ticket.is_active = False
        ticket.closed_at = discord.utils.utcnow()
        lister.total_trades += 1
        responder.total_trades += 1
        lister.concurrent_trades_cur = max(0, lister.concurrent_trades_cur - 1)
        responder.concurrent_trades_cur = max(0, responder.concurrent_trades_cur - 1)
        await user_repo.add_user_review_star(lister_review, TicketRating(ticket.lister_rating))
        await user_repo.add_user_review_star(responder_review, TicketRating(ticket.responder_rating))
        await session.flush()

    async def _gc_orphan_ticket_channels(self) -> None:
        """删除所有孤儿频道"""
        if self._guild is None:
            return

        # 非活跃工单残留的频道
        async with self._database.session() as session:
            repo = TicketRepository(session)
            inactive = await repo.get_list_inactive_with_channel()
        for ticket in inactive:
            if ticket.channel_id is None:
                continue
            try:
                channel = await self._channel_adaptor.get_channel_by_id(self._guild, ticket.channel_id)
            except discord.NotFound:
                channel = None
            except Exception:
                logger.exception("ticket.gc resolve channel failed: id=%s", ticket.id)
                channel = None
            if channel is not None:
                await self._delete_ticket_channel(channel, ticket.id)
                logger.info("ticket.gc delete orphan channel success: id=%s", ticket.id)

        # 无对应active工单的频道
        channels = await self._channel_adaptor.get_channels_by_category(self._guild, self.MARKET_TICKET_CATEGORY_NAME)
        async with self._database.session() as session:
            repo = TicketRepository(session)
            for channel in channels:
                tickets = await repo.get_list_active_with_channel_id(channel.id)
                if len(tickets) == 0:
                    await self._delete_ticket_channel(channel, -1)  # -1表示没有对应的ticket
                    logger.info("ticket.gc delete orphan channel success: channel_id=%s", channel.id)

    async def _rebuild_ticket_channel(self, ticket: TicketModel) -> None:
        """active 工单的频道丢失时重建频道并重发面板（不重复计数）。"""
        if self._guild is None or self._ticket_category is None:
            return

        if ticket.channel_id is not None:
            try:
                existing = await self._channel_adaptor.get_channel_by_id(self._guild, ticket.channel_id)
            except discord.NotFound:
                existing = None
            if existing is not None:
                return  # 频道还在，无需重建

        lister_member = await self._channel_adaptor.get_member_by_id(self._guild, ticket.lister_id)
        responder_member = await self._channel_adaptor.get_member_by_id(self._guild, ticket.responder_id)
        if lister_member is None or responder_member is None:
            logger.warning("ticket.rebuild: member missing id=%s", ticket.id)
            return

        members = [lister_member, responder_member]
        monitor_member = await self._channel_adaptor.get_member_by_id(self._guild, ticket.monitor_id)
        if monitor_member is not None:
            members.append(monitor_member)
        else:
            logger.warning("ticket.rebuild: monitor missing id=%s", ticket.id)
            # 如果monitor已经离开，则不再添加monitor到频道中。此概率很低，遇到时让管理员手动处理即可。

        if self._dry_run:
            logger.info("[dry_run] ticket.rebuild id=%s", ticket.id)
            return

        lister_name = lister_member.name
        responder_name = responder_member.name
        combined_name = f"{lister_name}-{responder_name}"
        category_name = f"{ticket.trade_domain}-{ticket.trade_type}"
        channel_name = self.gen_ticket_channel_name(ticket.id, combined_name, category_name)
        async with self._ticket_channel_cache_lock:
            if len(self._ticket_channel_cache) >= self.TICKET_CHANNEL_MAX:
                logger.warning("ticket.rebuild: channel cache full id=%s", ticket.id)
                return

            new_channel = await self._channel_adaptor.create_private_channel(
                guild=self._guild,
                category=self._ticket_category,
                channel_name=channel_name,
                members=members
            )
            if new_channel is None:
                logger.warning("ticket.rebuild: create channel failed id=%s", ticket.id)
                return
            self._ticket_channel_cache[ticket.id] = new_channel

        async with self._database.session() as session:
            repo = TicketRepository(session)
            t = await repo.get(ticket.id)
            if t is not None:
                t.channel_id = new_channel.id
                await session.flush()

        if self._ticket_renderer is not None:
            await self._ticket_renderer(ticket, new_channel)

    async def _delete_ticket_channel(self, channel: discord.TextChannel, ticket_id: int) -> None:
        if self._dry_run:
            logger.info("[dry_run] ticket.delete_channel ticket_id=%s", ticket_id)
            return
        async with self._ticket_channel_cache_lock:
            await self._channel_adaptor.delete_channel(channel=channel)
            if ticket_id in self._ticket_channel_cache:
                del self._ticket_channel_cache[ticket_id]
