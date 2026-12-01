"""本地化 / i18n 服务：文案与国际化支持。"""

import json
from pathlib import Path
from typing import Callable
from discord import Locale
from dcbot.infrastructure.persistence.database import Database
from dcbot.infrastructure.persistence.repositories import UserRepository
from dcbot.infrastructure.persistence.models import UserModel

_LOCALES_DIR = Path(__file__).parent / "locales"


class LocalizationService:
    """本地化 / i18n 服务 (Localization Service)。"""

    SUPPORTED_LOCALES = [
        Locale.american_english,
        # Locale.chinese,
    ]

    def __init__(
        self, database: Database, locales_dir: Path = _LOCALES_DIR, default_locale: Locale = Locale.american_english
    ) -> None:
        self._database = database
        self._default_locale = default_locale
        self._dictionaries: dict[str, dict[str, str]] = {}
        for locale_file in locales_dir.glob("*.json"):
            with locale_file.open("r", encoding="utf-8") as f:
                self._dictionaries[locale_file.stem] = json.load(f)

    async def get_user_locale(self, user_id: int) -> Locale:
        """根据 User ID 提取对应的语言标识（当前返回默认语言，后续可接入用户偏好存储）。"""
        async with self._database.session() as session:
            user_repo = UserRepository(session)
            user = await user_repo.get_user(user_id)
            if user and user.language:
                return Locale(user.language)
            return self._default_locale

    def get_supported_locales(self) -> list[Locale]:
        """返回支持的语言列表。"""
        return self.SUPPORTED_LOCALES

    def translate(self, key: str, locale: Locale | None = None, **kwargs: object) -> str:
        """支持点分隔路径（例如 'menu.market'）的嵌套 JSON 字典查找。"""
        locale = locale or self._default_locale
        dictionary = self._dictionaries.get(locale.value, self._dictionaries.get(self._default_locale.value, {}))

        # 按点拆分路径节点
        keys = key.split('.')
        current = dictionary

        # 逐层向下查找
        for k in keys:
            if isinstance(current, dict) and k in current:
                current = current[k]
            else:
                current = None
                break

        # 如果找到的是字典，尝试获取内部默认键 "_" 的值
        if isinstance(current, dict):
            template = current.get('_', key)
        elif isinstance(current, str):
            template = current
        else:
            template = key

        try:
            return template.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return template

    def translator(self, locale: Locale | None = None, **kwargs: object) -> Callable[..., str]:
        """提供一个固定了locale的翻译函数，方便在UI中使用。"""

        def translate_with_fixed_locale(key: str, **kwargs: object) -> str:
            return self.translate(key, locale=locale, **kwargs)

        return translate_with_fixed_locale
