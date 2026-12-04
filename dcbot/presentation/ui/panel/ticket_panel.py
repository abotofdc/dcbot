from dataclasses import dataclass
from enum import Enum
import re
import discord
from discord import Locale
from typing import Any, Awaitable, Callable, Self, cast
from discord.ui import Item
from dcbot.common.dc_formatter import DCFormatter
from dcbot.common.dc_reply import safe_reply
from dcbot.common.types import ListingAmount, ListingDetail, ListingMethod, ListingRate, TicketComment, TicketRating
from dcbot.domain.ticket.service import TicketService
from dcbot.error import NoPermissionError, TicketChannelNotFoundError, TicketNotFoundError, UserNotFoundError
from dcbot.dcbot import DCBot
from dcbot.presentation.contracts import AccountControllerProtocol, TicketControllerProtocol


@dataclass
class TicketPanelViewModel:
    ticket_id: int

    lister_translator: Callable[..., str]
    responder_translator: Callable[..., str]

    lister_id: int
    lister_name: str
    lister_total_donated: float
    lister_total_trades: int

    responder_id: int
    responder_name: str
    responder_total_donated: float
    responder_total_trades: int

    detail: ListingDetail
    amount: ListingAmount
    rate: ListingRate
    method: ListingMethod

    lister_locale: Locale
    responder_locale: Locale


class TicketPanel:

    def __init__(self, view_model: TicketPanelViewModel):
        self._view_model = view_model
        self._view = TicketPanelView(view_model)

    async def render(self, channel: discord.TextChannel) -> None:
        if channel is None:
            raise ValueError("Channel is None. Cannot send the list panel.")

        mention_text = f"<@{self._view_model.lister_id}>, <@{self._view_model.responder_id}>"
        self.embeds = self.build_embeds()
        await channel.send(content=mention_text, embeds=self.embeds, view=self._view)

    def build_embeds(self) -> list[discord.Embed]:
        # 这部分信息可以同时被 lister和 responder看到，因此需要两个国际化版本
        attention_embed = self.build_attention_embed()
        ticket_embed = self.ticket_embed()
        return [attention_embed, ticket_embed]

    def build_attention_embed(self) -> discord.Embed:
        if self._view_model.lister_locale == self._view_model.responder_locale:
            # 如果两个国际化版本相同，则只需要显示一个标题和描述
            title = self._view_model.lister_translator('ticket.panel')
            embed = discord.Embed(title=title, color=discord.Color.green())
            description = f"{self._view_model.lister_translator('ticket.attention')}\n\n" \
                            f"{self._view_model.lister_translator('ticket.tips')}"
            embed.description = description
            return embed

        title = " / ".join([
            self._view_model.lister_translator('ticket.panel'),
            self._view_model.responder_translator('ticket.panel')
        ])
        embed = discord.Embed(title=title, color=discord.Color.green())

        description = f"{self._view_model.lister_translator('ticket.attention')}\n\n" \
                        f"{self._view_model.lister_translator('ticket.tips')}\n\n" \
                        f"{self._view_model.responder_translator('ticket.attention')}\n\n" \
                        f"{self._view_model.responder_translator('ticket.tips')}"

        embed.description = description

        return embed

    def ticket_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title=f"Order Info",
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
            formatter_big("🪙 Amount", self._view_model.amount.value, level=2, width=10),
            formatter_big(f"📈 Rate", self._view_model.rate.value, level=2, width=10),
            formatter_big("💳 Method", self._view_model.method.value, level=2, width=10),
            formatter_big("📦 Detail", self._view_model.detail.value, level=2, width=10),
        ])

        embed.description = order_info
        return embed


class TicketPanelOperation(str, Enum):
    STAR_1 = "star1"
    STAR_2 = "star2"
    STAR_3 = "star3"
    STAR_4 = "star4"
    STAR_5 = "star5"
    COMMENT = "comment"
    COMPLETE = "complete"
    DISPUTE_ON = "argue_on"
    DISPUTE_OFF = "argue_off"


class TicketPanelOperationButton(
    discord.ui.DynamicItem[discord.ui.Button], template=
    r'button:(?P<row>[0-9]+):(?P<op>star1|star2|star3|star4|star5|comment|complete|argue_on|argue_off):(?P<id>[0-9]+)'
):
    STYLES = {
        TicketPanelOperation.STAR_1: (discord.ButtonStyle.grey, "⭐1"),
        TicketPanelOperation.STAR_2: (discord.ButtonStyle.grey, "⭐2"),
        TicketPanelOperation.STAR_3: (discord.ButtonStyle.grey, "⭐3"),
        TicketPanelOperation.STAR_4: (discord.ButtonStyle.grey, "⭐4"),
        TicketPanelOperation.STAR_5: (discord.ButtonStyle.grey, "⭐5"),
        TicketPanelOperation.COMMENT: (discord.ButtonStyle.grey, "Review"),
        TicketPanelOperation.COMPLETE: (discord.ButtonStyle.green, "Mark Completed"),
        TicketPanelOperation.DISPUTE_ON: (discord.ButtonStyle.red, "Dispute(On)"),
        TicketPanelOperation.DISPUTE_OFF: (discord.ButtonStyle.grey, "Dispute(Off)"),
    }
    STAR_MAP = {
        TicketPanelOperation.STAR_1: 1,
        TicketPanelOperation.STAR_2: 2,
        TicketPanelOperation.STAR_3: 3,
        TicketPanelOperation.STAR_4: 4,
        TicketPanelOperation.STAR_5: 5,
    }

    DISPUTE_STATUS_MAP = {
        TicketPanelOperation.DISPUTE_ON: True,
        TicketPanelOperation.DISPUTE_OFF: False,
    }

    def __init__(self, op: TicketPanelOperation, ticket_id: int, row: int):
        self._op = op
        self._ticket_id = ticket_id
        self._row = row

        style, label = self.STYLES[op]
        super().__init__(
            discord.ui.Button(
                row=self._row, style=style, label=label,
                custom_id=f"button:{self._row}:{self._op.value}:{self._ticket_id}"
            )
        )

    @classmethod
    async def from_custom_id(
        cls: type[Self], interaction: discord.Interaction, item: Item[Any], match: re.Match[str], /
    ):
        ticket_id = int(match["id"])
        op = TicketPanelOperation(match["op"])
        row = int(match["row"])
        return cls(op=op, ticket_id=ticket_id, row=row)

    async def callback(self, interaction: discord.Interaction) -> None:
        bot = cast("DCBot", interaction.client)
        account_controller: AccountControllerProtocol = bot.get_controller("AccountController")
        ticket_controller: TicketControllerProtocol = bot.get_controller("TicketController")

        ticket_service = bot.resources.ticket_service

        _, translator = await account_controller.user_init(interaction)

        if self._op in self.STAR_MAP:
            await self._star_callback(translator, ticket_service, interaction)
        if self._op == TicketPanelOperation.COMMENT:
            await self._comment_callback(translator, ticket_service, interaction)
        if self._op == TicketPanelOperation.COMPLETE:
            await self._complete_callback(translator, ticket_service, ticket_controller, interaction)
        if self._op in self.DISPUTE_STATUS_MAP:
            await self._dispute_callback(translator, ticket_service, self.DISPUTE_STATUS_MAP[self._op], interaction)

    async def _star_callback(
        self, translator: Callable[..., str], ticket_service: TicketService, interaction: discord.Interaction
    ) -> None:
        star_value = self.STAR_MAP[self._op]
        try:
            await ticket_service.update_ticket_rating(
                interaction.user.id, ticket_id=self._ticket_id, rating=TicketRating(star_value)
            )
            await safe_reply(interaction, translator("ticket.on_review_success"), ephemeral=True)

            bot = interaction.client
            config = bot.resources.server_config
            reviews_channel_id = config.get("reviews_channel_id")
            if reviews_channel_id:
                reviews_channel = interaction.guild.get_channel(reviews_channel_id)
                if reviews_channel:
                    await reviews_channel.send(
                        f"⭐ **New Review from {interaction.user.name}**\n"
                        f"Rating: {star_value}/5\n"
                        f"Ticket: <#{interaction.channel_id}>"
                    )

        except TicketNotFoundError as e:
            await safe_reply(interaction, translator("error.ticket_not_found"), ephemeral=True)
        except NoPermissionError as e:
            await safe_reply(interaction, translator("error.no_permission", username=f"<@{e.user_id}>"), ephemeral=True)
        except Exception as e:
            await safe_reply(interaction, translator("error.unknown_error.description"), ephemeral=True)
            print(f"Error in TicketPanelOperationButton.star_callback: {str(e)}")

    async def _comment_callback(
        self, translator: Callable[..., str], ticket_service: TicketService, interaction: discord.Interaction
    ) -> None:
        try:
            view_model = TicketCommentPanelViewModel(
                translator=translator, ticket_id=self._ticket_id, update_comment=ticket_service.update_ticket_comment
            )
            modal = TicketCommentPanelModal(view_model)
            await interaction.response.send_modal(modal)
        except TicketNotFoundError as e:
            await safe_reply(interaction, translator("error.ticket_not_found"), ephemeral=True)
        except NoPermissionError as e:
            await safe_reply(interaction, translator("error.no_permission", username=f"<@{e.user_id}>"), ephemeral=True)
        except Exception as e:
            await safe_reply(interaction, translator("error.unknown_error.description"), ephemeral=True)
            print(f"Error in TicketPanelOperationButton.comment_callback: {str(e)}")

    async def _complete_callback(
        self, translator: Callable[..., str], ticket_service: TicketService,
        ticket_controller: TicketControllerProtocol, interaction: discord.Interaction
    ) -> None:
        try:
            res = await ticket_service.close_ticket(interaction.user.id, ticket_id=self._ticket_id)
            if res:
                await ticket_controller.create_complete_order_panel(
                    ticket_service.get_completed_order_channel(), ticket_id=self._ticket_id
                )
            else:
                # false的时候表示ticket还未关闭，频道还在，可以返回响应
                await safe_reply(interaction, translator("ticket.on_close_success"), ephemeral=True)
        except UserNotFoundError as e:
            await safe_reply(
                interaction, translator("error.user_not_found", user_name=f"<@{e.user_id}>"), ephemeral=True
            )
        except TicketNotFoundError as e:
            await safe_reply(interaction, translator("error.ticket_not_found"), ephemeral=True)
        except TicketChannelNotFoundError as e:
            await safe_reply(interaction, translator("error.ticket_channel_not_found"), ephemeral=True)
        except NoPermissionError as e:
            await safe_reply(interaction, translator("error.no_permission", username=f"<@{e.user_id}>"), ephemeral=True)
        except Exception as e:
            await safe_reply(interaction, translator("error.unknown_error.description"), ephemeral=True)
            print(f"Error in TicketPanelOperationButton.complete_callback: {str(e)}")

    async def _dispute_callback(
        self,
        translator: Callable[..., str],
        ticket_service: TicketService,
        is_dispute: bool,
        interaction: discord.Interaction,
    ) -> None:
      try:
        res = await ticket_service.set_ticket_dispute_status(
            interaction.user.id, ticket_id=self._ticket_id, dispute=is_dispute
        )

        msg = (
            f"🚨 **Dispute Opened** by {interaction.user.mention}! This order is"
            " now under dispute."
            if res
            else f"✅ **Dispute Closed** by {interaction.user.mention}."
        )
        await safe_reply(interaction, msg, ephemeral=False)
      except TicketNotFoundError as e:
        await safe_reply(
            interaction, translator("error.ticket_not_found"), ephemeral=True
        )
      except NoPermissionError as e:
        await safe_reply(
            interaction,
            translator("error.no_permission", username=f"<@{e.user_id}>"),
            ephemeral=True,
        )
      except Exception as e:
        await safe_reply(
            interaction,
            translator("error.unknown_error.description"),
            ephemeral=True,
        )
        print(f"Error in TicketPanelOperationButton.dispute_callback: {str(e)}")


class TicketPanelView(discord.ui.View):

    def __init__(self, view_model: TicketPanelViewModel):
        super().__init__()
        self._view_model = view_model

        self.add_item(TicketPanelOperationButton(TicketPanelOperation.STAR_1, view_model.ticket_id, row=0))
        self.add_item(TicketPanelOperationButton(TicketPanelOperation.STAR_2, view_model.ticket_id, row=0))
        self.add_item(TicketPanelOperationButton(TicketPanelOperation.STAR_3, view_model.ticket_id, row=0))
        self.add_item(TicketPanelOperationButton(TicketPanelOperation.STAR_4, view_model.ticket_id, row=0))
        self.add_item(TicketPanelOperationButton(TicketPanelOperation.STAR_5, view_model.ticket_id, row=0))
        self.add_item(TicketPanelOperationButton(TicketPanelOperation.COMMENT, view_model.ticket_id, row=1))
        self.add_item(TicketPanelOperationButton(TicketPanelOperation.DISPUTE_ON, view_model.ticket_id, row=2))
        self.add_item(TicketPanelOperationButton(TicketPanelOperation.DISPUTE_OFF, view_model.ticket_id, row=2))
        self.add_item(TicketPanelOperationButton(TicketPanelOperation.COMPLETE, view_model.ticket_id, row=3))


@dataclass
class TicketCommentPanelViewModel:
    translator: Callable[..., str]
    ticket_id: int
    update_comment: Callable[[int, int, TicketComment], Awaitable[None]]


class TicketCommentPanelModal(discord.ui.Modal):

    def __init__(self, view_model: TicketCommentPanelViewModel):
        self._view_model = view_model

        translator = self._view_model.translator

        title = translator("ticket.comment")
        super().__init__(title=title)

        self.comment_input = discord.ui.TextInput(
            label=view_model.translator("ticket.comment"), style=discord.TextStyle.paragraph,
            placeholder=view_model.translator("ticket.comment.placeholder"), default="Good trade!(default comment)",
            required=True, max_length=512
        )
        self.add_item(self.comment_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        comment = TicketComment(self.comment_input.value)
        translator = self._view_model.translator
        try:
            await self._view_model.update_comment(interaction.user.id, self._view_model.ticket_id, comment)
            await safe_reply(interaction, translator("ticket.on_review_success"), ephemeral=True)
        except TicketNotFoundError as e:
            await safe_reply(interaction, translator("error.ticket_not_found"), ephemeral=True)
        except NoPermissionError as e:
            await safe_reply(interaction, translator("error.no_permission", username=f"<@{e.user_id}>"), ephemeral=True)
        except Exception as e:
            await safe_reply(interaction, translator("error.unknown_error.description"), ephemeral=True)
            print(f"Error in TicketCommentPanelModal.on_submit: {str(e)}")
