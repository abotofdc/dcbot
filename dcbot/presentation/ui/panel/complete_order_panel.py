from dataclasses import dataclass

import discord

from dcbot.common.dc_formatter import DCFormatter
from dcbot.common.types import ListingAmount, ListingDetail, ListingMethod, ListingRate, UserTradeDomain, UserTradeType


@dataclass
class CompleteOrderPanelViewModel:
    lister_name: str
    lister_total_donated: float
    lister_total_trades: int

    responder_name: str
    responder_total_donated: float
    responder_total_trades: int

    trade_domain: UserTradeDomain
    trade_type: UserTradeType

    detail: ListingDetail
    amount: ListingAmount
    rate: ListingRate
    method: ListingMethod


class CompleteOrderPanel:

    def __init__(self, view_model: CompleteOrderPanelViewModel):
        self._view_model = view_model

    async def render(self, channel: discord.TextChannel) -> None:
        if channel is None:
            raise ValueError("Channel is None. Cannot send the complete order panel.")

        self.embed = self.build_embed()
        await channel.send(embed=self.embed)

    def build_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title=f"🎈 Order Completed!",
            color=discord.Color.gold(),
        )

        lister_info = f"""
```yaml
👤 User          : {self._view_model.lister_name}
💎 Total Donated : ${self._view_model.lister_total_donated:.2f}
🔄 Total Trades  : {self._view_model.lister_total_trades}
```
""".strip()
        responder_info = f"""
```yaml
👤 User          : {self._view_model.responder_name}
💎 Total Donated : ${self._view_model.responder_total_donated:.2f}
🔄 Total Trades  : {self._view_model.responder_total_trades}
```
""".strip()

        formatter_big = DCFormatter.dc_format_kv_line_titled
        order_info = "\n".join([
            lister_info,
            responder_info,
            formatter_big("🪙 Amount", self._view_model.amount.value, level=2, width=10), # 🪙 is :coin: in discord
            formatter_big(f"📈 Rate", self._view_model.rate.value, level=2, width=10),
            formatter_big("💳 Method", self._view_model.method.value, level=2, width=10),
            formatter_big("📦 Detail", self._view_model.detail.value, level=2, width=10),
        ])

        embed.description = order_info
        return embed
