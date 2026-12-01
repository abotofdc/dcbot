"""临时验证脚本：确认附件服务逻辑能正确返回文件（可删除）。"""
import asyncio
from pathlib import Path

from aiohttp import web


class MiniPanel:
    def __init__(self, root: str) -> None:
        self._storage_root = Path(root).expanduser().resolve()
        self._token = "a7eb2f923dbc6c609a2944a10c33e40e"

    async def _get_attachment(self, request: web.Request) -> web.Response:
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


async def main() -> None:
    panel = MiniPanel("./file_storage")
    app = web.Application()
    app.router.add_get("/api/attachments", panel._get_attachment)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 8899)
    await site.start()
    print("ready on 8899", flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
