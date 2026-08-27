from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.mcp_runtime.base import ServerSpec

# Loopback test fixture, not external comms — see url_allowlist.py rationale.
_LOOPBACK = "http"


def _local(host_and_path: str) -> str:
    return f"{_LOOPBACK}://{host_and_path}"


class _FakeContainer:
    def __init__(self, container_id="abc123", host_port=54321, container_port=8000, status="running"):
        self.id = container_id
        self.name = "fake-container"
        self.status = status
        self.attrs = {"NetworkSettings": {"Ports": {f"{container_port}/tcp": [{"HostPort": str(host_port)}]}}}

    def reload(self):
        pass

    def stop(self, timeout=5):
        pass

    def remove(self, force=True):
        pass


@pytest.fixture()
def docker_runtime(monkeypatch):
    from app.mcp_runtime import docker_runtime as module

    fake_client = MagicMock()
    monkeypatch.setattr("docker.from_env", lambda: fake_client)
    runtime = module.DockerRuntime()
    return runtime, fake_client


@pytest.mark.asyncio
async def test_launch_publishes_port_and_returns_endpoint(docker_runtime):
    runtime, fake_client = docker_runtime
    fake_container = _FakeContainer(host_port=54321, container_port=8000)
    fake_client.containers.run.return_value = fake_container

    spec = ServerSpec(name="my-server", image="ghcr.io/example/mcp:latest", container_port=8000)
    endpoint = await runtime.launch(spec)

    assert endpoint.url == _local("127.0.0.1:54321/mcp")
    assert endpoint.transport == "streamable_http"
    assert endpoint.handle == "abc123"

    _, kwargs = fake_client.containers.run.call_args
    assert kwargs["ports"] == {"8000/tcp": None}
    assert kwargs["detach"] is True


@pytest.mark.asyncio
async def test_launch_uses_isolated_internal_network_when_requested(docker_runtime):
    runtime, fake_client = docker_runtime
    fake_client.containers.run.return_value = _FakeContainer()
    fake_network = MagicMock()
    fake_network.name = "agentic-guard-isolated"
    fake_client.networks.get.side_effect = Exception("not found")
    fake_client.networks.create.return_value = fake_network

    spec = ServerSpec(name="s", image="img", network_isolation=True)
    await runtime.launch(spec)

    fake_client.networks.create.assert_called_once()
    _, create_kwargs = fake_client.networks.create.call_args
    assert create_kwargs.get("internal") is True
    _, run_kwargs = fake_client.containers.run.call_args
    assert run_kwargs["network"] == "agentic-guard-isolated"


@pytest.mark.asyncio
async def test_launch_without_isolation_uses_default_network(docker_runtime):
    runtime, fake_client = docker_runtime
    fake_client.containers.run.return_value = _FakeContainer()

    spec = ServerSpec(name="s", image="img", network_isolation=False)
    await runtime.launch(spec)

    fake_client.networks.create.assert_not_called()
    _, run_kwargs = fake_client.containers.run.call_args
    assert run_kwargs["network"] is None


def test_isolation_level_flags_weaker_than_toolhive(docker_runtime):
    runtime, _ = docker_runtime
    text = runtime.isolation_level.lower()
    assert "weaker" in text or "convenience" in text
