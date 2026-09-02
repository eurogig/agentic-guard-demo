from __future__ import annotations


def test_agent_behavior_has_usable_defaults_on_a_fresh_install(admin_client):
    resp = admin_client.get("/api/admin/config/agent-behavior")
    assert resp.status_code == 200
    data = resp.json()

    assert data["system_prompt"]  # non-empty default, matches AppConfig.system_prompt's column default
    assert data["agent_max_iterations"] == 6
    assert data["agent_timeout_seconds"] == 45


def test_agent_behavior_round_trips_through_put_and_get(admin_client):
    resp = admin_client.put(
        "/api/admin/config/agent-behavior",
        json={"system_prompt": "You are a pirate.", "agent_max_iterations": 10, "agent_timeout_seconds": 90},
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "system_prompt": "You are a pirate.",
        "agent_max_iterations": 10,
        "agent_timeout_seconds": 90,
    }

    data = admin_client.get("/api/admin/config/agent-behavior").json()
    assert data["system_prompt"] == "You are a pirate."
    assert data["agent_max_iterations"] == 10
    assert data["agent_timeout_seconds"] == 90
