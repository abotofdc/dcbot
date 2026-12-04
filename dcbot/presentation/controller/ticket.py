from discord import Interaction
import discord
import asyncio

from dcbot.common.dc_reply import safe_reply
from dcbot.domain.ticket.service import TicketService
from dcbot.dcbot import DCBot
from dcbot.error import (
    ListingNotActiveError,
    ListingNotFoundError,
    NoAdminUserError,
    NoPermissionError,
    SelfTradeError,
    TicketChannelCreationError,
    TicketChannelFullError,
    TicketNotClosedError,
    TicketNotFoundError,
    UserLeaveError,
    UserNotFoundError,
)
from dcbot.infrastructure.auth.service import UserAccountService
from dcbot.infrastructure.i18n.service import LocalizationService
from dcbot.infrastructure.persistence.models import TicketModel
from dcbot.presentation.controller.base import BaseController
from dcbot.presentation.ui.panel.complete_order_panel import CompleteOrderPanel, CompleteOrderPanelViewModel
from dcbot.presentation.ui.panel.ticket_panel import TicketPanel, TicketPanelOperationButton, TicketPanelViewModel
from dcbot.common.types import ListingAmount, ListingDetail, ListingMethod, ListingRate, UserTradeDomain, UserTradeType


class TicketController(BaseController):
    dynamic_items = (TicketPanelOperationButton,)

    def __init__(
        self,
        bot: DCBot,
        ticket_service: TicketService,
        auth_service: UserAccountService,
        localization_service: LocalizationService,
    ) -> None:
        self._bot = bot
        self._ticket_service = ticket_service
        self._account_service = auth_service
        self._localization_service = localization_service

        super().__init__(bot, auth_service, localization_service)

    async def create_ticket_panel(self, interaction: Interaction, listing_id: int) -> None:
        """根据挂单创建 ticket，并渲染 ticket 操作面板。"""
        _, responder_translator = await self.user_init(interaction)

        try:
            ticket, lister_member, channel = await self._ticket_service.create_ticket(
                listing_id=listing_id,
                responder_id=interaction.user.id,
            )
            # lister_member 留着，如果需要发私信可以用

            await self.render_ticket_panel(ticket, channel)
            await interaction.response.send_message(
                responder_translator("ticket.on_create_success", channel_link=channel.mention),
                ephemeral=True,
            )
        except ListingNotFoundError:
            await safe_reply(interaction, responder_translator("error.listing_not_found"), ephemeral=True)
        except ListingNotActiveError:
            await safe_reply(interaction, responder_translator("error.listing_no_active"), ephemeral=True)
        except TicketChannelFullError:
            await safe_reply(interaction, responder_translator("error.ticket_channel_full"), ephemeral=True)
        except TicketChannelCreationError:
            await safe_reply(interaction, responder_translator("error.ticket_channel_create_fail"), ephemeral=True)
        except NoAdminUserError:
            await safe_reply(interaction, responder_translator("error.no_admin_user"), ephemeral=True)
        except UserLeaveError as e:
            await safe_reply(
                interaction,
                responder_translator("error.user_leave_server", username=f"<@{e.user_id}>"),
                ephemeral=True,
            )
        except UserNotFoundError as e:
            await safe_reply(
                interaction,
                responder_translator("error.user_not_found", username=f"<@{e.user_id}>"),
                ephemeral=True,
            )
        except SelfTradeError:
            await safe_reply(interaction, responder_translator("error.self_trade"), ephemeral=True)
        except NoPermissionError as e:
            await safe_reply(
                interaction,
                responder_translator("error.no_permission", username=f"<@{e.user_id}>"),
                ephemeral=True,
            )
        except Exception as e:
            await safe_reply(interaction, responder_translator("error.unknown_error.description"), ephemeral=True)
            print(f"Error in TicketController.create_ticket_panel: {str(e)}")


    async def create_donation_ticket(self, interaction: Interaction) -> None:
        _, responder_translator = await self.user_init(interaction)

        try:
            ticket, lister_member, channel = await self._ticket_service.create_donation_ticket(
                user_id=interaction.user.id,
            )

            # bot = interaction.client
            # config = bot.resources.server_config
            # log_channel_id = config.get("donation_logs_channel_id")
            # if log_channel_id:
            #     log_channel = interaction.guild.get_channel(log_channel_id)
            #     if log_channel:
            #         await log_channel.send(
            #             f"💰 **New Donation Ticket** created by <@{interaction.user.id}>. Channel: {channel.mention}"
            #         )

            await channel.send(
                f"👋 Welcome, <@{interaction.user.id}>! This is a donation ticket. Please discuss your donation with the admin here."
            )
            await interaction.response.send_message(
                responder_translator("ticket.on_create_success", channel_link=channel.mention),
                ephemeral=True,
            )
        except Exception as e:
            await safe_reply(interaction, f"Error creating donation ticket: {str(e)}", ephemeral=True)

    async def create_custom_ticket(self, interaction: Interaction, ticket_type: str) -> None:
        _, responder_translator = await self.user_init(interaction)
        try:
            ticket, lister_member, channel = await self._ticket_service.create_custom_ticket(
                user_id=interaction.user.id,
                ticket_type=ticket_type,
            )
            await channel.send(f"👋 Welcome <@{interaction.user.id}>! This is a ticket for **{ticket_type}**. Please describe your issue.")
            await interaction.response.send_message(
                responder_translator("ticket.on_create_success", channel_link=channel.mention),
                ephemeral=True,
            )
        except Exception as e:
            await safe_reply(interaction, f"Error creating ticket: {str(e)}", ephemeral=True)

    async def render_ticket_panel(self, ticket: TicketModel, channel: discord.TextChannel) -> None:
        """无 interaction 渲染工单面板（供巡检重建频道后重发用）。"""
        lister_locale = await self._localization_service.get_user_locale(ticket.lister_id)
        lister_translator = self._localization_service.translator(locale=lister_locale)
        responder_locale = await self._localization_service.get_user_locale(ticket.responder_id)
        responder_translator = self._localization_service.translator(locale=responder_locale)

        lister = await self._account_service.get_user_info(ticket.lister_id)
        responder = await self._account_service.get_user_info(ticket.responder_id)

        view_model = TicketPanelViewModel(
            ticket_id=ticket.id,
            lister_translator=lister_translator,
            responder_translator=responder_translator,
            lister_id=lister.id,
            lister_name=lister.username,
            lister_total_donated=lister.total_donated,
            lister_total_trades=lister.total_trades,
            responder_id=responder.id,
            responder_name=responder.username,
            responder_total_donated=responder.total_donated,
            responder_total_trades=responder.total_trades,
            detail=ListingDetail(ticket.detail),
            amount=ListingAmount(ticket.amount),
            rate=ListingRate(ticket.rate),
            method=ListingMethod(ticket.method),
            lister_locale=lister_locale,
            responder_locale=responder_locale,
        )
        panel = TicketPanel(view_model)
        await panel.render(channel)

    async def create_complete_order_panel(self, channel: discord.TextChannel, ticket_id: int) -> None:
        """对于已经完成的订单，创建一个完成订单面板，并发送到指定的频道。"""
        try:
            if channel is None:
                raise ValueError("Channel is None. Cannot send complete order panel.")

            ticket_data = await self._ticket_service.get_completed_ticket_panel_data(ticket_id)
            if ticket_data is None:
                return

            ticket, lister, responder = ticket_data
            view_model = CompleteOrderPanelViewModel(
                lister_name=lister.username,
                lister_total_donated=lister.total_donated,
                lister_total_trades=lister.total_trades,
                responder_name=responder.username,
                responder_total_donated=responder.total_donated,
                responder_total_trades=responder.total_trades,
                trade_domain=UserTradeDomain(ticket.trade_domain),
                trade_type=UserTradeType(ticket.trade_type),
                detail=ListingDetail(ticket.detail),
                amount=ListingAmount(ticket.amount),
                rate=ListingRate(ticket.rate),
                method=ListingMethod(ticket.method),
            )

            panel = CompleteOrderPanel(view_model)
            await panel.render(channel)
            bot = self._bot
            config = bot.resources.server_config
            reviews_channel_id = config.get("reviews_channel_id")
            if reviews_channel_id:
                reviews_channel = channel.guild.get_channel(reviews_channel_id)
                if reviews_channel:
                    await reviews_channel.send(
                        f"⭐ **New Completed Trade!**\n"
                        f"👤 {lister.username} (Donated: ${lister.total_donated:.2f}, Trades: {lister.total_trades})\n"
                        f"👤 {responder.username} (Donated: ${responder.total_donated:.2f}, Trades: {responder.total_trades})\n"
                        f"📦 {ticket.detail}"
                    )
        except TicketNotFoundError as e:
            print(f"TicketController.create_complete_order_panel: ticket not found, ticket_id={e.ticket_id}")
        except TicketNotClosedError as e:
            print(f"TicketController.create_complete_order_panel: ticket not closed, ticket_id={e.ticket_id}")
        except UserNotFoundError as e:
            print(
                "TicketController.create_complete_order_panel: "
                f"user not found, user_id={e.user_id}, ticket_id={ticket_id}"
            )
        except ValueError as e:
            print(f"TicketController.create_complete_order_panel: invalid args, error={str(e)}")
        except Exception as e:
            print(f"Error in TicketController.create_complete_order_panel: {str(e)}")


import asyncio


class SimpleCloseTicketView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)

  @discord.ui.button(
      label="Close Ticket",
      style=discord.ButtonStyle.danger,
      emoji="🔒",
      custom_id="ticket:simple_close",
  )
  async def close_ticket(
      self, interaction: Interaction, button: discord.ui.Button
  ):
    if not isinstance(interaction.channel, discord.TextChannel):
      return

    await interaction.response.send_message(
        "🔒 Closing and deleting ticket in 3 seconds..."
    )
    await asyncio.sleep(3)
    await interaction.channel.delete(
        reason=f"Ticket closed by {interaction.user}"
    )

