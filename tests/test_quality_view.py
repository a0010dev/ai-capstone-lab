"""Model views preserve facts without duplicating calculations."""
from copy import deepcopy

from est_prog.capstone_reporting.quality import QualityBackend
from est_prog.capstone_reporting.quality_view import agent_view


def test_analysis_keeps_core_numbers_and_omits_unsolicited_programming_totals():
    raw = QualityBackend().analyze_quality(filters={"fitxes": [900014]})
    original = deepcopy(raw)
    view = agent_view("analyze_quality", raw)
    assert raw == original
    assert view["totals"]["removed_boards"] == raw["totals"]["removed_boards"] == 4
    assert "manufacturing_boards" not in view["totals"]
    assert view["production_total_available"] is False


def test_explicitly_requested_reference_and_comparison_are_preserved():
    raw = QualityBackend().analyze_quality(
        {"date_from": "2026-03-01", "date_to": "2026-03-31"},
        metrics=["manufacturing_boards", "removed_boards"],
        comparison_period={"date_from": "2026-02-01", "date_to": "2026-02-28"},
        breakdowns=["article"], top_n=1,
    )
    view = agent_view("analyze_quality", raw)
    assert view["totals"]["manufacturing_boards"] == raw["totals"]["manufacturing_boards"]
    assert view["comparison"]["delta"]["removed_boards"] == raw["comparison"]["delta"]["removed_boards"]
    assert view["breakdowns"]["article"]["remainder"]["current"]["removed_boards"] == raw["breakdowns"]["article"]["remainder"]["current"]["removed_boards"]


def test_undated_withdrawal_is_not_replaced_by_zero_temporal_totals():
    raw = QualityBackend().analyze_quality(filters={"fitxes": [900012]})
    view = agent_view("analyze_quality", raw)
    assert view["totals"]["removed_boards"] == 0
    assert view["coverage"]["unassigned_totals"]["removed_boards"] == 1
    assert view["coverage"]["date_semantics"]


def test_evidence_renames_reference_but_keeps_source_keys_and_quantities():
    backend = QualityBackend()
    r = backend.analyze_quality(filters={"fitxes": [900014]})
    raw = backend.get_quality_evidence(r["query_ref"])
    view = agent_view("get_quality_evidence", raw)
    for before, after in zip(raw["items"], view["items"], strict=True):
        if before["kind"] == "population":
            assert after["programming_reference_boards"] == before["manufacturing_boards"]
            assert "manufacturing_boards" not in after
        else:
            assert after == before


def test_catalog_projection_keeps_matches_and_counts_known_quality_gaps():
    raw = QualityBackend().search_defect_catalog(text="laminat")
    view = agent_view("search_defect_catalog", raw)
    assert view["items"] == raw["items"]
    assert view["total"] == raw["total"]
    assert view["quality"]["codes_without_section_mapping_count"] == 462
