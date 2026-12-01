"""工单聊天记录导出：把聊天存档打包为「静态网页 + 附件」的 zip 压缩包。

产物结构：

    ticket_<id>_chat.zip
    ├── index.html          独立的聊天查看页（文字/图片/视频/文件）
    └── attachments/        聊天中引用的附件（图片、视频等，相对路径引用）

仅依赖 Python 标准库，不触及数据库或 Discord；输入为 ``AdminService.get_ticket``
返回的工单字典（其中 ``chat_messages`` 已由 ``_parse_chat_archive`` 解析），
附件路径既可能是绝对路径（``LocalFileAdaptor`` 下载时返回），也可能是相对
占位路径（如 ``error.png``），此处统一按 ``_get_attachment`` 的规则解析。
"""

import io
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

_TEMPLATE_PATH = Path(__file__).with_name("chat_export.html")
_PLACEHOLDER = "__CHAT_DATA_JSON__"

# 附件文件名里不安全的字符统一替换为下划线，避免 zip 内路径穿越/特殊字符问题
_UNSAFE_NAME_RE = re.compile(r"[^0-9A-Za-z._-]")


def _sanitize_name(name: str) -> str:
    cleaned = _UNSAFE_NAME_RE.sub("_", name).strip("._")
    return cleaned or "attachment"


def _resolve_attachment(raw: str, storage_root: Path) -> Path | None:
    """把存档中的附件路径解析为磁盘上的绝对路径；失败返回 None。"""
    try:
        target = Path(raw)
        if not target.is_absolute():
            target = storage_root / target
        return target.resolve()
    except (OSError, ValueError):
        return None


def _json_for_script(data: Any) -> str:
    """序列化后转义 ``<``，防止内容中的 ``</script>`` 提前闭合脚本块。"""
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def build_ticket_chat_export(ticket: dict[str, Any], storage_root: Path) -> tuple[str, bytes]:
    """构建单个工单的聊天记录导出包，返回 ``(文件名, zip 字节)``。"""
    ticket_id = ticket.get("id")
    messages: list[dict[str, Any]] = []
    attachment_map: dict[str, str] = {}  # 磁盘绝对路径 -> zip 内相对路径（去重）
    counter = 0

    for raw_msg in ticket.get("chat_messages") or []:
        if not isinstance(raw_msg, dict):
            continue
        attachments: list[dict[str, Any]] = []
        for raw_path in raw_msg.get("attachments") or []:
            raw_str = str(raw_path)
            name = Path(raw_str).name or raw_str
            src = _resolve_attachment(raw_str, storage_root)
            if src is not None and src.is_file():
                key = str(src)
                arcname = attachment_map.get(key)
                if arcname is None:
                    arcname = f"attachments/{counter:03d}_{_sanitize_name(name)}"
                    counter += 1
                    attachment_map[key] = arcname
                attachments.append({"name": name, "path": arcname})
            else:
                attachments.append({"name": name, "path": None})

        messages.append({
            "id": str(raw_msg.get("id")) if raw_msg.get("id") is not None else None,
            "author_id": str(raw_msg.get("author_id")) if raw_msg.get("author_id") is not None else None,
            "author_name": raw_msg.get("author_name", ""),
            "content": raw_msg.get("content", ""),
            "created_at": raw_msg.get("created_at"),
            "attachments": attachments,
        })

    data: dict[str, Any] = {
        "ticket": {
            "id": ticket_id,
            "trade_domain": ticket.get("trade_domain"),
            "trade_type": ticket.get("trade_type"),
            "detail": ticket.get("detail"),
            "amount": ticket.get("amount"),
            "rate": ticket.get("rate"),
            "method": ticket.get("method"),
            "lister_id": ticket.get("lister_id"),
            "responder_id": ticket.get("responder_id"),
            "monitor_id": ticket.get("monitor_id"),
            "channel_id": ticket.get("channel_id"),
            "created_at": ticket.get("created_at"),
            "closed_at": ticket.get("closed_at"),
            "lister_rating": ticket.get("lister_rating"),
            "lister_comment": ticket.get("lister_comment"),
            "responder_rating": ticket.get("responder_rating"),
            "responder_comment": ticket.get("responder_comment"),
        },
        "messages": messages,
        "exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }

    template = _TEMPLATE_PATH.read_text(encoding="utf-8")
    if _PLACEHOLDER not in template:
        raise RuntimeError(f"导出模板缺少占位符 {_PLACEHOLDER!r}: {_TEMPLATE_PATH}")
    html = template.replace(_PLACEHOLDER, _json_for_script(data))

    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr("index.html", html)
        for src, arcname in attachment_map.items():
            archive.write(src, arcname)

    return f"ticket_{ticket_id}_chat.zip", buffer.getvalue()
