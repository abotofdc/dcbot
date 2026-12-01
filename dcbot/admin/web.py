"""管理面板 HTTP 层：进程内 aiohttp 服务，暴露只读查询与高频写接口。

与 Bot 运行在同一 asyncio 事件循环、同一数据库引擎上，因此不存在跨进程
SQLite 锁问题；写操作全部复用 domain/service，不直接拼 SQL。
"""

import asyncio
import functools
import logging
from pathlib import Path

from aiohttp import web

from dcbot.admin.export import build_ticket_chat_export
from dcbot.admin.service import AdminService
from dcbot.error import ListingNotFoundError, TicketDisputeActiveError, TicketNotFoundError, UserNotFoundError

logger = logging.getLogger(__name__)

_NOT_FOUND = (UserNotFoundError, ListingNotFoundError, TicketNotFoundError)


def _opt_int(value, default=None):
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f"invalid integer: {value!r}")


def _opt_bool(value):
    if value is None or value == "":
        return None
    low = str(value).lower()
    if low in ("1", "true", "yes", "on"):
        return True
    if low in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"invalid boolean: {value!r}")


def route(func):
    """统一鉴权 + 异常转 JSON 响应的装饰器。"""

    @functools.wraps(func)
    async def wrapper(self, request):
        if self._token and request.headers.get("X-Admin-Token", "") != self._token:
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            return await func(self, request)
        except web.HTTPException:
            raise
        except _NOT_FOUND as exc:
            return web.json_response({"error": str(exc)}, status=404)
        except TicketDisputeActiveError:
            return web.json_response({"error": "工单仍处于争议状态，请先取消争议"}, status=409)
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        except Exception as exc:  # noqa: BLE001
            logger.exception("admin panel error: %s", exc)
            return web.json_response({"error": str(exc)}, status=500)

    return wrapper


class AdminPanel:
    """进程内管理面板：负责 aiohttp 服务的启停与路由注册。"""

    def __init__(
        self,
        admin_service: AdminService,
        host: str,
        port: int,
        token: str,
        file_storage_path: str,
    ) -> None:
        self._service = admin_service
        self._host = host
        self._port = port
        self._token = token
        self._runner: web.AppRunner | None = None
        self._index_path = Path(__file__).with_name("panel.html")
        # 附件根目录：与 LocalFileAdaptor.ArchivePathManager 保持一致（展开并解析为绝对路径）
        self._storage_root = Path(file_storage_path).expanduser().resolve()

    async def start(self) -> None:
        app = web.Application()

        app.router.add_get("/", self._index)

        app.router.add_get("/api/meta", self._get_meta)

        app.router.add_get("/api/users", self._list_users)
        app.router.add_get("/api/users/{user_id}", self._get_user)
        app.router.add_post("/api/users/{user_id}/ban", self._set_user_banned)
        app.router.add_post("/api/users/{user_id}/vip", self._set_user_vip)
        app.router.add_post("/api/users/{user_id}/donation", self._set_user_donation)
        app.router.add_post("/api/users/{user_id}/permission", self._set_user_permission)

        app.router.add_get("/api/listings", self._list_listings)
        app.router.add_post("/api/listings/{listing_id}/deactivate", self._deactivate_listing)
        app.router.add_post("/api/listings/{listing_id}/reactivate", self._reactivate_listing)
        app.router.add_get("/api/tickets", self._list_tickets)
        app.router.add_get("/api/tickets/{ticket_id}", self._get_ticket)
        app.router.add_get("/api/tickets/{ticket_id}/export", self._export_ticket)
        app.router.add_post("/api/tickets/{ticket_id}/dispute", self._set_ticket_dispute)
        app.router.add_post("/api/tickets/{ticket_id}/close", self._close_ticket)
        app.router.add_get("/api/attachments", self._get_attachment)

        app.router.add_get("/api/reviews", self._list_reviews)

        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, self._host, self._port)
        await site.start()
        logger.info("管理面板已启动: http://%s:%s", self._host, self._port)

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
            logger.info("管理面板已停止")

    # ---- 页面 ----

    async def _index(self, request: web.Request) -> web.FileResponse:
        return web.FileResponse(self._index_path)

    @route
    async def _get_meta(self, request: web.Request) -> web.Response:
        return web.json_response(self._service.get_meta())

    # ---- 用户 ----

    @route
    async def _list_users(self, request: web.Request) -> web.Response:
        q = request.query
        data = await self._service.list_users(
            user_id=_opt_int(q.get("user_id")),
            username=q.get("username") or None,
            is_banned=_opt_bool(q.get("is_banned")),
            permission=q.get("permission") or None,
            limit=_opt_int(q.get("limit"), 100),
            offset=_opt_int(q.get("offset"), 0),
        )
        return web.json_response({"data": data})

    @route
    async def _get_user(self, request: web.Request) -> web.Response:
        user_id = int(request.match_info["user_id"])
        return web.json_response(await self._service.get_user(user_id))

    @route
    async def _set_user_banned(self, request: web.Request) -> web.Response:
        user_id = int(request.match_info["user_id"])
        body = await request.json()
        return web.json_response(await self._service.set_user_banned(user_id, bool(body.get("banned"))))

    @route
    async def _set_user_vip(self, request: web.Request) -> web.Response:
        user_id = int(request.match_info["user_id"])
        body = await request.json()
        return web.json_response(await self._service.set_user_vip(user_id, body.get("vip_level")))

    @route
    async def _set_user_donation(self, request: web.Request) -> web.Response:
        user_id = int(request.match_info["user_id"])
        body = await request.json()
        return web.json_response(await self._service.add_user_donation(user_id, body.get("donation")))

    @route
    async def _set_user_permission(self, request: web.Request) -> web.Response:
        user_id = int(request.match_info["user_id"])
        body = await request.json()
        return web.json_response(await self._service.set_user_permission(user_id, str(body.get("permission", ""))))

    # ---- 挂单 ----

    @route
    async def _list_listings(self, request: web.Request) -> web.Response:
        q = request.query
        data = await self._service.list_listings(
            is_active=_opt_bool(q.get("is_active")),
            creater_id=_opt_int(q.get("creater_id")),
            trade_domain=q.get("trade_domain") or None,
            trade_type=q.get("trade_type") or None,
            trade_intent=q.get("trade_intent") or None,
            limit=_opt_int(q.get("limit"), 100),
            offset=_opt_int(q.get("offset"), 0),
        )
        return web.json_response({"data": data})

    @route
    async def _deactivate_listing(self, request: web.Request) -> web.Response:
        listing_id = int(request.match_info["listing_id"])
        return web.json_response(await self._service.deactivate_listing(listing_id))

    @route
    async def _reactivate_listing(self, request: web.Request) -> web.Response:
        listing_id = int(request.match_info["listing_id"])
        return web.json_response(await self._service.reactivate_listing(listing_id))

    # ---- 工单 ----

    @route
    async def _list_tickets(self, request: web.Request) -> web.Response:
        q = request.query
        data = await self._service.list_tickets(
            ticket_id=_opt_int(q.get("ticket_id")),
            is_active=_opt_bool(q.get("is_active")),
            dispute=_opt_bool(q.get("dispute")),
            limit=_opt_int(q.get("limit"), 100),
            offset=_opt_int(q.get("offset"), 0),
        )
        return web.json_response({"data": data})

    @route
    async def _get_ticket(self, request: web.Request) -> web.Response:
        ticket_id = int(request.match_info["ticket_id"])
        return web.json_response(await self._service.get_ticket(ticket_id))

    @route
    async def _export_ticket(self, request: web.Request) -> web.Response:
        """导出工单聊天记录为「静态网页 + 附件」的 zip 压缩包。

        打包过程会同步读取附件文件并压缩，为避免阻塞 Bot 事件循环，放到线程中执行。
        """
        ticket_id = int(request.match_info["ticket_id"])
        ticket = await self._service.get_ticket(ticket_id)
        filename, content = await asyncio.to_thread(
            build_ticket_chat_export, ticket, self._storage_root
        )
        return web.Response(
            body=content,
            content_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @route
    async def _set_ticket_dispute(self, request: web.Request) -> web.Response:
        ticket_id = int(request.match_info["ticket_id"])
        body = await request.json()
        return web.json_response(await self._service.set_ticket_dispute(ticket_id, bool(body.get("dispute"))))

    @route
    async def _close_ticket(self, request: web.Request) -> web.Response:
        ticket_id = int(request.match_info["ticket_id"])
        return web.json_response(await self._service.close_ticket(ticket_id))

    async def _get_attachment(self, request: web.Request) -> web.Response:
        """以只读方式提供工单聊天存档中的附件（图片/视频等）。

        鉴权允许通过请求头 ``X-Admin-Token`` 或查询参数 ``token`` 传入，后者用于
        ``<img>``/``<video>`` 等无法自定义请求头的场景。仅允许访问附件根目录内的文件，
        并校验解析后的绝对路径防止目录穿越。
        """
        token = request.headers.get("X-Admin-Token", "") or request.query.get("token", "")
        if self._token and token != self._token:
            return web.json_response({"error": "unauthorized"}, status=401)

        raw = request.query.get("path", "")
        if not raw:
            return web.json_response({"error": "missing path"}, status=400)

        try:
            target = Path(raw)
            if not target.is_absolute():
                target = self._storage_root / target
            target = target.resolve()
        except (OSError, ValueError):
            return web.json_response({"error": "invalid path"}, status=400)

        root = self._storage_root
        if target != root and root not in target.parents:
            return web.json_response({"error": "forbidden"}, status=403)
        if not target.is_file():
            return web.json_response({"error": "file not found"}, status=404)

        headers = {}
        if request.query.get("download") in ("1", "true", "yes", "on"):
            headers["Content-Disposition"] = f'attachment; filename="{target.name}"'
        return web.FileResponse(target, headers=headers)

    # ---- 业务信用统计 (user_trade_reviews) ----

    @route
    async def _list_reviews(self, request: web.Request) -> web.Response:
        q = request.query
        data = await self._service.list_reviews(
            user_id=_opt_int(q.get("user_id")),
            trade_domain=q.get("trade_domain") or None,
            trade_type=q.get("trade_type") or None,
            limit=_opt_int(q.get("limit"), 100),
            offset=_opt_int(q.get("offset"), 0),
        )
        return web.json_response({"data": data})
