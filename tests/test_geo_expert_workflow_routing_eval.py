from __future__ import annotations

import json
import os
import pytest
from pathlib import Path

from plugins.geo_expert.adapters.workflow_tools import route_workflow

def test_geo_expert_workflow_routing_eval() -> None:
    from plugins.geo_expert.adapters import rag_tools
    if not rag_tools.chroma_config()["configured"]:
        pytest.skip("Requires real ChromaDB but we are in local test with mocked ChromaDB")

    path = Path(__file__).resolve().parents[1] / "plugins" / "geo_expert" / "data" / "eval" / "workflow_routing_cases.jsonl"
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) >= 30
    passed = 0
    for item in lines:
        routed = route_workflow(item["query"], limit=5)
        assert routed["success"] is True, f"Failed for query: {item['query']} with {routed}"
        assert routed.get("selected_workflow_id") == item["expected_workflow_id"], f"Query: {item['query']} Result: {routed}"
        passed += 1
