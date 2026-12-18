"""Run with python -m unittest -v test_migration. No live credentials."""
import os
import sys
import types
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import httpx

if os.getenv("ISOLATED_TRANSPORT_TEST") == "1":
    class Fake:
        def __init__(self, **kw): pass
        def tool(self, fn=None, **kw): return fn or (lambda f: f)
        def custom_route(self, *args, **kw): return lambda f: f
    sys.modules["fastmcp"] = types.SimpleNamespace(FastMCP=Fake)

with patch.dict(os.environ, {"MPSTATS_TOKEN": "fixture-api-token"}, clear=True):
    import server as s


def func(t):
    return getattr(t, "fn", t)


class Checks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.seen = []
        self.reply = httpx.Response(200, json={"data": [1]})
        def handler(req):
            self.seen.append(req)
            return self.reply
        constructor = httpx.AsyncClient
        def factory(**kw):
            kw.setdefault("transport", httpx.MockTransport(handler))
            return constructor(**kw)
        p = patch.object(s.httpx, "AsyncClient", side_effect=factory)
        p.start()
        self.addCleanup(p.stop)

    async def test_quota(self):
        for tool in (s.mpstats_account_limits, s.mpstats_api_limit):
            self.assertEqual(await func(tool)(), '{"data":[1]}')
            self.assertEqual(str(self.seen[-1].url), "https://mpstats.io/api/user/report_api_limit")
            self.assertEqual(self.seen[-1].headers["X-Mpstats-TOKEN"], "fixture-api-token")

    async def test_ozon(self):
        await func(s.mpstats_query)("analytics/v1/oz/category/items", "POST",
            [{"name":"path","value":"Пелёнки"},{"name":"fbs","value":0}],
            {"startRow":0,"endRow":10})
        req = self.seen[-1]
        self.assertEqual(req.method, "POST")
        self.assertEqual(req.url.host, "mpstats.io")
        self.assertEqual(req.url.params["path"], "Пелёнки")
        self.assertEqual(req.url.params["fbs"], "0")
        self.assertIn(b'"endRow"', req.content)

    async def test_claude(self):
        await func(s.mpstats_request)("category/items", method="POST", marketplace="oz")
        self.assertEqual(self.seen[-1].url.path, "/api/analytics/v1/oz/category/items")

    async def test_scope(self):
        for path in ["https://example.org/a", "../billing", "category/items?token=X", "category/%2e%2e"]:
            with self.assertRaises(ValueError):
                await func(s.mpstats_request)(path)
        with self.assertRaises(ValueError):
            await func(s.mpstats_request)("category/items", "DELETE")
        with self.assertRaises(ValueError):
            await func(s.mpstats_query)("analytics/v1/wb/category/list", "POST", body={"endRow":501})
        with self.assertRaises(ValueError):
            await func(s.mpstats_query)("analytics/v1/oz/category/list", query=[{"name":"Auth-Token","value":0}])
        self.assertFalse(self.seen)

    async def test_redirect(self):
        self.reply = httpx.Response(307, headers={"Location": "https://example.org/"})
        with self.assertRaisesRegex(RuntimeError, "redirect"):
            await func(s.mpstats_api_limit)()
        self.assertEqual(len(self.seen), 1)

    async def test_errors(self):
        for code in (401, 403, 429, 500):
            self.reply = httpx.Response(code, text=s.TOKEN)
            with self.assertRaises(RuntimeError) as err:
                await func(s.mpstats_account_limits)()
            self.assertNotIn(s.TOKEN, str(err.exception))
        self.reply = httpx.Response(200, text="<html>")
        with self.assertRaises(RuntimeError):
            await func(s.mpstats_account_limits)()

    def test_routes(self):
        for path in ("", "/mcp", "/s/test/mcp"):
            with self.assertRaises(RuntimeError):
                s.endpoint(None, path)
        path = "/s/" + "a" * 36 + "/mcp"
        self.assertEqual(s.endpoint(None, path), path)
        self.assertEqual(s.endpoint(object(), path), "/mcp")
        with patch.dict(os.environ, {"MCP_PUBLIC_ORIGIN":"https://example.org"}, clear=True):
            with self.assertRaises(RuntimeError):
                s.auth_config()

    @unittest.skipIf(os.getenv("ISOLATED_TRANSPORT_TEST") == "1", "requires FastMCP")
    async def test_sdk(self):
        from fastmcp import Client
        async with Client(s.mcp) as c:
            names = {t.name for t in await c.list_tools()}
            self.assertTrue({"mpstats_account_limits","mpstats_query","mpstats_api_limit","mpstats_category"} <= names)
            await c.call_tool("mpstats_account_limits", {})
            await c.call_tool("mpstats_query", {"path":"analytics/v1/oz/category/items",
                              "method":"POST", "query":[{"name":"fbs","value":0}]})
        self.assertEqual(len(self.seen), 2)

    @unittest.skipIf(os.getenv("ISOLATED_TRANSPORT_TEST") == "1", "requires FastMCP")
    async def test_auth(self):
        from fastmcp.server.auth.providers.github import GitHubProvider
        with patch.dict(os.environ, {"MCP_PUBLIC_ORIGIN":"https://example.org",
             "MCP_GITHUB_CLIENT_ID":"test-id", "MCP_GITHUB_CLIENT_SECRET":"a"*40,
             "MCP_GITHUB_USER_ID":"100"}, clear=True):
            provider = s.auth_config()
        for sub in ("100","101", None):
            with patch.object(GitHubProvider, "verify_token", return_value=SimpleNamespace(claims={"sub":sub})):
                verified = await provider.verify_token("test-only")
                self.assertEqual(verified is not None, sub == "100")

    def test_domain_only(self):
        from check_host import domains
        self.assertEqual(domains({"traefik.http.routers.app.rule":
            "Host(`mpstats.example.org`) && PathPrefix(`/private`)"}), ["mpstats.example.org"])

    @unittest.skipIf(os.getenv("ISOLATED_TRANSPORT_TEST") == "1", "requires FastMCP")
    async def test_anonymous_mcp_denied(self):
        with patch.dict(os.environ, {"MCP_PUBLIC_ORIGIN":"https://example.org",
             "MCP_GITHUB_CLIENT_ID":"test-id", "MCP_GITHUB_CLIENT_SECRET":"a"*40,
             "MCP_GITHUB_USER_ID":"100"}, clear=True):
            auth = s.auth_config()
            app = s.FastMCP("test", auth=auth).http_app(path=s.endpoint(auth, ""))
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="https://example.org") as client:
            response = await client.post("/mcp", json={"jsonrpc":"2.0", "id":1, "method":"tools/list"})
            self.assertEqual(response.status_code, 401)
