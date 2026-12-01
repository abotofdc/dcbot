"""数据表定义：用户表 (Users)、挂单表 (Listings)、交易/频道关系表 (Trades/Tickets)。"""

from datetime import datetime, timezone
from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from discord import Locale
from dcbot.common.types import PermissionLevel
from dcbot.domain.vip.policy import VIPTiers

# 挂单默认有效期（分钟）：占位值 7 天，后续可移入 Config 或按 VIP/捐赠分级
DEFAULT_LISTING_TTL_MINUTES = 60


class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""


class UserModel(Base):
    """用户表 (Users)：存储用户基本信息"""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    """Discord User ID。"""
    username: Mapped[str] = mapped_column(String(32))
    language: Mapped[str] = mapped_column(String(8), default=Locale.american_english.value)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    # 挂单有效期（分钟）：每个用户独立设置，可按 VIP/捐赠分级逐用户调整
    listing_ttl_minutes: Mapped[int] = mapped_column(Integer, default=DEFAULT_LISTING_TTL_MINUTES)

    total_donated: Mapped[float] = mapped_column(default=0.0)
    total_trades: Mapped[int] = mapped_column(Integer, default=0)

    # 交易次数限制相关字段, 若有需求也可按业务类型隔离，放到 UserTradeReviewModel 中
    monthly_trades_cur: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.monthly_trades_limit)
    monthly_trades_limit: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.monthly_trades_limit)
    daily_trades_cur: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.daily_trades_limit)
    daily_trades_limit: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.daily_trades_limit)
    concurrent_trades_cur: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.concurrent_trades_limit)
    concurrent_trades_limit: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.concurrent_trades_limit)

    # list次数
    monthly_listings_cur: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.monthly_listings_limit)
    monthly_listings_limit: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.monthly_listings_limit)
    daily_listings_cur: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.daily_listings_limit)
    daily_listings_limit: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.daily_listings_limit)
    concurrent_listings_cur: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.concurrent_listings_limit)
    concurrent_listings_limit: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.concurrent_listings_limit)

    # 权限相关
    is_banned: Mapped[bool] = mapped_column(default=False)
    vip_level: Mapped[int] = mapped_column(Integer, default=VIPTiers.VIP_0.value.level)
    permission: Mapped[str] = mapped_column(String(16), default=PermissionLevel.USER.value)

    # 便捷功能开关
    is_locale_auto_detect_enabled: Mapped[bool] = mapped_column(default=True)

    version: Mapped[int] = mapped_column(default=0)
    __mapper_args__ = {"version_id_col": version}


class UserTradeReviewModel(Base):
    """用户交易信用与统计表：按领域和类型隔离。一张用户可能有多条记录。"""

    __tablename__ = "user_trade_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    trade_domain: Mapped[str] = mapped_column(String(32), index=True)  # 业务领域，例如 "osrs", "runescape3"
    trade_type: Mapped[str] = mapped_column(String(32), index=True)  # 业务类型，例如 "items", "service", "currency"

    # 业务统计
    total_trades: Mapped[int] = mapped_column(Integer, default=0)

    # 业务信用评分
    total_score: Mapped[int] = mapped_column(Integer, default=0)
    star_1: Mapped[int] = mapped_column(Integer, default=0)
    star_2: Mapped[int] = mapped_column(Integer, default=0)
    star_3: Mapped[int] = mapped_column(Integer, default=0)
    star_4: Mapped[int] = mapped_column(Integer, default=0)
    star_5: Mapped[int] = mapped_column(Integer, default=0)

    version: Mapped[int] = mapped_column(default=0)

    # 关联关系
    user: Mapped["UserModel"] = relationship(backref="user_trade_reviews")  # 一对多，仅能用反向引用

    __table_args__ = (
        # 确保同一用户在同一业务类型下只有一条数据
        UniqueConstraint("user_id", "trade_domain", "trade_type", name="uq_user_trade_domain_trade_type"),
    )

    __mapper_args__ = {"version_id_col": version}


class ListingModel(Base):
    """挂单表 (Listings)。"""

    __tablename__ = "listings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    creater_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)

    trade_domain: Mapped[str] = mapped_column(String(32), index=True)  # 业务领域，例如 "osrs", "runescape3"
    trade_type: Mapped[str] = mapped_column(String(32), index=True)  # 业务类型，例如 "items", "service", "currency"
    trade_intent: Mapped[str] = mapped_column(String(32), index=True)  # 交易意图，例如 "wtb", "wts"

    is_fixed_price: Mapped[bool] = mapped_column(Boolean)  # 是否为固定价格

    channel_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    detail: Mapped[str] = mapped_column(String(128))
    amount: Mapped[str] = mapped_column(String(32))
    rate: Mapped[str] = mapped_column(String(32))
    method: Mapped[str] = mapped_column(String(128))

    edit_limit_cur: Mapped[int] = mapped_column(Integer, default=0)
    edit_limit_max: Mapped[int] = mapped_column(Integer, default=1)

    is_active: Mapped[bool] = mapped_column(default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    version: Mapped[int] = mapped_column(default=0)
    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (
        Index(
            'idx_active_user_list_duplicate',
            'creater_id',
            'trade_domain',
            'trade_type',
            'trade_intent',
            'detail',
            'amount',
            'rate',
            'method',
            sqlite_where=(is_active == True)  # 关键：SQLite 的局部索引条件
        ),
        # 2. 过期检查专用组合索引
        Index('idx_active_expires', 'is_active', 'expires_at', sqlite_where=(is_active == True)),
        # 3. 未激活消息清理专用局部索引
        Index('idx_inactive_message', 'message_id', sqlite_where=(is_active == False)),
    )


class TicketModel(Base):
    """交易记录表"""

    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    lister_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    responder_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    monitor_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)

    channel_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)  # Discord 频道 ID

    trade_domain: Mapped[str] = mapped_column(String(32), index=True)  # 业务领域，例如 "osrs", "runescape3"
    trade_type: Mapped[str] = mapped_column(String(32), index=True)  # 业务类型，例如 "items", "service", "currency"

    detail: Mapped[str] = mapped_column(String(128))
    amount: Mapped[str] = mapped_column(String(32))
    rate: Mapped[str] = mapped_column(String(32))
    method: Mapped[str] = mapped_column(String(128))

    lister_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)  # lister给responder的分数
    lister_comment: Mapped[str | None] = mapped_column(String(512), nullable=True)  # lister给responder的评论

    responder_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)  # responder给lister的分数
    responder_comment: Mapped[str | None] = mapped_column(String(512), nullable=True)  # responder给lister的评论

    is_lister_close: Mapped[bool] = mapped_column(default=False)
    is_responder_close: Mapped[bool] = mapped_column(default=False)

    is_active: Mapped[bool] = mapped_column(default=True, index=True)
    is_lister_dispute: Mapped[bool] = mapped_column(default=False, index=True)  # 是否处于争议状态
    is_responder_dispute: Mapped[bool] = mapped_column(default=False, index=True)  # 是否处于争议状态

    chat_archive: Mapped[str] = mapped_column(Text, default="")  # 存储交易过程中的聊天记录，便于后续查询和审核。 使用json存储

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    version: Mapped[int] = mapped_column(default=0)
    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        # 1. 优化过期扫描任务 (get_list_active_expired)
        # B-tree 原则：等值查询字段放前面，范围/不等值查询(expires_at)放最后
        Index(
            "idx_tickets_active_dispute_expires", "is_active", "is_lister_dispute", "is_responder_dispute", "expires_at"
        ),
        # 2. 优化 get_list_inactive_with_channel 查询
        Index("idx_tickets_inactive_channel", "is_active", "channel_id"),
    )
