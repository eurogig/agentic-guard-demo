"""Regression guard for the old app's critical flaw: zero authentication on
any admin route. This walks the ACTUAL registered FastAPI route table (not
a hand-maintained list) so a newly added admin endpoint that forgets the
auth dependency fails CI automatically.
"""

from __future__ import annotations

import re

from fastapi.routing import APIRoute

_PATH_PARAM_RE = re.compile(r"\{[^}]+\}")


def _concrete_path(path: str) -> str:
    """Substitute a dummy value for any {path_param} so the route actually
    matches (a 404 from an unfilled placeholder would mask a real
    auth-gating bug as a false pass)."""
    return _PATH_PARAM_RE.sub("1", path)


# Routes under /api/admin that are legitimately reachable without a session:
# - login must work while logged out (that's the point of it).
# - logout must work even with an expired/already-invalid session cookie —
#   the goal is "make sure the client no longer has a session," which
#   should never itself require a valid one.
UNAUTHENTICATED_ADMIN_ROUTES = {
    ("/api/admin/auth/login", "POST"),
    ("/api/admin/auth/logout", "POST"),
}


def _iter_api_routes(router_like):
    """Recursively walk an app/router's routes. Newer FastAPI wraps
    included sub-routers in an internal object exposing `.original_router`
    rather than flattening routes onto the parent — handle both shapes."""
    for route in getattr(router_like, "routes", []):
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            yield from _iter_api_routes(route.original_router)


def test_every_admin_route_requires_auth(app_and_client):
    app, client, _ = app_and_client

    admin_routes = [r for r in _iter_api_routes(app) if r.path.startswith("/api/admin")]
    assert len(admin_routes) >= 5, "sanity check: expected several admin routes to exist"

    checked = 0
    for route in admin_routes:
        for method in route.methods - {"HEAD", "OPTIONS"}:
            if (route.path, method) in UNAUTHENTICATED_ADMIN_ROUTES:
                continue
            resp = client.request(method, _concrete_path(route.path), json={})
            assert resp.status_code == 401, (
                f"{method} {route.path} did not require auth (got {resp.status_code}); "
                f"every admin route must depend on get_current_admin"
            )
            checked += 1

    assert checked > 0


def test_login_route_itself_does_not_require_auth(app_and_client):
    _, client, _ = app_and_client
    resp = client.post("/api/admin/auth/login", json={"username": "nobody", "password": "wrong"})
    # 401 here means "invalid credentials", not "not authenticated" — the
    # route itself must be reachable without a session cookie.
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid username or password"
