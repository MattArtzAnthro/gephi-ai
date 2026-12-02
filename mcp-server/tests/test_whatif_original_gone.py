"""gephi_whatif when the person's own workspace disappears while the copy is being measured.

The scratch copy is then the last copy of the graph. Deleting it would lose the person's data,
and leaving it under its plain name would let an edited graph pass for the real one. It is kept,
renamed to say what it is, and the result says so.
"""

from __future__ import annotations

from test_tools import RoutingClient, out_of

import gephi_mcp


class RenamingClient(RoutingClient):
    async def __call__(self, method, endpoint, params=None, json_data=None, timeout=None):
        if endpoint == "/workspace/rename":
            self.calls.append({"method": method, "endpoint": endpoint, "params": params,
                               "json": json_data})
            self.workspaces[json_data["index"]]["name"] = json_data["name"]
            return {"success": True}
        return await super().__call__(method, endpoint, params, json_data, timeout)


def _original_vanishes_during_the_edits(monkeypatch, client):
    profiles = [{"nodes": 10}, {"nodes": 9}]

    async def profile(include_slow=False):
        if len(profiles) == 1:  # after the edits: the original is closed meanwhile
            client.workspaces[:] = [w for w in client.workspaces if w["id"] != 1]
        return profiles.pop(0)

    monkeypatch.setattr(gephi_mcp, "_compute_profile", profile)


async def test_the_copy_is_kept_and_renamed_when_the_original_is_gone(monkeypatch):
    client = RenamingClient([{"id": 1, "name": "Field ties", "current": True}])
    monkeypatch.setattr(gephi_mcp.gephi, "request", client)
    _original_vanishes_during_the_edits(monkeypatch, client)

    out = await out_of(gephi_mcp.gephi_whatif, edits=[{"op": "remove_node", "id": "X"}])

    assert not any(c["endpoint"] == "/workspace/delete" for c in client.calls)
    assert len(client.workspaces) == 1
    kept = client.workspaces[0]
    assert kept["id"] != 1
    assert "what-if" in kept["name"] and "edited" in kept["name"] and "Field ties" in kept["name"]
    cleanup = out["cleanup"]
    assert cleanup["scratch_deleted"] is False
    assert cleanup["returned_to_workspace_id"] is None
    assert cleanup["scratch_kept"] == {"workspace_id": kept["id"], "name": kept["name"]}
    assert "original workspace" in cleanup["note"] and "edits" in cleanup["note"]
    # the measurement itself still comes back
    assert out["success"] is True and out["diff"]


async def test_a_copy_that_cannot_be_renamed_is_still_kept_and_reported(monkeypatch):
    client = RoutingClient([{"id": 1, "name": "Field ties", "current": True}])

    async def refuse_rename(method, endpoint, params=None, json_data=None, timeout=None):
        if endpoint == "/workspace/rename":
            return {"success": False, "error": "rename failed"}
        return await RoutingClient.__call__(client, method, endpoint, params, json_data, timeout)

    monkeypatch.setattr(gephi_mcp.gephi, "request", refuse_rename)
    _original_vanishes_during_the_edits(monkeypatch, client)

    out = await out_of(gephi_mcp.gephi_whatif, edits=[{"op": "remove_node", "id": "X"}])

    assert not any(c["endpoint"] == "/workspace/delete" for c in client.calls)
    assert len(client.workspaces) == 1
    cleanup = out["cleanup"]
    assert cleanup["scratch_deleted"] is False
    assert cleanup["scratch_kept"]["workspace_id"] == client.workspaces[0]["id"]
    assert "could not be renamed" in cleanup["note"]


async def test_the_copy_is_still_deleted_when_the_original_is_there(monkeypatch):
    client = RenamingClient([{"id": 1, "name": "Field ties", "current": True}])
    monkeypatch.setattr(gephi_mcp.gephi, "request", client)
    profiles = [{"nodes": 10}, {"nodes": 9}]

    async def profile(include_slow=False):
        return profiles.pop(0)

    monkeypatch.setattr(gephi_mcp, "_compute_profile", profile)

    out = await out_of(gephi_mcp.gephi_whatif, edits=[{"op": "remove_node", "id": "X"}])

    assert client.workspaces == [{"id": 1, "name": "Field ties", "current": True}]
    assert out["cleanup"] == {"scratch_deleted": True, "returned_to_workspace_id": 1}
    assert not any(c["endpoint"] == "/workspace/rename" for c in client.calls)
