"""Covers the password-change flow — added after a live-review question
("how do I change the admin password?") revealed there was no way to do
this from the running app at all."""

from __future__ import annotations


def test_change_password_requires_correct_current_password(admin_client):
    resp = admin_client.put(
        "/api/admin/auth/password",
        json={"current_password": "wrong-password", "new_password": "a-brand-new-passphrase"},
    )
    assert resp.status_code == 401


def test_change_password_rejects_too_short_new_password(admin_client):
    resp = admin_client.put(
        "/api/admin/auth/password",
        json={"current_password": "test-passphrase-123", "new_password": "short"},
    )
    assert resp.status_code == 422


def test_change_password_then_login_with_new_password(app_and_client, admin_client):
    _, client, _ = app_and_client

    resp = admin_client.put(
        "/api/admin/auth/password",
        json={"current_password": "test-passphrase-123", "new_password": "a-brand-new-passphrase"},
    )
    assert resp.status_code == 200

    # old password no longer works
    old_login = client.post("/api/admin/auth/login", json={"username": "admin", "password": "test-passphrase-123"})
    assert old_login.status_code == 401

    # new password works
    new_login = client.post(
        "/api/admin/auth/login", json={"username": "admin", "password": "a-brand-new-passphrase"}
    )
    assert new_login.status_code == 200
