from typing import cast
import discord
from discord import Interaction, ui

from dcbot.common.types import (
    ListingAmount,
    ListingDetail,
    ListingMethod,
    ListingRate,
    UserTradeDomain,
    UserTradeIntent,
    UserTradeType,
)
from dcbot.dcbot import DCBot
from dcbot.error import DuplicateListingError, NoPermissionError

WOW_OPTIONS = [
    discord.SelectOption(
        label="Buy Currency (WTB)", value="currency_wtb", emoji="💵"
    ),
    discord.SelectOption(
        label="Sell Currency (WTS)", value="currency_wts", emoji="💸"
    ),
    discord.SelectOption(
        label="Buy Items (WTB)", value="items_wtb", emoji="📦"
    ),
    discord.SelectOption(
        label="Sell Items (WTS)", value="items_wts", emoji="📦"
    ),
    discord.SelectOption(
        label="Buy Boosting (WTB)", value="boosting_wtb", emoji="🚀"
    ),
    discord.SelectOption(
        label="Sell Boosting (WTS)", value="boosting_wts", emoji="🚀"
    ),
    discord.SelectOption(
        label="Buy Accounts (WTB)", value="accounts_wtb", emoji="👤"
    ),
    discord.SelectOption(
        label="Sell Accounts (WTS)", value="accounts_wts", emoji="👤"
    ),
]

PING_ROLES = {
    "us_buy": "US Buy Pings",
    "us_sell": "US Sell Pings",
    "eu_buy": "EU Buy Pings",
    "eu_sell": "EU Sell Pings",
}


class StartListingModal(ui.Modal):

  def __init__(
      self,
      translator,
      domain: UserTradeDomain,
      trade_type: UserTradeType,
      trade_intent: UserTradeIntent,
      realm_placeholder: str,
  ):
    self._translator = translator
    self._domain = domain
    self._trade_type = trade_type
    self._trade_intent = trade_intent

    title = translator(f"common.trade_domain.{domain.value}")
    super().__init__(title=title[:45])

    self.realm_faction = ui.TextInput(
        label="Realm/Faction",
        style=discord.TextStyle.short,
        placeholder=realm_placeholder,
        required=True,
        max_length=64,
    )
    self.amount = ui.TextInput(
        label=translator("listing.amount"),
        style=discord.TextStyle.short,
        placeholder=translator("listing.amount.placeholder"),
        required=True,
        max_length=32,
    )
    self.rate = ui.TextInput(
        label=translator("listing.rate"),
        style=discord.TextStyle.short,
        placeholder=translator("listing.rate.placeholder"),
        required=True,
        max_length=32,
    )
    self.method = ui.TextInput(
        label=translator("listing.method"),
        style=discord.TextStyle.short,
        placeholder=translator("listing.method.placeholder"),
        required=True,
        max_length=128,
    )
    self.detail = ui.TextInput(
        label=translator("listing.detail"),
        style=discord.TextStyle.short,
        placeholder=translator("listing.detail.placeholder"),
        default="",
        required=False,
        max_length=128,
    )

    self.add_item(self.realm_faction)
    self.add_item(self.amount)
    self.add_item(self.rate)
    self.add_item(self.method)
    self.add_item(self.detail)

  async def on_submit(self, interaction: Interaction) -> None:
    bot = cast(DCBot, interaction.client)
    listing_service = bot.resources.listing_service
    listing_controller = bot.get_controller("ListingController")

    try:
      extra = (
          f" {self.detail.value.strip()}" if self.detail.value.strip() else ""
      )
      full_detail = f"[{self.realm_faction.value.strip()}]{extra}"

      listing, channel = await listing_service.create_listing(
          user_id=interaction.user.id,
          trade_domain=self._domain,
          trade_type=self._trade_type,
          trade_intent=self._trade_intent,
          is_fixed_price=False,
          detail=ListingDetail(full_detail),
          amount=ListingAmount(self.amount.value),
          rate=ListingRate(self.rate.value),
          method=ListingMethod(self.method.value),
      )

      await listing_controller.render_listing_panel(
          listing, channel, interaction
      )

    except NoPermissionError:
      await interaction.response.send_message(
          self._translator(
              "error.no_permission", username=interaction.user.name
          ),
          ephemeral=True,
      )
    except DuplicateListingError:
      await interaction.response.send_message(
          self._translator(
              "error.duplicate_listing", username=interaction.user.name
          ),
          ephemeral=True,
      )
    except Exception as e:
      await interaction.response.send_message(
          self._translator("error.unknown_error.description"),
          ephemeral=True,
      )
      print(f"Error in StartListingModal.on_submit: {e}")


async def open_listing_modal(
    interaction: Interaction,
    domain: UserTradeDomain,
    selected_value: str,
    realm_placeholder: str,
) -> None:
  bot = cast(DCBot, interaction.client)
  account_controller = bot.get_controller("AccountController")
  _, translator = await account_controller.user_init(interaction)

  raw_type, raw_intent = selected_value.rsplit("_", 1)
  trade_type = UserTradeType(raw_type)
  trade_intent = UserTradeIntent(raw_intent)

  modal = StartListingModal(
      translator, domain, trade_type, trade_intent, realm_placeholder
  )
  await interaction.response.send_modal(modal)

class DonationTicketView(ui.View):

  def __init__(self):
    super().__init__(timeout=None)

  @ui.button(
      label="Donation",
      style=discord.ButtonStyle.green,
      emoji="🎁",
      custom_id="panel:donation_btn",
  )
  async def btn_donate(self, interaction: Interaction, button: ui.Button):
    bot = cast(DCBot, interaction.client)
    ticket_controller = bot.get_controller("TicketController")
    await ticket_controller.create_donation_ticket(interaction)


class StartPanelPart1(ui.View):

  def __init__(self):
    super().__init__(timeout=None)

  @ui.select(
      placeholder="📋 ⋮ Create a Ticket!",
      custom_id="panel:ticket",
      row=0,
      options=[
          discord.SelectOption(
              label="Discord Bots", value="bots", emoji="🤖"
          ),
          discord.SelectOption(label="Websites", value="websites", emoji="🌐"),
          discord.SelectOption(
              label="Donations & Subscriptions", value="donations", emoji="💰"
          ),
          discord.SelectOption(
              label="Report A User", value="report", emoji="⚠️"
          ),
          discord.SelectOption(
              label="Sponsorship", value="sponsor", emoji="💸"
          ),
      ],
  )
  async def select_ticket(self, interaction: Interaction, select: ui.Select):
    ticket_type = select.values[0]

    if ticket_type == "donations":
      embed = discord.Embed(
          title="🏷️ Donation Roles & Subscriptions",
          description=(
              "**🏷️ Donation Roles 🏷️**\n\n"
              "🐭 ``Micky Mouse``: 50$+\n"
              "🐷 ``Piggy`` : 100$+\n"
              "🐘 ``Elephant``: 300$+\n"
              "🦣 ``Mammoth``: 500$+\n"
              "🐍 ``Anaconda``: 1000$+\n"
              "🦖 ``T-Rex``: 3000$+\n"
              "🦍 ``King Kong``: 5000$+\n\n"
              "**🎁 Donation 🎁**\n"
              "Please click the donation button to create a ticket. A Staff"
              " member will help proceed the donation.\n\n"
              "**🔔 Subscriptions 🔔**\n"
              "1 Week - 6$\n"
              "1 Month - 14$\n"
              "6 Months - 49$\n"
              "12 Months - 99$\n"
              "Lifetime - 299$\n\n"
              "💡 *All donations are optional and non-refundable, thank you.*"
          ),
          color=discord.Color.gold(),
      )
      await interaction.response.send_message(
          embed=embed,
          view=DonationTicketView(),
          ephemeral=True,
      )
    else:
      bot = cast(DCBot, interaction.client)
      ticket_controller = bot.get_controller("TicketController")
      await ticket_controller.create_custom_ticket(interaction, ticket_type)

  @ui.select(
      placeholder="💰 ⋮ WoW Forever US",
      custom_id="panel:wow_us",
      row=1,
      options=WOW_OPTIONS,
  )
  async def select_us(self, interaction: Interaction, select: ui.Select):
    domain_us = list(UserTradeDomain)[0]
    await open_listing_modal(
        interaction, domain_us, select.values[0], "e.g. (NA) PvP / Horde"
    )

  @ui.select(
      placeholder="💰 ⋮ WoW Forever EU",
      custom_id="panel:wow_eu",
      row=2,
      options=WOW_OPTIONS,
  )
  async def select_eu(self, interaction: Interaction, select: ui.Select):
    domains = list(UserTradeDomain)
    domain_eu = domains[1] if len(domains) > 1 else domains[0]
    await open_listing_modal(
        interaction, domain_eu, select.values[0], "e.g. (EU) PvP / Alliance"
    )


class StartPanelPart2(ui.View):

  def __init__(self):
    super().__init__(timeout=None)
    self.add_item(
        ui.Button(
            label="Use the Website",
            style=discord.ButtonStyle.link,
            url="https://example.com",
            emoji="🌐",
            row=3,
        )
    )

  @ui.select(
      placeholder="📢 ⋮ Notifications",
      custom_id="panel:notifications",
      row=0,
      options=[
          discord.SelectOption(
              label="US Buy Pings", value="us_buy", emoji="🔔"
          ),
          discord.SelectOption(
              label="US Sell Pings", value="us_sell", emoji="🔔"
          ),
          discord.SelectOption(
              label="EU Buy Pings", value="eu_buy", emoji="🔔"
          ),
          discord.SelectOption(
              label="EU Sell Pings", value="eu_sell", emoji="🔔"
          ),
      ],
  )
  async def select_notif(self, interaction: Interaction, select: ui.Select):
    guild = interaction.guild
    member = interaction.user
    if not guild or not isinstance(member, discord.Member):
      return

    role_name = PING_ROLES[select.values[0]]
    role = discord.utils.get(guild.roles, name=role_name)

    try:
      if role is None:
        role = await guild.create_role(
            name=role_name,
            mentionable=True,
            reason="Auto-created notification ping role",
        )

      if role in member.roles:
        await member.remove_roles(role)
        await interaction.response.send_message(
            f"🔕 **{role_name}** disabled.", ephemeral=True
        )
      else:
        await member.add_roles(role)
        await interaction.response.send_message(
            f"🔔 **{role_name}** enabled! You will now be pinged for new"
            " listings.",
            ephemeral=True,
        )
    except discord.Forbidden:
      await interaction.response.send_message(
          "❌ Bot doesn't have permission to manage roles (move the bot's role"
          " higher in Server Settings).",
          ephemeral=True,
      )


  @ui.select(
      placeholder="🆘 ⋮ Information",
      custom_id="panel:info",
      row=1,
      options=[
          discord.SelectOption(label="How to Trade", value="how", emoji="🧑‍💼"),
          discord.SelectOption(
              label="Server Rules", value="rules", emoji="📜"
          ),
          discord.SelectOption(label="About Me", value="about", emoji="🔍"),
          discord.SelectOption(
              label="Donation Perks", value="perks", emoji="💰"
          ),
      ],
  )
  async def select_info(self, interaction: Interaction, select: ui.Select):
    selected = select.values[0]
    bot = cast(DCBot, interaction.client)

    if selected == "about":
      account_controller = bot.get_controller("AccountController")
      await account_controller.render_account(interaction)
    elif selected == "perks":
      await interaction.response.send_message(
          "💰 **Donation Perks**\nComing soon!", ephemeral=True
      )
    else:
      await interaction.response.send_message(
          f"Info: {selected}", ephemeral=True
      )


  @ui.select(
      placeholder="⚙️ ⋮ Roles & Links",
      custom_id="panel:roles",
      row=2,
      options=[
          discord.SelectOption(label="Create a Role", value="role", emoji="👤"),
          discord.SelectOption(
              label="Vouch Webhook", value="vouch", emoji="✅"
          ),
          discord.SelectOption(
              label="Add Panel Text", value="text", emoji="🔗"
          ),
          discord.SelectOption(
              label="Add Panel Image", value="image", emoji="🖼️"
          ),
          discord.SelectOption(
              label="Server Referral", value="referral", emoji="👥"
          ),
      ],
  )
  async def select_roles(self, interaction: Interaction, select: ui.Select):
    await interaction.response.send_message(
        f"Option: {select.values[0]}", ephemeral=True
    )