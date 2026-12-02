from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol

import discord


class PermissionLevel(str, Enum):
    """用户权限等级"""
    USER = "user"
    ADMIN = "admin"


class UserTradeDomain(str, Enum):
    """用户业务领域"""
    # 已经完成关联，可以注释掉暂时不需要的，所有地方都会自动更新
    # OSRS = "osrs"
    # RUNESCAPE3 = "runescape3"
    WOWFOREVER_US = "WoW_Forever_US"
    WOWFOREVER_EU = "WoW_Forever_EU"


class UserTradeType(str, Enum):
    """用户业务类型"""
    # 已经完成关联，可以注释掉暂时不需要的，所有地方都会自动更新
    CURRENCY = "currency"
    ITEMS = "items"
    BOOSTING = "boosting"
    ACCOUNTS = "accounts"


class UserTradeIntent(str, Enum):
    """交易意图"""
    WTB = "wtb"
    WTS = "wts"

class UserTradeRealm(str, Enum):
    EVERLOOK = "everlook"
    NOSTALRIUS = "nostalrius"
    ELYSIUM = "elysium"
    OTHER = "other"

class UserTradeFaction(str, Enum):
    ALLIANCE = "alliance"
    HORDE = "horde"
    NEUTRAL = "neutral"


@dataclass
class ListingDetail:
    value: str

    def __post_init__(self):
        if len(self.value) > 128:
            raise ValueError("Listing detail cannot exceed 128 characters.")


@dataclass
class ListingAmount:
    value: str

    def __post_init__(self):
        if len(self.value) > 32:
            raise ValueError("Listing amount cannot exceed 32 characters.")


@dataclass
class ListingRate:
    value: str

    def __post_init__(self):
        if len(self.value) > 32:
            raise ValueError("Listing rate cannot exceed 32 characters.")


@dataclass
class ListingMethod:
    value: str

    def __post_init__(self):
        if len(self.value) > 128:
            raise ValueError("Listing method cannot exceed 128 characters.")


@dataclass
class TicketRating:
    value: int

    def __post_init__(self):
        if not (1 <= self.value <= 5):
            raise ValueError("Ticket rating must be between 1 and 5.")

    @staticmethod
    def default() -> "TicketRating":
        return TicketRating(5)


@dataclass
class TicketComment:
    value: str

    def __post_init__(self):
        if len(self.value) > 512:
            raise ValueError("Ticket comment cannot exceed 512 characters.")

    @staticmethod
    def default() -> "TicketComment":
        return TicketComment("Good trade!(default comment)")


# 使用 Protocol 确立完全匹配 discord.py 回调签名的接口
InteractionAny = discord.Interaction[Any]


class CommonHandler(Protocol):

    async def __call__(self, interaction: InteractionAny) -> Any:
        ...
