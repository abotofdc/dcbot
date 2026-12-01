import json
from typing import Protocol
from pathlib import Path
import discord
import asyncio


class NetworkFileDownloader(Protocol):

    async def __call__(self, url: str) -> Path:
        ...


class ChannelAdaptor:
    MIN_CHANNEL_BREAK_TIME = 10  # 最小频道创建间隔时间，单位为秒

    def __init__(self) -> None:
        self._channel_update_time = None
        self._channel_update_time_lock = asyncio.Lock()  # 用于保护 _channel_update_time 的锁

    async def create_category(self, guild: discord.Guild, category_name: str) -> discord.CategoryChannel:
        existing_category = discord.utils.get(guild.categories, name=category_name)
        if existing_category:
            print(f"分类 '{category_name}' 已存在于服务器 '{guild.name}' 中, 跳过创建。")
            return existing_category  # 如果分类已存在，则直接返回该分类

        overwrites = {
            guild.default_role:
                discord.PermissionOverwrite(read_messages=True, send_messages=False, manage_channels=False),
            guild.me:
                discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_channels=True),
        }
        category = await guild.create_category(category_name, overwrites=overwrites)
        print(f"创建服务器 '{guild.name}' 下的分类 '{category_name}' 成功, 等待5秒以确保 Discord API 有时间处理请求...")
        await asyncio.sleep(5)  # 等待5秒，确保 Discord API 有时间处理请求
        return category

    async def create_public_channel_readonly(
        self, guild: discord.Guild, category: discord.CategoryChannel, channel_name: str
    ) -> discord.TextChannel:
        for channel in category.channels:
            if channel.name == channel_name and isinstance(channel, discord.TextChannel):
                print(f"文本频道 '{channel_name}' 已存在于服务器 '{guild.name}' 的分类 '{category.name}' 中，跳过创建。")
                return channel  # 如果频道已存在，则直接返回该频道

        overwrites = {
            guild.default_role:
                discord.PermissionOverwrite(read_messages=True, send_messages=False, manage_channels=False),
            guild.me:
                discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_channels=True),
        }
        text_channel = await guild.create_text_channel(
            name=channel_name,
            overwrites=overwrites,
            category=category,
        )
        print(f"成功创建文本频道 '{channel_name}' 于服务器 '{guild.name}' 的分类 '{category.name}' 中, 等待5秒以确保 Discord API 有时间处理请求...")
        await asyncio.sleep(5)  # 等待5秒，确保 Discord API 有时间处理请求
        return text_channel

    async def create_private_channel(
        self, guild: discord.Guild, category: discord.CategoryChannel, channel_name: str, members: list[discord.Member]
    ) -> discord.TextChannel | None:
        """在指定的 Discord 服务器中创建一个新的交易用文本频道。"""

        existing_channel = discord.utils.get(guild.channels, name=channel_name)
        if existing_channel:
            return None  # 如果频道已存在，则说明创建失败，得换个名字再试

        while True:
            # 检查上次更新频道的时间，确保不会触发dc限制
            async with self._channel_update_time_lock:
                current_time = asyncio.get_event_loop().time()
                if (self._channel_update_time
                    is None) or (current_time - self._channel_update_time >= self.MIN_CHANNEL_BREAK_TIME):
                    overwrites = {
                        guild.default_role:
                            discord.PermissionOverwrite(
                                read_messages=False, send_messages=False, manage_channels=False, view_channel=False
                            ),
                        guild.me:
                            discord.PermissionOverwrite(
                                read_messages=True, send_messages=True, manage_channels=True, view_channel=True
                            ),
                        **{
                            member:
                                discord.PermissionOverwrite(
                                    read_messages=True, send_messages=True, manage_channels=False, view_channel=True
                                ) for member in members
                        },
                    }
                    new_channel = await guild.create_text_channel(
                        name=channel_name, overwrites=overwrites, category=category
                    )
                    self._channel_update_time = current_time
                    return new_channel

            await asyncio.sleep(1)  # 等待一秒后再尝试创建频道

    async def delete_category_recursively(self, guild: discord.Guild, category_name: str) -> None:
        """删除指定的分类及其下的所有频道。"""
        category = discord.utils.get(guild.categories, name=category_name)
        if category is None:
            return

        # 先删除分类下的所有频道
        for channel in category.channels:
            await channel.delete()
            print(f"正在删除频道 {category.name}-'{channel.name}'，请稍候...")
            await asyncio.sleep(5)  # 等待一秒，确保 Discord API 有时间处理请求

        # 然后删除分类本身
        await category.delete()
        print(f"正在删除分类 {category.name}，请稍候...")
        await asyncio.sleep(5)  # 等待一秒，确保 Discord API 有时间处理请求

    async def delete_channel(self, channel: discord.TextChannel) -> None:
        """删除指定的文本频道。"""
        if channel is None:
            return

        while True:
            # 检查上次更新频道的时间，确保不会触发dc限制
            async with self._channel_update_time_lock:
                current_time = asyncio.get_event_loop().time()
                if (self._channel_update_time
                    is None) or (current_time - self._channel_update_time >= self.MIN_CHANNEL_BREAK_TIME):
                    await channel.delete()
                    self._channel_update_time = current_time
                    return

            await asyncio.sleep(1)  # 等待一秒后再尝试删除频道

    async def get_channels_by_category(self, guild: discord.Guild, category_name: str) -> list[discord.TextChannel]:
        """获取指定分类下的所有文本频道。"""
        category = discord.utils.get(guild.categories, name=category_name)
        if category is None:
            return []

        return [channel for channel in category.channels if isinstance(channel, discord.TextChannel)]

    async def get_channel_by_id(self, guild: discord.Guild, channel_id: int) -> discord.TextChannel | None:
        """根据频道 ID 获取指定的文本频道。"""
        channel = guild.get_channel(channel_id)
        if channel is None:
            channel = await guild.fetch_channel(channel_id)

        if isinstance(channel, discord.TextChannel):
            return channel
        return None

    async def get_member_by_id(self, guild: discord.Guild, member_id: int) -> discord.Member | None:
        """根据成员 ID 获取指定的成员。"""
        member = guild.get_member(member_id)
        if member is None:
            try:
                member = await guild.fetch_member(member_id)
            except discord.NotFound:
                return None
        return member

    async def archive_channel_chat(self, channel: discord.TextChannel, downloader: NetworkFileDownloader) -> str:
        """存档指定文本频道的聊天记录。"""
        if channel is None:
            return ""

        messages = []
        async for message in channel.history(limit=None, oldest_first=True):
            msg = {
                "id": message.id,
                "author_id": message.author.id,
                "author_name": message.author.name,
                "content": message.content,
                "created_at": message.created_at.isoformat(),
                "attachments": [],
            }
            for attachment in message.attachments:
                path = await downloader(attachment.url)
                msg["attachments"].append(str(path))

            messages.append(msg)
        return json.dumps(messages, ensure_ascii=False, indent=4)  # 返回格式化的 JSON 字符串
