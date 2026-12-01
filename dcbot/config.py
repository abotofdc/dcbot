"""项目配置加载模块。"""

import os
from dataclasses import dataclass
import json


@dataclass
class Config:
    """应用运行所需的配置项。"""

    discord_bot_token: str
    database_url: str
    proxy_url: str
    guild_id: int  # 可选: 指定要注册命令的服务器ID
    admin_ids: tuple[int]  # 可选: 指定管理员的用户ID列表
    file_storage_path: str
    error_placeholder: str
    ticket_ttl_minutes: int  # 工单有效期（分钟），全局统一
    dry_run: bool  # 对账巡检是否只算 diff、不真删真发
    admin_panel_enabled: bool  # 是否启用进程内管理面板
    admin_panel_host: str  # 管理面板监听地址（默认仅本机）
    admin_panel_port: int  # 管理面板端口
    admin_panel_token: str  # 管理面板访问 token（空则启动时生成随机 token）

    @classmethod
    def from_json(cls) -> "Config":
        """从配置文件中加载配置。"""

        # 第一配置优先级 /etc/dc_bot.json
        file_path = "/etc/dc_bot/dc_bot.json"

        # 第二配置优先级 ./dc_bot.json
        if not os.path.exists(file_path):
            file_path = "./dc_bot.json"

        # 如果文件不存在，则创建一个默认配置文件
        if not os.path.exists(file_path):
            default_config = {
                "discord_bot_token": "",
                "database_url": "sqlite+aiosqlite:////data/dcbot.db",
                "proxy_url": "",
                "guild_id": 0,  # 可选: 指定要注册命令的服务器ID,
                "admin_ids": [],
                "file_storage_path": "/data/file_storage",
                "error_placeholder": "error.png",
                "ticket_ttl_minutes": 10080,
                "dry_run": False,
                "admin_panel_enabled": True,
                "admin_panel_host": "0.0.0.0",
                "admin_panel_port": 8888,
                "admin_panel_token": ""
            }
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(default_config, f, indent=4)
            print(f"默认配置文件已创建: {file_path}. 请编辑该文件以添加你的配置。")

        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return cls(
            discord_bot_token=data.get("discord_bot_token", ""),
            database_url=data.get("database_url", "sqlite+aiosqlite:////data/dcbot.db"),
            proxy_url=data.get("proxy_url", ""),
            guild_id=data.get("guild_id", 0),
            admin_ids=tuple(data.get("admin_ids", [])),
            file_storage_path=data.get("file_storage_path", "/data/file_storage"),
            error_placeholder=data.get("error_placeholder", "error.png"),
            ticket_ttl_minutes=data.get("ticket_ttl_minutes", 10080), # 7 day
            dry_run=data.get("dry_run", False),
            admin_panel_enabled=data.get("admin_panel_enabled", True),
            admin_panel_host=data.get("admin_panel_host", "0.0.0.0"),
            admin_panel_port=data.get("admin_panel_port", 8888),
            admin_panel_token=data.get("admin_panel_token", "")
        )
