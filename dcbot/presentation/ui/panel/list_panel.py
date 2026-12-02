from typing import cast
from datetime import datetime
from enum import Enum
import re
from typing_extensions import Self

import discord
from dataclasses import dataclass
from typing import Any, Callable, Protocol, Union

from discord.ui import Item

from dcbot.common.dc_formatter import DCFormatter
from dcbot.common.dc_reply import safe_reply
from dcbot.common.types import ListingAmount, ListingDetail, ListingMethod, ListingRate, UserTradeDomain, UserTradeType, UserTradeIntent, UserTradeRealm, UserTradeFaction
from dcbot.domain.listing.service import ListingService
from dcbot.error import DuplicateListingError, ListingNotFoundError, NoPermissionError, UserNotFoundError
from dcbot.infrastructure.persistence.models import ListingModel
from dcbot.presentation.contracts import AccountControllerProtocol, ListingControllerProtocol, TicketControllerProtocol
from dcbot.dcbot import DCBot


class CreateListingCallback(Protocol):

    async def __call__(
        self,
        user_id: int,
        trade_domain: UserTradeDomain,
        trade_type: UserTradeType,
        trade_intent: UserTradeIntent,
        is_fixed_price: bool,
        detail: ListingDetail,
        amount: ListingAmount,
        rate: ListingRate,
        method: ListingMethod,
    ) -> tuple[ListingModel,
               discord.TextChannel]:
        ...


class RenderNewListingCallback(Protocol):

    async def __call__(
        self,
        listing: ListingModel,
        channel: discord.TextChannel,
        interaction: discord.Interaction
    ) -> None:
        ...


# 挂单面板本身
@dataclass
class ListPanelViewModel:
    translator: Callable[..., str]
    # user info
    user_id: int
    user_created_at: datetime

    total_donated: float
    total_trades: int

    vip_level: int

    # list info
    list_id: int
    detail: ListingDetail
    amount: ListingAmount
    rate: ListingRate
    method: ListingMethod
    is_fixed_price: bool
    trade_intent: UserTradeIntent

    is_edit: bool
    message: discord.message.Message | None = None


class ListPanel:

    def __init__(self, view_model: ListPanelViewModel):
        self._view_model = view_model
        self.view = ListPanelView(self._view_model)

    async def render(self, channel: discord.TextChannel, interaction: discord.Interaction) -> int:
        """渲染挂单面板（显示挂单的详细信息和用户信息）。"""
        if channel is None:
            raise ValueError("Channel is None. Cannot send the list panel.")

        self.embed = self.build_embed(interaction.user.display_name, interaction.user.display_avatar.url)
        if self._view_model.is_edit and self._view_model.message is not None:
            list_panel = await self._view_model.message.edit(embed=self.embed, view=self.view)
        else:
            list_panel = await channel.send(embed=self.embed, view=self.view)
        await interaction.response.send_message(
            f"{self._view_model.translator('listing.on_create_success',channel_link=channel.mention)}",
            ephemeral=True
        )

        return list_panel.id

    async def render_headless(self, channel: discord.TextChannel, name: str, avatar_url: str | None) -> int:
        """无 interaction 渲染（供巡检重发使用）：只 channel.send，返回 message_id。"""
        if channel is None:
            raise ValueError("Channel is None. Cannot send the list panel.")

        self.embed = self.build_embed(name, avatar_url)
        list_panel = await channel.send(embed=self.embed, view=self.view)
        return list_panel.id

    def build_embed(self, name: str, avatar_url: str | None) -> discord.Embed:
        """构建挂单面板的 Embed 消息模版（头像/昵称由调用方传入，避免依赖 interaction）。"""

        # 这部分信息所有人都可以看到，因此不需要国际化处理
        embed = discord.Embed(
            title=f"{self._view_model.trade_intent.value.upper()}",
            color=discord.Color.gold(),
        )

        formatter = DCFormatter.dc_format_kv_line_small
        list_info = "\n".join([
            formatter("🪙 Amount",
                      self._view_model.amount.value,
                      width=10),
            formatter(
                f"📈 Rate{'(Fixed Price)' if self._view_model.is_fixed_price else ''}",
                self._view_model.rate.value,
                width=10
            ),
            formatter("💳 Method",
                      self._view_model.method.value,
                      width=10),
            formatter("📦 Detail",
                      self._view_model.detail.value,
                      width=10),
        ])

        user_info = f"""
```yaml
👤 User          : {name}
📅 Joined At     : {self._view_model.user_created_at.strftime('%Y-%m-%d %H:%M:%S')}
💎 Total Donated : ${self._view_model.total_donated:.2f}
🔄 Total Trades  : {self._view_model.total_trades}
⭐ VIP Level     : {self._view_model.vip_level}
```
""".strip()

        embed.description = "\n".join([list_info, user_info])
        if avatar_url is not None:
            embed.set_thumbnail(url=avatar_url)
        return embed


class ListPanelOperation(str, Enum):
    CONTRACT = "contract"
    DELETE = "delete"
    EDIT = "edit"
    INFO = "info"


class ListPanelOperationButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r'button:(?P<op>contract|delete|edit|info):(?P<id>[0-9]+)'
):
    STYLES = {
        ListPanelOperation.CONTRACT: (discord.ButtonStyle.green,
                                      "✔"),
        ListPanelOperation.DELETE: (discord.ButtonStyle.red,
                                    "❌"),
        ListPanelOperation.EDIT: (discord.ButtonStyle.blurple,
                                  "✏️"),
        ListPanelOperation.INFO: (discord.ButtonStyle.gray,
                                  "ℹ️")
    }

    def __init__(self, op: ListPanelOperation, list_id: int):
        self.op = op
        self.listing_id = list_id

        style, label = self.STYLES[op]
        super().__init__(discord.ui.Button(row=0, label=label, style=style, custom_id=f"button:{op.value}:{list_id}"))

    @classmethod
    async def from_custom_id(
        cls: type[Self],
        interaction: discord.Interaction,
        item: Item[Any],
        match: re.Match[str],
        /
    ):
        list_id = int(match["id"])
        op = ListPanelOperation(match["op"])
        return cls(op=op, list_id=list_id)

    async def callback(self, interaction: discord.Interaction) -> None:
        bot = cast("DCBot", interaction.client)

        listing_controller: ListingControllerProtocol = bot.get_controller("ListingController")
        account_controller: AccountControllerProtocol = bot.get_controller("AccountController")
        ticket_controller: TicketControllerProtocol = bot.get_controller("TicketController")

        listing_service = bot.resources.listing_service

        _, translator = await account_controller.user_init(interaction)

        if self.op == ListPanelOperation.CONTRACT:
            await self._contract_callback(interaction, ticket_controller)
        if self.op == ListPanelOperation.DELETE:
            await self._delete_callback(translator, listing_service, interaction)
        if self.op == ListPanelOperation.INFO:
            await self._info_callback(translator, listing_service, interaction, account_controller)
        if self.op == ListPanelOperation.EDIT:
            await self._edit_callback(translator, listing_service, interaction, listing_controller)

    async def _contract_callback(
        self,
        interaction: discord.Interaction,
        ticket_controller: TicketControllerProtocol,
    ) -> None:
        try:
            # Проверяем, что interaction не пустой
            if not interaction:
                print("ERROR: interaction is None")
                return
            
            # Вызываем создание тикета
            print(f"DEBUG: Creating ticket for listing {self.listing_id}")
            await ticket_controller.create_ticket_panel(interaction, self.listing_id)
            print(f"DEBUG: Ticket created successfully")
            
        except Exception as e:
            # Если что-то пошло не так, выводим ошибку в консоль
            print(f"ERROR in _contract_callback: {str(e)}")
            import traceback
            traceback.print_exc()
            # Пытаемся ответить пользователю, чтобы он не видел "вечную загрузку"
            try:
                await interaction.response.send_message(
                    f"Error creating ticket: {str(e)}",
                    ephemeral=True
                )
            except:
                pass

    async def _delete_callback(
        self,
        translator: Callable[...,
                             str],
        listing_service: ListingService,
        interaction: discord.Interaction
    ) -> None:
        try:
            await listing_service.inactive_listing(user_id=interaction.user.id, listing_id=self.listing_id)
            await interaction.response.send_message(translator("listing.on_delete_success"), ephemeral=True)
        except NoPermissionError:
            await safe_reply(interaction, translator("error.no_permission"), ephemeral=True)
        except Exception as e:
            await safe_reply(interaction, translator("error.unknown_error.description"), ephemeral=True)
            print(f"Error in ListPanelOperationButton.delete_callback: {str(e)}")

    async def _edit_callback(
        self,
        translator: Callable[...,
                             str],
        listing_service: ListingService,
        interaction: discord.Interaction,
        controller: ListingControllerProtocol
    ) -> None:

        async def _render_edited_listing_callback(
            listing: ListingModel,
            channel: discord.TextChannel,
            message: discord.message.Message | None,
            interaction: discord.Interaction
        ) -> None:
            await controller.render_listing_panel(listing, channel, interaction, is_edit=True, message=message)

        view_model = ListEditPanelViewModel(
            translator=translator,
            listing_id=self.listing_id,
            edit_listing=listing_service.edit_listing,
            render_edited_listing=_render_edited_listing_callback,
            render_new_listing=controller.render_listing_panel
        )
        modal = ListEditPanelModal(view_model)
        await interaction.response.send_modal(modal)

    async def _info_callback(
        self,
        translator: Callable[...,
                             str],
        listing_service: ListingService,
        interaction: discord.Interaction,
        controller: AccountControllerProtocol
    ) -> None:
        try:
            owner_id = await listing_service.get_owner_of_listing(self.listing_id)
            if interaction.channel is None:
                raise ValueError("Interaction channel is not available.")

            channel_info = listing_service.get_channel_info(interaction.channel.id)
            if channel_info is None:
                raise ValueError(f"Channel info for listing {self.listing_id} not found.")
            trade_domain, trade_type, _ = channel_info

            await controller.render_profile(interaction, owner_id)
            await controller.render_review_detail(
                interaction,
                owner_id,
                UserTradeDomain(trade_domain),
                UserTradeType(trade_type),
                is_followup=True
            )
        except Exception as e:
            await safe_reply(interaction, translator("error.unknown_error.description"), ephemeral=True)
            print(f"Error in ListPanelOperationButton.info_callback: {str(e)}")


class ListPanelView(discord.ui.View):

    def __init__(self, view_model: ListPanelViewModel):
        super().__init__(timeout=None)
        self._view_model = view_model

        self.add_item(ListPanelOperationButton(ListPanelOperation.CONTRACT, self._view_model.list_id))
        self.add_item(ListPanelOperationButton(ListPanelOperation.DELETE, self._view_model.list_id))
        self.add_item(ListPanelOperationButton(ListPanelOperation.EDIT, self._view_model.list_id))
        self.add_item(ListPanelOperationButton(ListPanelOperation.INFO, self._view_model.list_id))


# 用于创建挂单的面板，用户可以在该面板中输入挂单的描述、数量、价格和交易方式等信息。
@dataclass
class ListApplyPanelViewModel:
    translator: Callable[..., str]
    trade_domain: UserTradeDomain
    trade_type: Union[UserTradeType, None]
    trade_intent: Union[UserTradeIntent, None]
    is_fixed_price: Union[bool, None]
    
    create_new_listing: CreateListingCallback
    render_new_listing: RenderNewListingCallback

    trade_realm: Union[UserTradeRealm, None] = None
    trade_faction: Union[UserTradeFaction, None] = None


class ListApplyPanel:

    def __init__(self, view_model: ListApplyPanelViewModel):
        self._view_model = view_model
        self.view = ListApplyPanelView(self._view_model)
        self.embed = self.build_embed()

    async def render(self, interaction: discord.Interaction) -> None:
        """渲染挂单申请面板（选择交易领域、类型和意图）。"""
        await interaction.response.send_message(embed=self.embed, view=self.view, ephemeral=True)

    def build_embed(self) -> discord.Embed:
        """构建挂单申请面板的 Embed 消息模版。"""

        # 1. 获取国际化文本
        translator = self._view_model.translator

        # 2. 创建主 Embed 结构
        embed = discord.Embed(
            title=translator("listing"),
            description=translator("listing.description"),
            color=discord.Color.gold(),
        )
        return embed


class ListApplyPanelView(discord.ui.View):

    def __init__(self, view_model: ListApplyPanelViewModel):
        super().__init__(timeout=None)
        self._view_model = view_model

        translator = self._view_model.translator
        self.select_trade_type.placeholder = f"📖 : {translator('common.trade_type')}"
        self.select_trade_type.options = [
            discord.SelectOption(label=translator(f"common.trade_type.{trade_type.value}"),
                                 value=trade_type.value) for trade_type in UserTradeType
        ]

        self.select_trade_intent.placeholder = f"🔄 : {translator('common.trade_intent')}"
        self.select_trade_intent.options = [
            discord.SelectOption(
                label=translator(f"common.trade_intent.{trade_intent.value}"),
                value=trade_intent.value
            ) for trade_intent in UserTradeIntent
        ]

        # ВНИМАНИЕ: select_is_fixed_price перенесен в модальное окно (ListApplyPanelModal)
        # Убираем настройку из __init__, чтобы освободить место для Realm и Faction

        self.select_realm.placeholder = "🌍 : Realm"
        self.select_realm.options = [
            discord.SelectOption(label=r.value.capitalize(), value=r.value)
            for r in UserTradeRealm
        ]

        self.select_faction.placeholder = "⚔️ : Faction"
        self.select_faction.options = [
            discord.SelectOption(label=f.value.capitalize(), value=f.value)
            for f in UserTradeFaction
        ]

        self.button_create.label = "➕"

    # ------------------ Row 0: trade type Select ------------------
    @discord.ui.select(row=0)
    async def select_trade_type(self, interaction: discord.Interaction, select: discord.ui.Select):
        if not select.values:
            return
        selected_value = select.values[0]
        trade_type = UserTradeType(selected_value)
        self._view_model.trade_type = trade_type
        await interaction.response.defer()

    # ------------------ Row 1: trade intent Select ------------------
    @discord.ui.select(row=1)
    async def select_trade_intent(self, interaction: discord.Interaction, select: discord.ui.Select):
        if not select.values:
            return
        selected_value = select.values[0]
        trade_intent = UserTradeIntent(selected_value)
        self._view_model.trade_intent = trade_intent
        await interaction.response.defer()

    # ------------------ Row 2: is fixed price Select (ОСТАВЛЕН В КОДЕ, НО НЕ В МЕНЮ) ------------------
    async def select_is_fixed_price(self, interaction: discord.Interaction, select: discord.ui.Select):
        # Этот метод больше не вызывается из View, но остается для совместимости
        if not select.values:
            return
        selected_value = select.values[0]
        self._view_model.is_fixed_price = selected_value == "yes"
        await interaction.response.defer()

    # ------------------ Row 2: realm Select ------------------
    @discord.ui.select(row=2)
    async def select_realm(self, interaction: discord.Interaction, select: discord.ui.Select):
        if not select.values:
            return
        self._view_model.trade_realm = UserTradeRealm(select.values[0])
        await interaction.response.defer()

    # ------------------ Row 3: faction Select ------------------
    @discord.ui.select(row=3)
    async def select_faction(self, interaction: discord.Interaction, select: discord.ui.Select):
        if not select.values:
            return
        self._view_model.trade_faction = UserTradeFaction(select.values[0])
        await interaction.response.defer()

    # ------------------ Row 4: create btn ------------------
    @discord.ui.button(row=4, style=discord.ButtonStyle.green)
    async def button_create(self, interaction: discord.Interaction, button: discord.ui.Button):
        """创建挂单按钮的回调函数。"""
        # Просто открываем модальное окно. Проверка будет внутри on_submit.
        modal = ListApplyPanelModal(self._view_model)
        await interaction.response.send_modal(modal)


class ListApplyPanelModal(discord.ui.Modal):

    def __init__(self, view_model: ListApplyPanelViewModel):
        self._view_model = view_model

        translator = self._view_model.translator

        title = translator(f"common.trade_domain.{self._view_model.trade_domain.value}")
        super().__init__(title=title)

        self.amount = discord.ui.TextInput(
            label=translator("listing.amount"),
            style=discord.TextStyle.short,
            placeholder=translator("listing.amount.placeholder"),
            required=True,
            max_length=32,
        )
        self.rate = discord.ui.TextInput(
            label=translator("listing.rate"),
            style=discord.TextStyle.short,
            placeholder=translator("listing.rate.placeholder"),
            required=True,
            max_length=32,
        )
        self.method = discord.ui.TextInput(
            label=translator("listing.method"),
            style=discord.TextStyle.short,
            placeholder=translator("listing.method.placeholder"),
            required=True,
            max_length=128,
        )
        self.detail = discord.ui.TextInput(
            label=translator("listing.detail"),
            style=discord.TextStyle.short,
            placeholder=translator("listing.detail.placeholder"),
            default="",
            required=False,
            max_length=128,
        )
        self.add_item(self.amount)
        self.add_item(self.rate)
        self.add_item(self.method)
        self.add_item(self.detail)

    async def on_submit(self, interaction: discord.Interaction) -> None:

        # 校验用户输入的内容是否符合要求
                # 校验用户输入的内容是否符合要求
        if not all([
            self._view_model.trade_type,
            self._view_model.trade_intent,
            self._view_model.trade_realm,
            self._view_model.trade_faction
        ]):
            await interaction.response.send_message(
                self._view_model.translator("listing.create_category_warning"),
                ephemeral=True
            )
            return

        try:
            full_detail = f"[{self._view_model.trade_realm.value.upper()}] [{self._view_model.trade_faction.value.upper()}] {self.detail.value}"

            listing, channel = await self._view_model.create_new_listing(
                user_id=interaction.user.id,
                trade_domain=self._view_model.trade_domain,
                trade_type=self._view_model.trade_type,
                trade_intent=self._view_model.trade_intent,
                is_fixed_price=False,  # <-- ЗАМЕНИТЬ НА False (вместо self._view_model.is_fixed_price)
                detail=ListingDetail(full_detail),
                amount=ListingAmount(self.amount.value),
                rate=ListingRate(self.rate.value),
                method=ListingMethod(self.method.value),
            )

            # 调用 render_new_listing 方法渲染新创建的挂单面板
            await self._view_model.render_new_listing(listing, channel, interaction)
        except NoPermissionError as e:
            await safe_reply(
                interaction=interaction,
                content=self._view_model.translator("error.no_permission",
                                                    username=interaction.user.name),
                ephemeral=True
            )
        except DuplicateListingError as e:
            await safe_reply(
                interaction=interaction,
                content=self._view_model.translator("error.duplicate_listing",
                                                    username=interaction.user.name),
                ephemeral=True
            )
        except Exception as e:
            await safe_reply(
                interaction=interaction,
                content=self._view_model.translator("error.unknown_error.description"),
                ephemeral=True
            )
            print(f"Error in ListApplyPanelModal.on_submit: {str(e)}")  # 打印错误信息到控制台


class EditListingCallback(Protocol):

    async def __call__(
        self,
        user_id: int,
        listing_id: int,
        rate: ListingRate,
        method: ListingMethod,
    ) -> tuple[ListingModel,
               discord.TextChannel,
               discord.message.Message | None]:
        ...


class RenderEditedListingCallback(Protocol):

    async def __call__(
        self,
        listing: ListingModel,
        channel: discord.TextChannel,
        message: discord.message.Message | None,
        interaction: discord.Interaction
    ) -> None:
        ...


@dataclass
class ListEditPanelViewModel:
    translator: Callable[..., str]
    listing_id: int
    edit_listing: EditListingCallback
    render_edited_listing: RenderEditedListingCallback
    render_new_listing: RenderNewListingCallback


class ListEditPanelModal(discord.ui.Modal):

    def __init__(self, view_model: ListEditPanelViewModel):
        self._view_model = view_model

        translator = self._view_model.translator

        title = translator(f"listing.edit")
        super().__init__(title=title)

        self.rate = discord.ui.TextInput(
            label=translator("listing.rate"),
            style=discord.TextStyle.short,
            placeholder=translator("listing.rate.placeholder"),
            required=True,
            max_length=32,
        )
        self.method = discord.ui.TextInput(
            label=translator("listing.method"),
            style=discord.TextStyle.short,
            placeholder=translator("listing.method.placeholder"),
            required=True,
            max_length=128,
        )
        self.add_item(self.rate)
        self.add_item(self.method)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        translator = self._view_model.translator
        try:
            listing, channel, message = await self._view_model.edit_listing(
                user_id=interaction.user.id, listing_id=self._view_model.listing_id, rate=ListingRate(self.rate.value),
                method=ListingMethod(self.method.value)
            )

            if message is None:
                # 原来的挂单消息不存在，可能是被删除了，直接渲染新的挂单面板
                await self._view_model.render_new_listing(listing, channel, interaction)
            else:
                await self._view_model.render_edited_listing(listing, channel, message, interaction)

        except UserNotFoundError as e:
            await safe_reply(
                interaction,
                translator("error.user_not_found",
                           username=f"<@{e.user_id}>"),
                ephemeral=True
            )
        except ListingNotFoundError as e:
            await safe_reply(
                interaction=interaction,
                content=translator("error.listing_not_found",
                                   username=interaction.user.name),
                ephemeral=True
            )

        except NoPermissionError as e:
            await safe_reply(
                interaction=interaction,
                content=translator("error.no_permission",
                                   username=interaction.user.name),
                ephemeral=True
            )
        except DuplicateListingError as e:
            await safe_reply(
                interaction=interaction,
                content=translator("error.duplicate_listing",
                                   username=interaction.user.name),
                ephemeral=True
            )
        except Exception as e:
            await safe_reply(
                interaction=interaction,
                content=translator("error.unknown_error.description"),
                ephemeral=True
            )
            print(f"Error in ListEditPanelModal.on_submit: {str(e)}")  # 打印错误信息到控制台
