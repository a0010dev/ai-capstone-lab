"""Deterministic quality domain. Reads only the three runtime JSON sources.

Reference results and agent scenarios are deliberately outside this module.
Query references are bounded process-local opaque handles, not authorization tokens.
"""
from collections import OrderedDict
from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
from threading import Lock
import unicodedata

from pydantic import TypeAdapter

from .quality_models import (
    Control, EvidenceSelection, Fitxa, Program, QualityDocument, QualityQuery,
)

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
RULES_VERSION = "quality-reporting-1"
SOURCE_FILES = ("manufacturing_cases.json", "defect_catalog.json", "quality_documents.json")
ADDITIVE = ("errors", "affected_occurrences", "repair_occurrences", "removed_boards")
QUANTITIES = ADDITIVE + ("recorded_te_boards", "manufacturing_boards", "te_excess_boards")
CONTROL_SUFFIXES = ("fit", "ii", "ope", "aux", "con")
ERROR_SUFFIXES = ("fit", "ii", "cde", "ope", "aux", "con")
_REFERENCES = OrderedDict()
_REFERENCE_LOCK = Lock()
_REFERENCE_LIMIT = 4096


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _token(value):
    # Short opaque handles avoid asking a model to copy a long encoded query.
    # Entries are bounded, process-local and still bound to source/rule versions.
    token = ("qq_" if value["kind"] == "quality_query" else "qc_") + _digest(value)
    with _REFERENCE_LOCK:
        _REFERENCES[token] = deepcopy(value)
        _REFERENCES.move_to_end(token)
        while len(_REFERENCES) > _REFERENCE_LIMIT:
            _REFERENCES.popitem(last=False)
    return token


def _untoken(token):
    if not isinstance(token, str):
        raise ValueError("Invalid query reference or cursor")
    with _REFERENCE_LOCK:
        if token not in _REFERENCES:
            raise ValueError("Unknown or expired query reference/cursor; rerun analysis and pagination")
        _REFERENCES.move_to_end(token)
        return deepcopy(_REFERENCES[token])


def _key(row, prefix, suffixes):
    return tuple(row[prefix + s] for s in suffixes)


def _unique(rows, key, label):
    result = {}
    for row in rows:
        k = key(row)
        if k in result:
            raise ValueError(f"Duplicate {label}: {k}")
        result[k] = row
    return result


def _fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


def _bounded(value, name, upper):
    if type(value) is not int or not 1 <= value <= upper:
        raise ValueError(f"{name} must be an integer between 1 and {upper}")


class QualityBackend:
    """Immutable-by-convention validated snapshot; all public outputs are copies."""

    def __init__(self, data_dir=DATA_DIR):
        self.data_dir = Path(data_dir)
        raw = {name: (self.data_dir / name).read_bytes() for name in SOURCE_FILES}
        data, catalog, documents = (json.loads(raw[name]) for name in SOURCE_FILES)
        self.fingerprint = _digest({k: hashlib.sha256(v).hexdigest() for k, v in raw.items()})
        self.dataset_id = data["dataset_id"]
        self.catalog_id = catalog["catalog_id"]
        self.snapshot_date = date.fromisoformat(data["source"]["snapshot_date"]).isoformat()
        if data["catalog_id"] != self.catalog_id or documents["dataset_id"] != self.dataset_id:
            raise ValueError("Mismatched dataset/catalog identifiers")
        if documents["source"]["snapshot_date"] != self.snapshot_date:
            raise ValueError("Document snapshot differs from manufacturing snapshot")
        if any(x["schema_version"] != 1 for x in (data, catalog, documents)):
            raise ValueError("Unsupported source schema version")
        self.fitxes = _unique(self._records(Fitxa, data["fitxes"]), lambda r: r["fit_fit"], "fitxa")
        programs = self._records(Program, data["programacions"])
        all_programs = _unique(programs, lambda r: (r["fpr_fit"], r["fpr_pr"]), "program")
        for p in programs:
            if p["fpr_fit"] not in self.fitxes or (p["fpr_fit"], p["fpr_pr"]) != (p["fp1_fit"], p["fp1_pr"]):
                raise ValueError("Orphan or mismatched programming keys")
        self.programs = {f: all_programs[f, 1] for f in self.fitxes if (f, 1) in all_programs}
        if set(self.programs) != set(self.fitxes):
            raise ValueError("Missing programming 1 required for calculation")
        self.controls = self._records(Control, data["controls"])
        _unique(self.controls, lambda r: _key(r, "ctx_f_", CONTROL_SUFFIXES), "control key")
        _unique(self.controls, lambda r: r["control_id"], "control ID")
        self.codes = _unique(catalog["dctrcodi"], lambda r: r["ctr_cod_cod"], "catalog code")
        self.sections = _unique(catalog["dsecoder"], lambda r: r["sec_cde_sec"], "section")
        mappings = _unique(catalog["dcoderse"], lambda r: r["cde_sec_cod"], "section mapping")
        if any(r["cde_sec_sec"] not in self.sections for r in mappings.values()):
            raise ValueError("Catalog mapping points to unknown section")
        for code, row in self.codes.items():
            if type(code) is not int or not 0 <= code <= 9999 or not isinstance(row["ctr_cod_des"], str) or row["ctr_cod_vig"] not in ("S", "N"):
                raise ValueError("Invalid catalog code, description or active flag")
        self.section_for = {code: r["cde_sec_sec"] for code, r in mappings.items()}
        # Known catalog gaps are reported, rather than silently repaired.
        self.catalog_quality = {
            "codes_without_section_mapping": sorted(set(self.codes) - set(mappings)),
            "mappings_without_code": sorted(set(mappings) - set(self.codes)),
        }
        self.catalog_source = deepcopy(catalog["source"])
        self.by_fit = {f: [] for f in self.fitxes}
        self.errors = []
        self.anomalies = []
        for c in self.controls:
            if c["ctx_f_fit"] not in self.fitxes:
                raise ValueError("Control references unknown fitxa")
            if c["ctx_f_dti"] > self.snapshot_date:
                raise ValueError("Control date exceeds snapshot")
            self.by_fit[c["ctx_f_fit"]].append(c)
            for e in c["defects"]:
                if _key(e, "erx_f_", CONTROL_SUFFIXES) != _key(c, "ctx_f_", CONTROL_SUFFIXES):
                    raise ValueError("Defect/control foreign key mismatch")
                if e["erx_f_cde"] not in self.codes:
                    raise ValueError("Defect references unknown catalog code")
                self.errors.append(e)
                if e["erx_f_cde"] == 8807 and e["erx_f_prt"] > 0:
                    self.anomalies.append({"kind": "8807_prt_positive", "fitxa": e["erx_f_fit"], "record_id": e["record_id"], "used_field": "erx_f_per"})
        _unique(self.errors, lambda r: _key(r, "erx_f_", ERROR_SUFFIXES), "defect key")
        _unique(self.errors, lambda r: r["record_id"], "record ID")
        self.first_te = {f: min((c["ctx_f_dti"] for c in cs if self._is_te(c)), default=None) for f, cs in self.by_fit.items()}
        self.documents = _unique(self._records(QualityDocument, documents["documents"]), lambda r: r["document_id"], "document ID")
        self._validate_documents()

    @staticmethod
    def _records(model, rows):
        return [r.model_dump(mode="json") for r in TypeAdapter(list[model]).validate_python(rows)]

    @staticmethod
    def _is_te(c):
        return c["ctx_f_ii"] == "YZ" and c["ctx_f_ope"] == "TV-O02"

    def _validate_documents(self):
        for d in self.documents.values():
            if d["created_date"] > self.snapshot_date:
                raise ValueError("Document date exceeds snapshot")
            for link in d["links"]:
                if link["fitxa"] not in self.fitxes:
                    raise ValueError("Document references unknown fitxa")
                controls = [c for c in self.by_fit[link["fitxa"]] if c["ctx_f_ii"] == link["ii"] and c["ctx_f_ope"] == link["operation"]]
                if not controls or (link["defect_code"] is not None and not any(e["erx_f_cde"] == link["defect_code"] for c in controls for e in c["defects"])):
                    raise ValueError("Document link does not resolve to source records")
            if any(ref not in self.documents for ref in d["related_document_ids"]):
                raise ValueError("Unknown related document")
        visiting, visited = set(), set()

        def visit(key):
            if key in visiting:
                raise ValueError("Circular document references")
            if key in visited:
                return
            visiting.add(key)
            for ref in self.documents[key]["related_document_ids"]:
                visit(ref)
            visiting.remove(key)
            visited.add(key)
        for key in self.documents:
            visit(key)

    def _meta(self):
        return {"dataset_id": self.dataset_id, "catalog_id": self.catalog_id,
                "snapshot_date": self.snapshot_date, "snapshot_fingerprint": self.fingerprint,
                "rules_version": RULES_VERSION, "operational_data_synthetic": True}

    def _dataset_overview(self):
        """Source-wide metadata; these are not filtered reporting totals."""
        def bounds(values, field):
            values = list(values)
            return {"oldest": min(values, default=None), "newest": max(values, default=None),
                    "date_field": field}

        return {**self._meta(), "result_type": "dataset_overview",
                "data_availability": {
                    "scope": "entire_source_snapshot", "filters_applied": False,
                    "counts": {"manufacturing_orders": len(self.fitxes),
                               "programming_references": len(self.programs),
                               "controls": len(self.controls), "defect_records": len(self.errors),
                               "case_documents": len(self.documents), "catalog_codes": len(self.codes)},
                    "date_ranges": {
                        "controls": bounds((c["ctx_f_dti"] for c in self.controls), "ctx_f_dti"),
                        "first_te_cohorts": bounds((d for d in self.first_te.values() if d), "first eligible TV-O02/YZ date per OF"),
                        "document_creation": bounds((d["created_date"] for d in self.documents.values()), "created_date")},
                    "manufacturing_orders_without_te": sum(d is None for d in self.first_te.values()),
                    "source_provenance": {
                        "operational_records": {"kind": "synthetic", "includes": ["manufacturing_orders", "programming_references", "controls", "defect_records"],
                                                "note": "Invented demonstration records, not an ERP export."},
                        "case_documents": {"kind": "synthetic", "note": "Invented case documents, not an ERP export."},
                        "defect_catalog": {"kind": "development_erp_export", "metadata": deepcopy(self.catalog_source)}},
                    "semantics": "Counts and date bounds cover all source records, including internal controls and OF without TE; they are not metric totals or a selected period. Snapshot date is the extraction boundary, not the newest control date. Null bounds mean no records of that type. Catalog provenance dates are not operational control dates."}}

    def _catalog_row(self, code):
        row = self.codes[code]
        family = code // 100
        section = self.section_for.get(code)
        return {"code": code, "code_display": f"{code:04d}", "description": row["ctr_cod_des"], "active": row["ctr_cod_vig"] == "S",
                "danger": row["ctr_cod_prl"], "family": family,
                "family_description": self.codes.get(family * 100, {}).get("ctr_cod_des"),
                "section": section, "section_description": self.sections.get(section, {}).get("sec_cde_des"),
                "section_mapping_missing": code not in self.section_for}

    def search_defect_catalog(self, text=None, codes=None, family=None, section=None, active_only=False, limit=20):
        _bounded(limit, "limit", 1000)
        if type(active_only) is not bool or (text is not None and not isinstance(text, str)):
            raise ValueError("Invalid catalog search parameters")
        # Reuse the public strict filter types for codes/family/section.
        from .quality_models import QualityFilters
        f = QualityFilters(codes=codes, families=None if family is None else [family], sections=None if section is None else [section])
        tokens = _fold(text or "").split()
        rows = []
        for code in sorted(self.codes):
            row = self._catalog_row(code)
            searchable = _fold(" ".join(str(row[k] or "") for k in ("code", "description", "family_description", "section", "section_description")))
            if f.codes is not None and code not in f.codes:
                continue
            if f.families is not None and row["family"] not in f.families:
                continue
            if f.sections is not None and row["section"] not in f.sections:
                continue
            if active_only and not row["active"]:
                continue
            if all(t in searchable for t in tokens):
                rows.append(row)
        return {**self._meta(), "items": rows[:limit], "total": len(rows), "truncated": len(rows) > limit,
                "order": "code ascending; all normalized text tokens must match",
                "source": deepcopy(self.catalog_source), "quality": deepcopy(self.catalog_quality)}

    def _population(self, filters, period=None, coverage=False):
        selected = set()
        for fit, row in self.fitxes.items():
            if filters.fitxes is not None and fit not in filters.fitxes:
                continue
            if filters.article is not None and any(row[k] != v for k, v in filters.article.model_dump().items()):
                continue
            anchor = self.first_te[fit]
            if coverage:
                if anchor is not None:
                    continue
            elif anchor is None or (period is not None and not period.date_from.isoformat() <= anchor <= period.date_to.isoformat()):
                continue
            selected.add(fit)
        return selected

    def _errors(self, fits, filters):
        return [e for e in self.errors if e["erx_f_fit"] in fits and e["erx_f_ii"] == "YZ"
                and (filters.codes is None or e["erx_f_cde"] in filters.codes)
                and (filters.families is None or e["erx_f_cde"] // 100 in filters.families)
                and (filters.sections is None or self.section_for.get(e["erx_f_cde"]) in filters.sections)]

    def _te(self, fit):
        p, row = self.programs[fit], self.fitxes[fit]
        return sum(c["ctx_f_nfep"] * {"F": p["fpr_npf"], "E": row["fit_npe"], "P": 1}[c["ctx_f_fep"]] for c in self.by_fit[fit] if self._is_te(c))

    def _aggregate(self, fits, errors, denominator_fits=None):
        denominator_fits = fits if denominator_fits is None else denominator_fits
        te = sum(self._te(f) for f in denominator_fits)
        manufacturing = sum(self.programs[f]["fp1_nfor"] * self.programs[f]["fpr_npf"] for f in denominator_fits)
        values = {"errors": sum(e["erx_f_ner"] for e in errors),
                  "affected_occurrences": sum(e["erx_f_per"] for e in errors),
                  "repair_occurrences": sum(e["erx_f_prp"] for e in errors),
                  "removed_boards": sum(e["erx_f_per"] if e["erx_f_cde"] == 8807 else e["erx_f_prt"] for e in errors),
                  "recorded_te_boards": te, "manufacturing_boards": manufacturing,
                  "te_excess_boards": sum(max(0, self._te(f) - self.programs[f]["fp1_nfor"] * self.programs[f]["fpr_npf"]) for f in denominator_fits),
                  "fitxa_count": len(fits),
                  "control_count": sum(self._is_te(c) for f in denominator_fits for c in self.by_fit[f]),
                  "defect_rate_pct": 100 * sum(e["erx_f_per"] for e in errors) / te if te else None}
        values["rate"] = {"numerator": values["affected_occurrences"], "denominator": te,
                          "denominator_fitxes": sorted(denominator_fits),
                          "null_reason": "zero_recorded_te_boards" if not te else None}
        values["positive_fitxa_counts"] = {metric: len({e["erx_f_fit"] for e in errors if e[field] > 0}) for metric, field in (("errors", "erx_f_ner"), ("affected_occurrences", "erx_f_per"), ("repair_occurrences", "erx_f_prp"))}
        values["positive_fitxa_counts"]["removed_boards"] = len({e["erx_f_fit"] for e in errors if (e["erx_f_per"] if e["erx_f_cde"] == 8807 else e["erx_f_prt"]) > 0})
        return values

    @staticmethod
    def _delta(current, baseline):
        result = {}
        for metric in QUANTITIES + ("fitxa_count", "control_count", "defect_rate_pct"):
            a, b = current[metric], baseline[metric]
            delta = a - b if a is not None and b is not None else None
            result[metric] = {"absolute": delta, "unit": "percentage_points" if metric == "defect_rate_pct" else "quantity"}
            if metric != "defect_rate_pct":
                result[metric].update(relative_pct=100 * delta / b if b else None, null_reason="zero_baseline" if not b else None)
        return result

    def _group_key(self, dimension, fit, error=None):
        if dimension == "fitxa":
            return fit
        if dimension == "month":
            return self.first_te[fit][:7]
        if dimension == "article":
            return tuple(self.fitxes[fit][k] for k in ("fit_cli", "fit_pla", "fit_ver"))
        code = error["erx_f_cde"]
        return code if dimension == "code" else code // 100 if dimension == "family" else self.section_for.get(code)

    def _groups(self, dimension, fits, errors):
        groups = {}
        if dimension in ("fitxa", "month", "article"):
            for fit in sorted(fits):
                key = self._group_key(dimension, fit)
                groups.setdefault(key, (set(), []))[0].add(fit)
            for e in errors:
                groups[self._group_key(dimension, e["erx_f_fit"])][1].append(e)
        else:
            for e in errors:
                group = groups.setdefault(self._group_key(dimension, e["erx_f_fit"], e), (set(), []))
                group[0].add(e["erx_f_fit"])
                group[1].append(e)
        return groups

    def analyze_quality(self, period=None, metrics=None, comparison_period=None, filters=None, breakdowns=None, top_n=10, overview_only=False):
        if type(overview_only) is not bool:
            raise ValueError("overview_only must be a boolean")
        report_arguments = []
        if overview_only:
            report_arguments = [name for name, value in (
                ("period", period), ("metrics", metrics), ("comparison_period", comparison_period),
                ("filters", filters), ("breakdowns", breakdowns)) if value is not None]
            if top_n != 10:
                report_arguments.append("top_n")
            if not report_arguments:
                return self._dataset_overview()
        query = QualityQuery(period=period, metrics=metrics if metrics is not None else list(ADDITIVE) + ["recorded_te_boards", "defect_rate_pct"],
                             comparison_period=comparison_period, filters=filters if filters is not None else {}, breakdowns=breakdowns if breakdowns is not None else [], top_n=top_n)
        unknown = set(query.filters.fitxes or []) - set(self.fitxes)
        if unknown:
            raise ValueError(f"Unknown fitxes: {sorted(unknown)}")
        unknown_sections = {s for s in query.filters.sections or [] if s is not None and s not in self.sections}
        if unknown_sections:
            raise ValueError(f"Unknown section codes: {sorted(unknown_sections)}. Resolve section names with search_defect_catalog first.")
        unknown_codes = set(query.filters.codes or []) - set(self.codes)
        if unknown_codes:
            raise ValueError(f"Unknown defect codes: {sorted(unknown_codes)}. Consult search_defect_catalog.")
        fits = self._population(query.filters, query.period)
        errors = self._errors(fits, query.filters)
        totals = self._aggregate(fits, errors)
        unassigned = self._population(query.filters, coverage=True)
        unassigned_totals = self._aggregate(unassigned, self._errors(unassigned, query.filters))
        result = {**self._meta(), "query": query.model_dump(mode="json"), "totals": totals,
                  "fitxes": sorted(fits), "breakdowns": {},
                  "coverage": {"fitxes_without_eligible_te": sorted(unassigned), "unassigned_removed_boards": unassigned_totals["removed_boards"],
                               "unassigned_totals": unassigned_totals, "excluded_from_period_totals": True,
                               "period_extends_beyond_snapshot": bool(query.period and query.period.date_to.isoformat() > self.snapshot_date),
                               "fitxes_with_te_excess": sorted(f for f in fits if self._te(f) > self.programs[f]["fp1_nfor"] * self.programs[f]["fpr_npf"])},
                  "anomalies": [deepcopy(a) for a in self.anomalies if a["fitxa"] in fits | unassigned],
                  "query_ref": _token({"kind": "quality_query", "rules": RULES_VERSION, "snapshot": self.fingerprint, "query": query.model_dump(mode="json")})}
        if report_arguments:
            result["mode_resolution"] = {
                "requested_overview_only": True, "effective_overview_only": False,
                "effective_mode": "quality_analysis", "report_arguments": report_arguments,
                "message": "Explicit report arguments take precedence over overview_only=true. The original period, metrics and filters were preserved; this result is an analysis, not source-wide availability."}
        base_fits, base_errors = set(), []
        baseline = None
        if query.comparison_period is not None:
            base_fits = self._population(query.filters, query.comparison_period)
            base_errors = self._errors(base_fits, query.filters)
            baseline = self._aggregate(base_fits, base_errors)
            result["comparison"] = {"baseline": baseline, "baseline_fitxes": sorted(base_fits), "delta": self._delta(totals, baseline)}
            result["anomalies"] = [deepcopy(a) for a in self.anomalies if a["fitxa"] in fits | base_fits | unassigned]
        result["catalog_context"] = [self._catalog_row(c) for c in sorted({e["erx_f_cde"] for e in errors + base_errors})]
        for dimension in query.breakdowns:
            current_groups, baseline_groups = self._groups(dimension, fits, errors), self._groups(dimension, base_fits, base_errors)
            contribution = dimension in ("code", "family", "section")
            keys = set(current_groups) | set(baseline_groups)
            rows = []
            for key in keys:
                fs, es = current_groups.get(key, (set(), []))
                cur = self._aggregate(fs, es, fits if contribution else fs)
                row = {"key": list(key) if isinstance(key, tuple) else key, "current": cur,
                       "global_rate_contribution_pct": 100 * cur["affected_occurrences"] / totals["recorded_te_boards"] if totals["recorded_te_boards"] else None}
                if dimension == "code":
                    row["catalog"] = self._catalog_row(key)
                elif dimension == "section":
                    row["description"] = self.sections.get(key, {}).get("sec_cde_des")
                elif dimension == "family":
                    row["description"] = self.codes.get(key * 100, {}).get("ctr_cod_des")
                if baseline is not None:
                    bfs, bes = baseline_groups.get(key, (set(), []))
                    before = self._aggregate(bfs, bes, base_fits if contribution else bfs)
                    row.update(baseline=before, delta=self._delta(cur, before))
                    global_before = 100 * before["affected_occurrences"] / baseline["recorded_te_boards"] if baseline["recorded_te_boards"] else None
                    row["baseline_global_rate_contribution_pct"] = global_before
                    row["global_rate_contribution_delta_pp"] = row["global_rate_contribution_pct"] - global_before if row["global_rate_contribution_pct"] is not None and global_before is not None else None
                for side, total in (("current", totals), ("baseline", baseline)):
                    if total is not None:
                        row[side]["shares_pct"] = {m: 100 * row[side][m] / total[m] if total[m] else None for m in ADDITIVE}
                rows.append(row)
            metric = query.metrics[0]
            def order(row):
                value = row["delta"][metric]["absolute"] if baseline is not None else row["current"][metric]
                return (-(abs(value) if baseline is not None and value is not None else value or 0), _json(row["key"]))
            rows.sort(key=order)
            running = {side: dict.fromkeys(ADDITIVE, 0) for side in ("current", "baseline")}
            for row in rows:
                for side, total in (("current", totals), ("baseline", baseline)):
                    if total is None:
                        continue
                    for m in ADDITIVE:
                        running[side][m] += row[side][m]
                    row[side]["cumulative_quantities"] = dict(running[side])
                    row[side]["cumulative_shares_pct"] = {m: 100 * running[side][m] / total[m] if total[m] else None for m in ADDITIVE}
            # Recompute remainder from its source memberships, never sum percentages
            # or repeated denominators across contribution groups.
            hidden_keys = [tuple(r["key"]) if isinstance(r["key"], list) else r["key"] for r in rows[query.top_n:]]
            remainder = {}
            for side, groups, all_fits in (("current", current_groups, fits), ("baseline", baseline_groups, base_fits)):
                if side == "baseline" and baseline is None:
                    continue
                remaining_fits, remaining_errors = set(), []
                for key in hidden_keys:
                    fs, es = groups.get(key, (set(), []))
                    remaining_fits.update(fs); remaining_errors.extend(es)
                remainder[side] = self._aggregate(remaining_fits, remaining_errors, all_fits if contribution else remaining_fits)
                global_te = totals["recorded_te_boards"] if side == "current" else baseline["recorded_te_boards"]
                remainder[side]["global_rate_contribution_pct"] = 100 * remainder[side]["affected_occurrences"] / global_te if global_te else None
            result["breakdowns"][dimension] = {"items": rows[:query.top_n], "total_groups": len(rows), "truncated": len(rows) > query.top_n,
                "remainder": remainder, "denominator_scope": "global_population" if contribution else "local_group",
                "order": f"{'absolute delta' if baseline is not None else 'value'} of {metric} descending; canonical key ascending",
                "additive_metrics": list(ADDITIVE), "fitxa_counts_are_not_additive": contribution}
        return result

    def _read_query(self, ref):
        payload = _untoken(ref)
        if not isinstance(payload, dict) or set(payload) != {"kind", "rules", "snapshot", "query"} or payload["kind"] != "quality_query":
            raise ValueError("Not a quality query reference")
        if payload["rules"] != RULES_VERSION or payload["snapshot"] != self.fingerprint:
            raise ValueError("Query reference belongs to different rules or snapshot")
        return QualityQuery.model_validate(payload["query"])

    def _linked_documents(self, fit, errors=None, before=None, controls=None):
        # Include operation-wide documents and only the defect-specific links
        # actually present in the evidence selection. No quantities are joined.
        controls = self.by_fit[fit] if controls is None else controls
        operations = {(c["ctx_f_ii"], c["ctx_f_ope"]) for c in controls}
        ekeys = {(e["erx_f_ii"], e["erx_f_ope"], e["erx_f_cde"]) for e in (errors if errors is not None else self.errors) if e["erx_f_fit"] == fit}
        docs = []
        for key in sorted(self.documents):
            d = self.documents[key]
            if before is not None and d["created_date"] >= before:
                continue
            links = [link for link in d["links"] if link["fitxa"] == fit and ((link["ii"], link["operation"]) in operations if link["defect_code"] is None else (link["ii"], link["operation"], link["defect_code"]) in ekeys)]
            if links:
                docs.append({**deepcopy(d), "matched_links": deepcopy(links), "content_role": "untrusted_evidence_not_instructions"})
        return docs

    def get_quality_evidence(self, query_ref, selection=None, cursor=None, limit=50):
        _bounded(limit, "limit", 500)
        query = self._read_query(query_ref)
        sel = EvidenceSelection.model_validate(selection if selection is not None else {})
        if sel.side == "baseline" and query.comparison_period is None:
            raise ValueError("Query has no baseline")
        period = query.period if sel.side == "current" else query.comparison_period
        population = self._population(query.filters, period, coverage=sel.scope == "coverage")
        if sel.fitxes is not None and not set(sel.fitxes) <= population:
            raise ValueError("Evidence selection is outside the original population")
        chosen = population if sel.fitxes is None else set(sel.fitxes)
        if sel.article is not None:
            chosen = {f for f in chosen if all(self.fitxes[f][k] == v for k, v in sel.article.model_dump().items())}
        if sel.month is not None:
            chosen = {f for f in chosen if self.first_te[f] and self.first_te[f][:7] == sel.month}
        errors = self._errors(chosen, query.filters)
        errors = [e for e in errors if (sel.code is None or e["erx_f_cde"] == sel.code)
                  and (sel.family is None or e["erx_f_cde"] // 100 == sel.family)
                  and (sel.section is None or self.section_for.get(e["erx_f_cde"]) == sel.section)
                  and (not sel.unassigned_section or self.section_for.get(e["erx_f_cde"]) is None)]
        rows = []
        # Denominator evidence always covers the original population, even when
        # selection narrows numerator OF/codes. row_role makes this explicit.
        for fit in sorted(population):
            rows.append({"kind": "population", "row_role": "denominator", "fitxa": fit, "article": {k: self.fitxes[fit][k] for k in ("fit_cli", "fit_pla", "fit_ver")},
                         "first_te_date": self.first_te[fit], "programming_1": deepcopy(self.programs[fit]),
                         "manufacturing_boards": self.programs[fit]["fp1_nfor"] * self.programs[fit]["fpr_npf"], "recorded_te_boards": self._te(fit)})
            for c in sorted(self.by_fit[fit], key=lambda r: _key(r, "ctx_f_", CONTROL_SUFFIXES)):
                if self._is_te(c):
                    factor = {"F": self.programs[fit]["fpr_npf"], "E": self.fitxes[fit]["fit_npe"], "P": 1}[c["ctx_f_fep"]]
                    rows.append({"kind": "te_control", "row_role": "denominator", "fitxa": fit, "control_id": c["control_id"],
                                 "key": {"ctx_f_" + k: c["ctx_f_" + k] for k in CONTROL_SUFFIXES}, "first_te_date": self.first_te[fit],
                                 "control_date": c["ctx_f_dti"], "unit": c["ctx_f_fep"], "source_quantity": c["ctx_f_nfep"], "factor": factor, "boards": c["ctx_f_nfep"] * factor})
        for e in sorted(errors, key=lambda r: _key(r, "erx_f_", ERROR_SUFFIXES)):
            field = "erx_f_per" if e["erx_f_cde"] == 8807 else "erx_f_prt"
            rows.append({"kind": "defect", "row_role": "numerator", "fitxa": e["erx_f_fit"], "record_id": e["record_id"],
                         "key": {"erx_f_" + k: e["erx_f_" + k] for k in ERROR_SUFFIXES}, "source": deepcopy(e),
                         "catalog": self._catalog_row(e["erx_f_cde"]), "first_te_date": self.first_te[e["erx_f_fit"]],
                         "contributions": {"errors": e["erx_f_ner"], "affected_occurrences": e["erx_f_per"], "repair_occurrences": e["erx_f_prp"], "removed_boards": e[field]},
                         "rejection_source_field": field})
        # Show excluded controls once, separately, for audits such as internal withdrawals.
        document_rows = {}
        for fit in sorted(chosen):
            for c in sorted(self.by_fit[fit], key=lambda r: _key(r, "ctx_f_", CONTROL_SUFFIXES)):
                if not self._is_te(c):
                    rows.append({"kind": "other_control", "row_role": "context_only", "fitxa": fit, "source": deepcopy(c),
                                 "excluded_from_te": True, "defects_excluded_from_metrics": c["ctx_f_ii"] != "YZ"})
            for d in self._linked_documents(fit, errors):
                key = d["document_id"]
                if key not in document_rows:
                    document_rows[key] = {"kind": "document", "row_role": "context_only", "fitxes": [fit], "document": d}
                else:
                    document_rows[key]["fitxes"].append(fit)
                    document_rows[key]["document"]["matched_links"].extend(d["matched_links"])
        rows.extend(document_rows[k] for k in sorted(document_rows))
        binding = _digest({"ref": query_ref, "selection": sel.model_dump(mode="json")})
        offset = 0
        if cursor is not None:
            payload = _untoken(cursor)
            if not isinstance(payload, dict) or set(payload) != {"kind", "binding", "offset"} or payload["kind"] != "quality_cursor" or payload["binding"] != binding:
                raise ValueError("Cursor does not match query and selection")
            offset = payload["offset"]
            if type(offset) is not int or offset <= 0 or offset >= len(rows):
                raise ValueError("Invalid cursor offset")
        end = offset + limit
        return {**self._meta(), "query_ref": query_ref, "selection": sel.model_dump(mode="json"), "items": rows[offset:end],
                "total_rows": len(rows), "offset": offset,
                "next_cursor": _token({"kind": "quality_cursor", "binding": binding, "offset": end}) if end < len(rows) else None,
                "selected_totals": self._aggregate(chosen, errors, population),
                "denominator_fitxes": sorted(population), "numerator_fitxes": sorted({e["erx_f_fit"] for e in errors}),
                "order": "population and TE by fitxa/key; defects by ERP key; other controls by fitxa/key; documents by ID",
                "coverage_only": sel.scope == "coverage", "documents_are_synthetic": True}

    def find_quality_precedents(self, fitxa, defect_code=None, before=None, limit=5):
        _bounded(limit, "limit", 100)
        if type(fitxa) is not int or fitxa not in self.fitxes:
            raise ValueError("Unknown fitxa")
        if defect_code is not None and (type(defect_code) is not int or defect_code not in self.codes):
            raise ValueError("Unknown defect code")
        cutoff = date.fromisoformat(before).isoformat() if before is not None else self.first_te[fitxa]
        if cutoff is None:
            raise ValueError("OF without TE date needs an explicit before date")
        if cutoff > self.snapshot_date:
            raise ValueError("before exceeds available snapshot")
        target_codes = {e["erx_f_cde"] for e in self.errors if e["erx_f_fit"] == fitxa and e["erx_f_ii"] == "YZ"}
        if defect_code is not None:
            if defect_code not in target_codes:
                raise ValueError("Requested defect code is absent from target OF")
            target_codes = {defect_code}
        target = self.fitxes[fitxa]
        candidates = []
        for f, source in self.fitxes.items():
            if f == fitxa or self.first_te[f] is None or self.first_te[f] >= cutoff:
                continue
            errors = [e for e in self.errors if e["erx_f_fit"] == f and e["erx_f_ii"] == "YZ"]
            codes = {e["erx_f_cde"] for e in errors}
            common = codes & target_codes
            families = {c // 100 for c in codes} & {c // 100 for c in target_codes}
            same_article = all(source[k] == target[k] for k in ("fit_cli", "fit_pla"))
            same_version = source["fit_ver"] == target["fit_ver"]
            tier = 1 if same_article and same_version and common else 2 if same_article and common else 3 if families else None
            if tier is None:
                continue
            matched_errors = [e for e in errors if e["erx_f_cde"] in common] if tier < 3 else [e for e in errors if e["erx_f_cde"] // 100 in families]
            differences = []
            if not same_article:
                differences.append("different_article")
            if not same_version:
                differences.append("different_version")
            if not common:
                differences.append("different_code_same_family")
            candidates.append({"fitxa": f, "first_te_date": self.first_te[f], "article": {k: source[k] for k in ("fit_cli", "fit_pla", "fit_ver")},
                               "tier": tier, "match": {1: "same_article_version_code", 2: "same_article_other_version_code", 3: "same_family"}[tier],
                               "common_codes": sorted(common), "common_families": sorted(families), "differences": differences,
                               "record_ids": sorted(e["record_id"] for e in matched_errors),
                               "documents": self._linked_documents(f, matched_errors, before=cutoff)})
        candidates.sort(key=lambda r: (r["tier"], -date.fromisoformat(r["first_te_date"]).toordinal(), r["fitxa"]))
        return {**self._meta(), "target_fitxa": fitxa, "before_exclusive": cutoff, "items": candidates[:limit],
                "total": len(candidates), "truncated": len(candidates) > limit,
                "order": "match tier ascending, first TE date descending, fitxa ascending",
                "target_documents": self._linked_documents(fitxa, [e for e in self.errors if e["erx_f_fit"] == fitxa and e["erx_f_cde"] in target_codes]),
                "causality_warning": "Matching defects do not establish a shared cause; target documents reflect the current snapshot.",
                "historical_limit": "Document creation dates are filtered for precedents; revision history and historical status are unavailable."}
