"""Local, same-origin web UI for a Horizon checkout."""

import argparse
import asyncio
from datetime import datetime, timedelta
import re
import socket
from pathlib import Path
import webbrowser

from aiohttp import web

from .jobs import Jobs
from .library import BEIJING, catalog, read_json, report_html, snapshot, stage_items
from ..processing.creator_history import Archive
from .settings import read_settings, update_settings

STATIC = Path(__file__).with_name("web")
JOBS = web.AppKey("jobs", Jobs)
CSP = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)


@web.middleware
async def local(request, handler):
    port = request.transport.get_extra_info("sockname")[1]
    host = request.headers.get("Host", "")
    origin = request.headers.get("Origin")
    if host not in (f"127.0.0.1:{port}", f"localhost:{port}") or (
        origin and origin != f"http://{host}"
    ):
        raise web.HTTPForbidden()
    if request.path.startswith("/api/") and request.headers.get("X-Horizon") != "1":
        raise web.HTTPForbidden()
    if request.method == "POST" and (
        not origin or request.content_type != "application/json"
    ):
        raise web.HTTPForbidden()
    try:
        response = await handler(request)
    except web.HTTPException:
        raise
    except (KeyError, TypeError, IndexError, ValueError, OSError) as exc:
        message = (
            str(exc)
            if type(exc) is ValueError
            and str(exc)
            and "\u4e00" <= str(exc)[0] <= "\u9fff"
            else "请检查输入和本地文件格式"
        )
        response = web.json_response({"error": message}, status=400)
    response.headers.update(
        {
            "Content-Security-Policy": CSP,
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        }
    )
    return response


def create_app(root: Path):
    from ..monitor.actions import quote
    from ..monitor.archive import overview
    from ..monitor.config import MonitorConfig

    app = web.Application(middlewares=[local], client_max_size=64 * 1024)
    jobs = app[JOBS] = Jobs(root)

    async def asset(request):
        return web.FileResponse(STATIC / request.match_info.get("name", "index.html"))

    async def state(request):
        result = snapshot(root, request.query.get("day", ""))
        return web.json_response(
            dict(**result, settings=read_settings(root), jobs=jobs.rows)
        )

    async def archive(request):
        query = request.query.get("q", "").strip()
        days = int(request.query.get("days", "90"))
        if not 1 <= len(query) <= 120 or not 1 <= days <= 365:
            raise ValueError("请填写搜索词和 1 到 365 天的检索范围")
        before = datetime.now(BEIJING).date() + timedelta(days=1)

        def lookup():
            return Archive(root / "data", before, days).search(query, 30)

        return web.json_response(await asyncio.to_thread(lookup))

    async def article(request):
        day = request.query.get("day", "")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            raise web.HTTPNotFound()
        path = root / "data/creator-daily" / f"{day}.articles.json"
        if path.is_symlink():
            raise web.HTTPNotFound()
        record = read_json(path).get(request.query.get("id", ""))
        if not isinstance(record, dict) or not isinstance(record.get("text"), str):
            raise web.HTTPNotFound()
        return web.json_response({"text": record["text"]})

    async def report(request):
        for path, entry in catalog(root):
            if request.query.get("id") == entry["id"]:
                return web.json_response(
                    dict(
                        html=report_html(path),
                        md=path.read_text(encoding="utf-8-sig"),
                        name=path.name,
                    )
                )
        raise web.HTTPNotFound()

    async def stage(request):
        return web.json_response(
            stage_items(root, request.query["run"], request.query["stage"])
        )

    async def history(request):
        return web.json_response(jobs.rows)

    async def monitor(request):
        q = request.query
        data = root / "data"
        options = MonitorConfig.load(data)
        if request.path == "/api/quote":
            return web.json_response(
                await asyncio.to_thread(
                    quote, data, q.get("day"), q.get("mode"), q.get("uid", ""), options
                )
            )
        return web.json_response(
            await asyncio.to_thread(
                overview,
                data,
                q.get("day"),
                int(q.get("days", "7")),
                options,
                q.get("platform", ""),
                q.get("q", "").strip(),
            )
        )

    async def action(request):
        payload = await request.json()
        if not isinstance(payload, dict):
            raise web.HTTPBadRequest()
        if request.path == "/api/run":
            return web.json_response(jobs.start(payload))
        if request.path == "/api/stop":
            jobs.stop_growth()
            return web.json_response({"ok": True})
        if jobs.busy:
            raise ValueError("任务运行中，完成后才能修改配置")
        update_settings(root, payload)
        return web.json_response({"ok": True})

    async def cleanup(app):
        await app[JOBS].close()

    app.on_cleanup.append(cleanup)
    app.router.add_get("/", asset)
    app.router.add_get(r"/{name:app\.js|style\.css|icons\.js|monitor\.js}", asset)
    app.router.add_get("/api/state", state)
    app.router.add_get("/api/history", archive)
    app.router.add_get("/api/article", article)
    app.router.add_get("/api/report", report)
    app.router.add_get("/api/stage", stage)
    app.router.add_get("/api/jobs", history)
    app.router.add_get("/api/monitor", monitor)
    app.router.add_get("/api/quote", monitor)
    app.router.add_post("/api/stop", action)
    app.router.add_post("/api/run", action)
    app.router.add_post("/api/settings", action)
    return app


def main():
    parser = argparse.ArgumentParser(description="Horizon 本地管理后台")
    parser.add_argument("--port", type=int, help="默认使用 18765，端口占用时由系统分配")
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    root = Path.cwd()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 18765 if args.port is None else args.port))
    except OSError:
        if args.port is not None:
            parser.error("指定的端口不可用，请更换 --port")
        sock.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
    app = create_app(root)

    async def launch(app):
        asyncio.get_running_loop().call_later(0.5, webbrowser.open, url)

    if args.open:
        app.on_startup.append(launch)
    print(f"Horizon 本地管理后台  {url}   按 Ctrl+C 停止服务", flush=True)
    web.run_app(app, sock=sock, access_log=None, print=None)
