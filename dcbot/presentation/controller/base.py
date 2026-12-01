from typing import Callable

from discord import Interaction, Locale
from discord.ext import commands
from dcbot.dcbot import DCBot
from dcbot.infrastructure.auth.service import UserAccountService
from dcbot.infrastructure.i18n.service import LocalizationService


class BaseController(commands.Cog):
    dynamic_items = ()

    def __init__(
        self,
        bot: DCBot,
        auth_service: UserAccountService,
        localization_service: LocalizationService,
    ) -> None:
        self._bot = bot
        self._account_service = auth_service
        self._localization_service = localization_service

    async def user_init(self, interaction: Interaction) -> tuple[Locale, Callable[..., str]]:
        """用户首次使用 Bot 时的初始化操作：创建用户记录、业务信用记录等。"""
        # 如果用户初次使用 Bot，先创建其在数据库中的用户记录
        await self._account_service.create_user_if_not_exists(interaction.user.id, interaction.user.name)

        # 获取用户的语言偏好（后续可接入用户偏好存储）
        user_locale = await self._localization_service.get_user_locale(interaction.user.id)

        translator = self._localization_service.translator(locale=user_locale)

        return user_locale, translator
