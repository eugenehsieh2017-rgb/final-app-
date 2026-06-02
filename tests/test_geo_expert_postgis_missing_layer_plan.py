from __future__ import annotations

from pathlib import Path
from scripts.plan_geo_expert_postgis_import import build_import_plan


def test_postgis_missing_layer_plan_reports_required_data_types(tmp_path: Path, monkeypatch) -> None:
    from scripts import plan_geo_expert_postgis_import
    monkeypatch.setattr(plan_geo_expert_postgis_import, "_public_relations", lambda: {"tables": [], "views": []})
    plan = build_import_plan(tmp_path)
    missing = {item["alias"]: item for item in plan["missing_aliases"]}
    assert "building_layer" in missing
    assert missing["building_layer"]["required_data_type"] == "building footprints"
    assert missing["building_layer"]["status"] == "source_missing"
    assert "acceptable_formats" in missing["building_layer"]
    assert "suggested_source_keywords" in missing["building_layer"]
    assert "example_target_table" in missing["building_layer"]
    assert "validation_query" in missing["building_layer"]
    assert missing["building_layer"]["where_to_get_hint"]
