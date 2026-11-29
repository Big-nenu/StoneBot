"""Tabla de decisiones de turn_route: qué familias de capacidades entran en cada turno."""
import asyncio
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from turn_route import RouteFacts, can_start_task, decide, discover_mcp

BASE = RouteFacts(
    ordinary_turn=True, source=None, workspace=False, cloud=False, mcp_pool=True, project_scoped=False,
    private_state=False, protected_resume=False, local_read=False, web_link=False, mentions_mcp=False,
    asks_memory=False, asks_external_tools=False, has_task=False, task_mentions_mcp=False, learn=False,
    attachment_context=False, save_markdown_target=False, discovery_setting=None)


class Verify:
    def __init__(self, result=True):
        self.result, self.calls = result, 0

    async def __call__(self):
        self.calls += 1
        return self.result


def route(verify=None, **changes):
    verify = verify or Verify()
    return replace(BASE, **changes), asyncio.run(decide(replace(BASE, **changes), verify)), verify


def test_plain_local_chat_offers_everything_directly():
    facts, current, verify = route()
    assert current.general_local and current.ordinary_local and verify.calls == 1
    assert not current.external_requested and not current.memory_requested and not current.can_select_source
    assert current.offer_local_files and can_start_task(facts, current, True) and discover_mcp(facts, current)
    assert not can_start_task(facts, current, False)


def test_verification_only_when_everything_else_allows_it():
    for changes in ({"cloud": True}, {"mcp_pool": False}, {"project_scoped": True}, {"private_state": True},
                    {"protected_resume": True}, {"source": "web"}, {"asks_memory": True}, {"mentions_mcp": True},
                    {"ordinary_turn": False}):
        _, current, verify = route(**changes)
        assert verify.calls == 0 and not current.general_local, changes


def test_unverified_ollama_falls_back_to_source_selection():
    _, current, verify = route(Verify(False))
    assert verify.calls == 1 and not current.general_local and current.can_select_source


def test_cloud_uses_source_selection_and_no_local_files():
    facts, current, _ = route(cloud=True)
    assert current.can_select_source and not current.offer_local_files and not discover_mcp(facts, current)


def test_web_link_narrows_to_web_tools():
    facts, current, _ = route(web_link=True)
    assert current.web_tools_only and current.ordinary_local and not current.general_local
    assert current.external_requested and not current.offer_local_files
    assert not can_start_task(facts, current, True) and not discover_mcp(facts, current)


def test_memory_request_leaves_the_general_catalog():
    facts, current, _ = route(asks_memory=True)
    assert current.memory_requested and not current.general_local and not current.external_requested
    assert not current.can_select_source and not discover_mcp(facts, current)


def test_workspace_never_routes_to_external_sources():
    facts, current, _ = route(workspace=True, asks_memory=True, asks_external_tools=True, source="web")
    assert not current.external_requested and not current.memory_requested and not current.can_select_source
    assert not discover_mcp(facts, current)


def test_named_mcp_source_is_external_and_can_start_a_task():
    facts, current, _ = route(mentions_mcp=True, asks_external_tools=True)
    assert current.external_requested and not current.general_local and not current.can_select_source
    assert can_start_task(facts, current, True)
    assert not can_start_task(facts, current.with_external(False), True)


def test_discovery_setting():
    facts, current, _ = route(discovery_setting="0")
    assert not discover_mcp(facts, current)
    facts, current, _ = route(Verify(False), discovery_setting="1")
    assert discover_mcp(facts, current)
    facts, current, _ = route(discovery_setting="1", source="web")
    assert not discover_mcp(facts, current)


def test_tasks_and_learning_are_external():
    for changes in ({"has_task": True, "ordinary_turn": False}, {"learn": True, "ordinary_turn": False},
                    {"save_markdown_target": True, "ordinary_turn": False}):
        _, current, _ = route(**changes)
        assert current.external_requested and not current.can_select_source, changes
    _, current, _ = route(has_task=True, ordinary_turn=False)
    assert current.offer_local_files
    _, current, _ = route(has_task=True, ordinary_turn=False, task_mentions_mcp=True)
    assert not current.offer_local_files


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for check in tests:
        check()
    print(f"PASS: {len(tests)} decisiones de enrutamiento.")
