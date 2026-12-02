"""Validated public inputs and raw source records for quality reporting."""
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictInt, model_validator


def _calendar_date(value):
    if type(value) is date:
        return value
    if not isinstance(value, str):
        raise ValueError("Expected an ISO calendar date, not an epoch timestamp")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Use YYYY-MM-DD calendar dates")
    return parsed


CalendarDate = Annotated[date, BeforeValidator(_calendar_date)]

Metric = Literal[
    "errors", "affected_occurrences", "repair_occurrences", "removed_boards",
    "recorded_te_boards", "manufacturing_boards", "te_excess_boards",
    "fitxa_count", "control_count", "defect_rate_pct",
]
Dimension = Literal["code", "family", "section", "article", "fitxa", "month"]
PositiveInt = Annotated[StrictInt, Field(gt=0)]
Quantity = Annotated[StrictInt, Field(ge=0)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Period(Input):
    date_from: CalendarDate
    date_to: CalendarDate

    @model_validator(mode="after")
    def ordered(self):
        if self.date_to < self.date_from:
            raise ValueError("date_to must be on or after date_from")
        return self


class Article(Input):
    fit_cli: str
    fit_pla: str
    fit_ver: str


class QualityFilters(Input):
    fitxes: list[PositiveInt] | None = None
    article: Article | None = None
    codes: list[PositiveInt] | None = None
    families: list[Annotated[StrictInt, Field(ge=0, le=99)]] | None = None
    sections: list[str | None] | None = None


class EvidenceSelection(Input):
    scope: Literal["population", "coverage"] = "population"
    side: Literal["current", "baseline"] = "current"
    fitxes: list[PositiveInt] | None = None
    code: PositiveInt | None = None
    family: Annotated[StrictInt, Field(ge=0, le=99)] | None = None
    section: str | None = None
    unassigned_section: bool = False
    article: Article | None = None
    month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")

    @model_validator(mode="after")
    def section_choice(self):
        if self.unassigned_section and self.section is not None:
            raise ValueError("Choose section or unassigned_section")
        return self


class QualityQuery(Input):
    # None means all eligible OF in the snapshot, useful for a known fitxa.
    period: Period | None = None
    metrics: list[Metric] = Field(min_length=1)
    comparison_period: Period | None = None
    filters: QualityFilters = Field(default_factory=QualityFilters)
    breakdowns: list[Dimension] = Field(default_factory=list)
    top_n: Annotated[StrictInt, Field(ge=1, le=100)] = 10

    @model_validator(mode="after")
    def no_duplicates(self):
        if len(set(self.metrics)) != len(self.metrics) or len(set(self.breakdowns)) != len(self.breakdowns):
            raise ValueError("Duplicate metrics or breakdowns")
        return self


class Fitxa(Input):
    fit_fit: PositiveInt
    fit_cli: str
    fit_pla: str
    fit_ver: str
    fit_npe: PositiveInt


class Program(Input):
    fpr_fit: PositiveInt
    fpr_pr: PositiveInt
    fpr_npf: PositiveInt
    fp1_fit: PositiveInt
    fp1_pr: PositiveInt
    fp1_nfor: Quantity


class Defect(Input):
    record_id: str = Field(min_length=1)
    erx_f_fit: PositiveInt
    erx_f_ii: str
    erx_f_cde: PositiveInt
    erx_f_ope: str
    erx_f_aux: str
    erx_f_con: PositiveInt
    erx_f_ner: Quantity
    erx_f_per: Quantity
    erx_f_prp: Quantity
    erx_f_prt: Quantity
    erx_f_tpe: str


class Control(Input):
    control_id: str = Field(min_length=1)
    ctx_f_fit: PositiveInt
    ctx_f_ii: str
    ctx_f_ope: str
    ctx_f_aux: str
    ctx_f_con: PositiveInt
    ctx_f_dti: CalendarDate
    ctx_f_nf: Quantity
    ctx_f_fep: Literal["F", "E", "P"]
    ctx_f_nfep: Quantity
    defects: list[Defect]


class DocumentLink(Input):
    fitxa: PositiveInt
    ii: str
    operation: str
    defect_code: PositiveInt | None
    scope: Literal["operation", "operation_defect"]

    @model_validator(mode="after")
    def consistent_scope(self):
        if (self.scope == "operation") != (self.defect_code is None):
            raise ValueError("Document scope must agree with defect_code")
        return self


class QualityDocument(Input):
    document_id: str = Field(min_length=1)
    kind: Literal["observation", "action"]
    synthetic: Literal[True]
    created_date: CalendarDate
    status: Literal["open", "closed"]
    title: str
    text: str
    cause_status: Literal["documented", "hypothesis", "not_established"]
    links: list[DocumentLink] = Field(min_length=1)
    related_document_ids: list[str]
