"""Compact model-facing views of already-calculated tool facts; no arithmetic."""
from copy import deepcopy

CORE_METRICS = {"errors", "affected_occurrences", "repair_occurrences", "removed_boards", "recorded_te_boards", "defect_rate_pct", "rate", "positive_fitxa_counts"}


def _metrics(values, requested=()):
    keys = CORE_METRICS | set(requested)
    result = {k: deepcopy(v) for k, v in values.items() if k in keys}
    for key in ("shares_pct", "cumulative_quantities", "cumulative_shares_pct"):
        if key in values:
            result[key] = {k: v for k, v in values[key].items() if k in requested}
    return result


def agent_view(name, result):
    """Remove unused aggregates and label references without recalculating facts."""
    view = deepcopy(result)
    view.pop("snapshot_fingerprint", None)
    if name == "analyze_quality" and view.get("result_type") == "dataset_overview":
        return view
    if name == "search_defect_catalog":
        view["quality"] = {k + "_count": len(v) for k, v in view["quality"].items()}
        return view
    view["production_total_available"] = False
    view["metric_semantics"] = {
        "defect_rate_pct": "Affected occurrences per recorded TE passes; not unique boards or production.",
        "manufacturing_boards": "Programming reference only; actual manufactured/produced board counts are unavailable.",
        "affected_OF_count": "Use positive_fitxa_counts for the selected metric, not population size.",
    }
    if name == "analyze_quality":
        requested = view["query"]["metrics"]
        view["totals"] = _metrics(view["totals"], requested)
        view["coverage"]["unassigned_totals"] = _metrics(view["coverage"]["unassigned_totals"], requested)
        if view["coverage"]["fitxes_without_eligible_te"]:
            view["coverage"]["date_semantics"] = "OF without TV-O02/YZ has no assigned OF date. Its recorded withdrawals remain in unassigned_totals; zero temporal totals do not mean no withdrawal record."
        if "comparison" in view:
            view["comparison"]["baseline"] = _metrics(view["comparison"]["baseline"], requested)
            view["comparison"]["delta"] = {k: v for k, v in view["comparison"]["delta"].items() if k in set(requested) | CORE_METRICS}
        for group in view["breakdowns"].values():
            for row in group["items"]:
                for side in ("current", "baseline"):
                    if side in row:
                        row[side] = _metrics(row[side], requested)
                if "delta" in row:
                    row["delta"] = {k: v for k, v in row["delta"].items() if k in set(requested) | CORE_METRICS}
            for side in group["remainder"]:
                original = group["remainder"][side]
                group["remainder"][side] = _metrics(original, requested)
                group["remainder"][side]["global_rate_contribution_pct"] = original["global_rate_contribution_pct"]
    elif name == "get_quality_evidence":
        view["selected_totals"] = _metrics(view["selected_totals"])
        for row in view["items"]:
            if row["kind"] == "population":
                row["programming_reference_boards"] = row.pop("manufacturing_boards")
    return view
