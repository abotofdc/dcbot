from typing import TYPE_CHECKING, cast

import json

import discord
from discord import Interaction, app_commands
from dcbot.presentation.controller.base import BaseController

from dcbot.domain.listing.service import ListingService
from dcbot.infrastructure.auth.service import UserAccountService
from dcbot.infrastructure.i18n.service import LocalizationService
from dcbot.presentation.ui.panel.main_menu_panel import MainMenuPanel, MainMenuPanelViewModel
from dcbot.dcbot import DCBot
from dcbot.presentation.controller.account import AccountController
from dcbot.presentation.controller.listing import ListingController


class GeneralController(BaseController):

    def __init__(
        self,
        bot: DCBot,
        listing_service: ListingService,
        auth_service: UserAccountService,
        localization_service: LocalizationService,
    ) -> None:
        self._bot = bot
        self._listing_service = listing_service
        self._account_service = auth_service
        self._localization_service = localization_service

        super().__init__(bot, auth_service, localization_service)
    
    # health check
    @app_commands.command(name="ping", description="Check if the bot is online")
    async def ping(self, interaction: Interaction) -> None:
        """检查 Bot 是否在线。"""
        print(
            f"Ping received from {interaction.user}, id: {interaction.user.id} in {interaction.guild}"
        )  # just for debug
        await interaction.response.send_message("Pong!", ephemeral=True)

    # 主菜单
    @app_commands.command(name="menu", description="Main Menu")
    async def main_menu(self, interaction: Interaction) -> None:
        await self.render_main_menu(interaction)

    async def set_locale_to_discord(self, interaction: Interaction) -> None:
        await self._account_service.set_user_locale(interaction.user.id, interaction.locale)
        await self.render_main_menu(interaction)

    async def render_main_menu(self, interaction: Interaction) -> None:
        """渲染主菜单（集市 / 我的资料 / 交易记录 / 帮助）。"""
        # for routing
        account_controller = self._bot.get_controller(AccountController)
        listing_controller = self._bot.get_controller(ListingController)

        # for i18n
        user_locale, cur_translator = await self.user_init(interaction)
        discord_translator = self._localization_service.translator(locale=interaction.locale)

        user = await self._account_service.get_user_info(interaction.user.id)
        view_model = MainMenuPanelViewModel(
            user_id=interaction.user.id, user_name=interaction.user.name, user_locale=user_locale,
            interaction_locale=interaction.locale, translator=cur_translator, discord_translator=discord_translator,
            is_locale_auto_detect_enabled=user.is_locale_auto_detect_enabled,
            set_locale_to_discord=self.set_locale_to_discord, goto_account=account_controller.render_account,
            goto_listing=listing_controller.render_listing_apply_panel
        )
        panel = MainMenuPanel(view_model)
        await panel.render(interaction)


    @app_commands.command(name="set_channel", description="Link any channel to a bot function")
    @app_commands.default_permissions(administrator=True)
    @app_commands.choices(channel_type=[
        app_commands.Choice(name="menu (Dropdown Panel after Agree)", value="menu_channel_id"),
        app_commands.Choice(name="start", value="start_channel_id"),
        app_commands.Choice(name="ideas", value="ideas_channel_id"),
        app_commands.Choice(name="reviews", value="reviews_channel_id"),
        app_commands.Choice(name="donation_logs", value="donation_logs_channel_id"),
        app_commands.Choice(name="memes", value="memes_channel_id"),
        app_commands.Choice(name="scammer_reports", value="scammer_reports_channel_id"),
        app_commands.Choice(name="dev_logs", value="dev_logs_channel_id"),
        app_commands.Choice(name="trade_banned", value="trade_banned_channel_id"),
    ])
    async def set_channel(self, interaction: Interaction, channel_type: app_commands.Choice[str], channel: discord.TextChannel) -> None:
        bot = interaction.client
        bot.resources.server_config[channel_type.value] = channel.id
        with open("/data/server_config.json", "w") as f:
            json.dump(bot.resources.server_config, f)
        await interaction.response.send_message(f"✅ **{channel_type.name}** linked to {channel.mention}", ephemeral=True)


    @app_commands.command(name="setup_channels", description="Привязать каналы к боту (только для админов)")
    @app_commands.default_permissions(administrator=True)
    async def setup_channels(self, interaction: Interaction) -> None:

        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("This command only works in a server.", ephemeral=True)
            return
        
        channels = {
            "start": discord.utils.get(guild.text_channels, name="▶️start"),
            "ideas": discord.utils.get(guild.text_channels, name="💡ideas"),
            "reviews": discord.utils.get(guild.text_channels, name="reviews"),
            "donation_logs": discord.utils.get(guild.text_channels, name="donation-logs"),
            "memes": discord.utils.get(guild.text_channels, name="memes"),
            "scammer_reports": discord.utils.get(guild.text_channels, name="scammer-reports"),
            "dev_logs": discord.utils.get(guild.text_channels, name="dev-logs"),
            "trade_banned": discord.utils.get(guild.text_channels, name="trade-banned"),
        }

        missing = [name for name, ch in channels.items() if ch is None]
        if missing:
            await interaction.response.send_message(
                f"❌ Missing channels: {', '.join(missing)}. Please create them first.",
                ephemeral=True
            )
            return

        bot = interaction.client
        bot.resources.server_config = {
            "start_channel_id": channels["start"].id,
            "ideas_channel_id": channels["ideas"].id,
            "reviews_channel_id": channels["reviews"].id,
            "donation_logs_channel_id": channels["donation_logs"].id,
            "memes_channel_id": channels["memes"].id,
            "scammer_reports_channel_id": channels["scammer_reports"].id,
            "dev_logs_channel_id": channels["dev_logs"].id,
            "trade_banned_channel_id": channels["trade_banned"].id,
        }

        await interaction.response.send_message(
            f"✅ Channels configured: {', '.join([ch.mention for ch in channels.values() if ch])}",
            ephemeral=True
        )
        with open("server_config.json", "w") as f:
            json.dump(bot.resources.server_config, f)

    @discord.app_commands.command(name="setup_rules", description="Отправить правила в канал #start (только для админов)")
    @discord.app_commands.default_permissions(administrator=True)
    async def setup_rules(self, interaction: Interaction) -> None:
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("This command only works in a server.", ephemeral=True)
            return

        bot = interaction.client
        start_channel_id = bot.resources.server_config.get("start_channel_id")
        
        if not start_channel_id:
            await interaction.response.send_message("❌ Run /setup_channels first.", ephemeral=True)
            return

        start_channel = guild.get_channel(start_channel_id)
        if not start_channel:
            await interaction.response.send_message("❌ Channel not found. Run /setup_channels again.", ephemeral=True)
            return

        # 👇 ТВОЙ ПОЛНЫЙ ТЕКСТ ПРАВИЛ (можно оставить как есть)
        rules_text = """
**📜 Server Rules**

**Disclaimer of Liability:**
All trades and transactions conducted through this server are done at your own risk.
The server and its staff bear no responsibility for any trades, bans, or in-game mutes.
All donations are non-refundable and cannot be transferred to another user.

**Decimal Places for Offers:**
Listing rates may use at most three decimal places (e.g. 0.195) to prevent petty undercutting.
Do not repost an offer just to undercut others by a tiny rate difference.

**Transcripts:**
Trade transcripts are available on the admin's server only. You may request a specific trade ticket and we will send it to you via email.
Transcripts are not sent by DM.

**Trade System Abuse:**
Any abuse of the trade system may result in revocation of trade privileges or removal from the server, regardless of donations.
This includes spam posting, excessive undercutting, falsifying completions, and bypassing any limits.
Do not repeatedly delete and repost listings to bump your listing to the top of a channel.

**Staff Vouching:**
Server staff will never vouch for trades or traders.
Claims such as "staff knows me" or "I trade with staff often" are not endorsements and will not be treated as such.
You are responsible for doing your own checks before trading.

**Sponsorships:**
Paid sponsorships are advertising only, not a vouch, guarantee, or endorsement from this server.
Sponsors are not immune to the rules; violations may still result in a ban.

**Vouch Pages:**
Do not use another member's Forum vouch/feedback thread or ask for vouches /Feedbacks on someone else's page.
Build your own reputation through your own vouches/feedbacks.
Link your own vouch/feedback thread to your account. Use the server's vouch /Feedback system in tickets instead of sending Forum links.

**Proxy Trading:**
If someone trades on your account or on your behalf, you remain fully responsible for their actions.
Staff action against a proxy or alt trader may also apply to the account owner.

**Server Invites:**
Do not invite users to any other server or website. This will result in a ban.

**Direct Messages:**
Never advertise in users' direct messages.
Do not DM users to buy or sell gold in order to bypass the listing and ticket system.
Always use the ticket system.
Falsifying or manipulating completed trade counts will result in a reset and/or trade ban.

**Weekly Trade Limits:**
Weekly trade limits apply based on your donation tier and are enforced automatically.
Hitting your cap removes your sales channel access until the Monday reset or until you have an active subscription.
Attempting to bypass limits with alts or referral abuse may result in a ban.

**Crypto & Payments:**
Do not accept or start a trade if you are unable to pay immediately, unless both parties explicitly agree otherwise in the ticket.
When paying by crypto, use the wallet address confirmed in the ticket.
If no payment timeframe is agreed in the ticket, payment must be sent within 10 minutes.
Deliberately delaying payment after receiving GP, or sending the wrong amount without agreement, may be treated as scam behavior.
Chargebacks or payment reversals after a completed trade will result in a trade ban.

**Alt Accounts & Ban Evasion:**
Using alternate accounts to bypass a trade ban, weekly limit, or prior removal is not allowed.
Staff may link accounts by behavior, payment details, or other evidence at their discretion.

**Fixed Rate Listings:**
When a listing shows Fixed Rate, both parties should treat that price as agreed.
Only open a fixed-rate listing if you accept the rate shown.
If you want to negotiate, use a listing without Fixed Rate.

**By clicking 'Agree', you confirm that you have read and agree to these rules.**
        """

        embed = discord.Embed(
            title="📜 Server Rules",
            description=rules_text,
            color=discord.Color.gold()
        )
        view = RulesAgreeView()
        await start_channel.send(embed=embed, view=view)
        await interaction.response.send_message("✅ Rules sent to #start in Embed.", ephemeral=True)


    @app_commands.command(name="setup_memes", description="Отправить приветствие в #memes (только для админов)")
    @app_commands.default_permissions(administrator=True)
    async def setup_memes(self, interaction: Interaction) -> None:
        bot = interaction.client
        channel_id = bot.resources.server_config.get("memes_channel_id")
        if not channel_id:
            await interaction.response.send_message("❌ Run /setup_channels first.", ephemeral=True)
            return
        channel = interaction.guild.get_channel(channel_id)
        await channel.send("😂 **Welcome to the Memes channel!** Post your best WoW memes here.")
        await interaction.response.send_message("✅ Memes channel set up.", ephemeral=True)

    @app_commands.command(name="setup_scammer_reports", description="Отправить инструкцию в #scammer-reports (только для админов)")
    @app_commands.default_permissions(administrator=True)
    async def setup_scammer_reports(self, interaction: Interaction) -> None:
        bot = interaction.client
        channel_id = bot.resources.server_config.get("scammer_reports_channel_id")
        if not channel_id:
            await interaction.response.send_message("❌ Run /setup_channels first.", ephemeral=True)
            return
        channel = interaction.guild.get_channel(channel_id)
        await channel.send("🚨 **Report a Scammer**\n\nIf you were scammed, please provide the following:\n1. Scammer's Discord tag.\n2. Screenshots of the trade.\n3. Description of what happened.\n\nAdmins will review your report.")
        await interaction.response.send_message("✅ Scammer reports channel set up.", ephemeral=True)

    @app_commands.command(name="setup_dev_logs", description="Отправить приветствие в #dev-logs (только для админов)")
    @app_commands.default_permissions(administrator=True)
    async def setup_dev_logs(self, interaction: Interaction) -> None:
        bot = interaction.client
        channel_id = bot.resources.server_config.get("dev_logs_channel_id")
        if not channel_id:
            await interaction.response.send_message("❌ Run /setup_channels first.", ephemeral=True)
            return
        channel = interaction.guild.get_channel(channel_id)
        await channel.send("🛠️ **Server Changelog**\n\nHere we will post updates and changes to the bot and server.")
        await interaction.response.send_message("✅ Dev logs channel set up.", ephemeral=True)

    @app_commands.command(name="setup_trade_banned", description="Отправить инструкцию в #trade-banned (только для админов)")
    @app_commands.default_permissions(administrator=True)
    async def setup_trade_banned(self, interaction: Interaction) -> None:
        bot = interaction.client
        channel_id = bot.resources.server_config.get("trade_banned_channel_id")
        if not channel_id:
            await interaction.response.send_message("❌ Run /setup_channels first.", ephemeral=True)
            return
        channel = interaction.guild.get_channel(channel_id)
        await channel.send("🚫 **Trade Bans**\n\nUsers who fail to complete trades or scam will be listed here.\n\n*Temp bans for delayed payment, perm bans for scamming.*")
        await interaction.response.send_message("✅ Trade banned channel set up.", ephemeral=True)


    @discord.app_commands.command(name="setup_join", description="Включить Rules Gate для новых пользователей (только для админов)")
    @discord.app_commands.default_permissions(administrator=True)
    async def setup_join(self, interaction: Interaction) -> None:
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("This command only works in a server.", ephemeral=True)
            return

        role = discord.utils.get(guild.roles, name="Unverified")
        if not role:
            await interaction.response.send_message("❌ Role @Unverified not found. Create it first.", ephemeral=True)
            return
        
        await interaction.response.send_message(
            f"✅ Rules Gate enabled. New members will receive @{role.name} role.",
            ephemeral=True
        )

    @app_commands.command(name="setup_ideas", description="Создать панель идей с кнопками (только для админов)")
    @app_commands.default_permissions(administrator=True)
    async def setup_ideas(self, interaction: Interaction) -> None:
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("This command only works in a server.", ephemeral=True)
            return

        bot = interaction.client
        ideas_channel_id = bot.resources.server_config.get("ideas_channel_id")
        
        if not ideas_channel_id:
            await interaction.response.send_message("❌ Run /setup_channels first and add #ideas.", ephemeral=True)
            return

        ideas_channel = guild.get_channel(ideas_channel_id)
        if not ideas_channel:
            await interaction.response.send_message("❌ Channel not found.", ephemeral=True)
            return

        embed = discord.Embed(
            title="💡 Ideas & Suggestions",
            description="Post your ideas for the server here. Other members can vote using the buttons below.",
            color=discord.Color.blue()
        )
        view = IdeasView()
        await ideas_channel.send(embed=embed, view=view)
        await interaction.response.send_message("✅ Ideas panel sent to #ideas.", ephemeral=True)

    @app_commands.command(
        name="setup_start",
        description="Создать панель в #start (только для админов)",
    )
    @app_commands.default_permissions(administrator=True)
    async def setup_start(self, interaction: Interaction) -> None:
      from dcbot.presentation.ui.panel.start_panel import StartPanelPart1, StartPanelPart2

      bot = interaction.client
      start_channel_id = bot.resources.server_config.get("menu_channel_id") or bot.resources.server_config.get("start_channel_id")

      if not start_channel_id:
        await interaction.response.send_message(
            "❌ Run /setup_channels first.", ephemeral=True
        )
        return

      start_channel = interaction.guild.get_channel(start_channel_id)
      if not start_channel:
        await interaction.response.send_message(
            "❌ Channel not found.", ephemeral=True
        )
        return

      embed = discord.Embed(
          title="🏛️ WoW Matchmaking",
          description=(
              "**⚠️ BE CAUTIOUS! ⚠️**\n**TRADE AT YOUR OWN RISK!**\n\n"
              "**PLEASE SELECT OPTIONS FROM THE DROPDOWN BELOW.**"
          ),
          color=discord.Color.gold(),
      )

      await start_channel.send(embed=embed, view=StartPanelPart1())
      await start_channel.send(view=StartPanelPart2()
      )

      await interaction.response.send_message(
          "✅ Start panel sent.", ephemeral=True
      )

    @app_commands.command(
        name="setup_donate",
        description="Post custom donation text from the bot with the Donate button",
    )
    @app_commands.default_permissions(administrator=True)
    async def setup_donate(self, interaction: Interaction) -> None:
        await interaction.response.send_modal(DonationTextModal())



class RulesAgreeView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="✅ Agree to rules", style=discord.ButtonStyle.green, custom_id="agree_rules")
    async def agree_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Обработчик кнопки 'Agree'."""
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("This button only works in a server.", ephemeral=True)
            return

        member = interaction.user
        unverified_role = discord.utils.get(guild.roles, name="Unverified")
        member_role = discord.utils.get(guild.roles, name="Member") or discord.utils.get(guild.roles, name="Verified")

        if not unverified_role or not member_role:
            await interaction.response.send_message(
                "❌ Roles @Unverified or @Member not found. Contact an admin.",
                ephemeral=True
            )
            return

        try:
            await member.remove_roles(unverified_role)
            await member.add_roles(member_role)
            await interaction.response.send_message("✅ You have agreed to the rules! Welcome!", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ Error: {e}", ephemeral=True)

class IdeasView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="✅ Agree", style=discord.ButtonStyle.green, custom_id="idea_agree")
    async def agree_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Просто добавляем реакцию (или можно вести счетчик в БД)
        await interaction.response.send_message("✅ You agreed with this idea!", ephemeral=True)

    @discord.ui.button(label="❌ Disagree", style=discord.ButtonStyle.red, custom_id="idea_disagree")
    async def disagree_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("❌ You disagreed with this idea.", ephemeral=True)

class DonationTextModal(discord.ui.Modal, title="Post Donation Message"):
    content = discord.ui.TextInput(
        label="Message text",
        style=discord.TextStyle.paragraph,
        placeholder="Paste your donation roles & subscriptions text here...",
        required=True,
        max_length=4000,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        from discord.http import Route

        payload = {
            "flags": 32768,  # IS_COMPONENTS_V2
            "components": [
                {
                    "type": 17,  # Container
                    "accent_color": 0xF1C40F,
                    "components": [
                        {
                            "type": 9,  # Section
                            "components": [
                                {
                                    "type": 10,  # TextDisplay
                                    "content": self.content.value,
                                }
                            ],
                            "accessory": {
                                "type": 2,  # Button
                                "style": 3,  # Success (Green)
                                "label": "Donate",
                                "emoji": {"name": "🎁"},
                                "custom_id": "persistent_donation_ticket_btn",
                            },
                        }
                    ],
                }
            ],
        }

        route = Route("POST", "/channels/{channel_id}/messages", channel_id=interaction.channel_id)
        await interaction.client.http.request(route, json=payload)
        await interaction.response.send_message("✅ Donation message with side button posted!", ephemeral=True)