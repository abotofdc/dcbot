from dataclasses import dataclass
from enum import Enum

UNLIMITED = 1 << 30  # King Kong 的 Unlimited：DB 是 Integer，用哨兵值避免被当成 0 或负数


@dataclass(frozen=True, slots=True)
class VIPTier:
    level: int
    icon: str  # 图标（emoji）
    name: str
    min_donated: float  # 累计捐助门槛（含）

    monthly_listings_limit: int  # 每月广告限制
    daily_listings_limit: int  # 每日广告限制
    concurrent_listings_limit: int  # 并发限制（广告）

    monthly_trades_limit: int  # 每月交易限制
    daily_trades_limit: int  # 每日交易限制
    concurrent_trades_limit: int  # 并发限制（交易）

    listing_ttl_minutes: int  # 广告持续时间


class VIPTiers(Enum):
    VIP_0 = VIPTier(0, "🥚", "Member", 0, 0, 0, 0, 0, 0, 0, 0)
    VIP_1 = VIPTier(1, "🐭", "Mickey Mouse", 50, 10, UNLIMITED, 1, 20, UNLIMITED, 1, 60)
    VIP_2 = VIPTier(2, "🐷", "Piggy", 100, 20, UNLIMITED, 2, 30, UNLIMITED, 2, 70)
    VIP_3 = VIPTier(3, "🐘", "Elephant", 300, 50, UNLIMITED, 5, 60, UNLIMITED, 5, 90)
    VIP_4 = VIPTier(4, "🦣", "Mammoth", 500, 100, UNLIMITED, 8, 200, UNLIMITED, 8, 120)
    VIP_5 = VIPTier(5, "🐍", "Anaconda", 1000, 500, UNLIMITED, 10, 600, UNLIMITED, 10, 160)
    VIP_6 = VIPTier(6, "🦖", "T-Rex", 3000, 900, UNLIMITED, 20, 1000, UNLIMITED, 20, 200)
    VIP_7 = VIPTier(7, "🦍", "King Kong", 5000, 1000, UNLIMITED, UNLIMITED, 2000, UNLIMITED, UNLIMITED, 10000)


class VIP:

    @staticmethod
    def tier_by_level(level: int) -> VIPTier:
        """按等级取档；脏数据（负数/超范围）钳到最近一档，避免炸业务。"""
        return max((t.value for t in VIPTiers if t.value.level <= level),
                   key=lambda t: t.level,
                   default=VIPTiers.VIP_0.value)

    @staticmethod
    def tier_by_donation(total_donated: float) -> VIPTier:
        return max((t.value for t in VIPTiers if total_donated >= t.value.min_donated),
                   key=lambda t: t.level,
                   default=VIPTiers.VIP_0.value)
