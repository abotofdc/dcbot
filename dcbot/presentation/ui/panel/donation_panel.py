import discord

from dcbot.common.dc_formatter import DCFormatter
from dcbot.domain.vip.policy import VIPTiers


class DonationPanel:

    def __init__(self):
        self.embed = self.build_donation_embed()

    async def render(self, channel: discord.TextChannel) -> None:
        await channel.send(embed=self.embed)

    def build_donation_embed(self) -> discord.Embed:
        title = "🎭 Donation Roles 🎭"
        embed = discord.Embed(title=title, color=discord.Color.gold())

        formatter = lambda k, v: DCFormatter.dc_format_kv_line_small(k, v,15)

        
        description_lines = [
            f"{vip.value.icon} {formatter(f'{vip.value.name}', f'{vip.value.min_donated}$+')}"
            for vip in VIPTiers if vip != VIPTiers.VIP_0
        ]
        
        embed.description = "\n".join(description_lines)
        return embed
        