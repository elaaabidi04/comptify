"""Strict schemas for every LLM output. Anything that doesn't validate is rejected."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

DocType = Literal["devis", "proforma", "facture", "releve_bancaire", "bail", "autre"]
RequestType = Literal["creation_file", "monthly_documents", "invoice_batch", "document_submission",
                      "question", "other_human_review"]


class Line(BaseModel):
    label: str
    qty: Optional[str] = None
    unit_price: Optional[str] = None
    amount_ht: Optional[str] = None
    vat_rate: Optional[str] = None


class BankOp(BaseModel):
    date: Optional[str] = None
    label: str = ""
    debit: Optional[str] = None
    credit: Optional[str] = None


class BankInfo(BaseModel):
    holder: Optional[str] = None
    period: Optional[str] = None
    opening_balance: Optional[str] = None
    closing_balance: Optional[str] = None
    ops: list[BankOp] = Field(default_factory=list)


class LeaseInfo(BaseModel):
    monthly_rent_ht: Optional[str] = None
    start_date: Optional[str] = None
    duration: Optional[str] = None
    deposit: Optional[str] = None


class ExtractedDoc(BaseModel):
    doc_type: DocType = "autre"
    supplier: Optional[str] = None
    supplier_tax_id: Optional[str] = None
    client: Optional[str] = None
    doc_number: Optional[str] = None
    date: Optional[str] = None
    validity_date: Optional[str] = None
    lines: list[Line] = Field(default_factory=list)
    ht_by_rate: dict[str, str] = Field(default_factory=dict)
    vat_by_rate: dict[str, str] = Field(default_factory=dict)
    fodec: Optional[str] = None
    timbre: Optional[str] = None
    total_ttc: Optional[str] = None
    bank: Optional[BankInfo] = None
    lease: Optional[LeaseInfo] = None
    language: Literal["fr", "ar", "en", "mixed"] = "fr"
    issues: list[str] = Field(default_factory=list)

    @field_validator("ht_by_rate", "vat_by_rate", mode="before")
    @classmethod
    def _rates_as_str(cls, v):
        if not v:
            return {}
        return {str(k).replace("%", "").strip(): str(val) for k, val in dict(v).items()}


class Intake(BaseModel):
    activity: Optional[str] = None
    city: Optional[str] = None
    legal_form: Optional[str] = None
    start_date: Optional[str] = None
    budget: Optional[str] = None
    unit_price_ht: Optional[str] = None
    monthly_volume: Optional[str] = None
    variable_cost_rate: Optional[str] = None
    client_payment_days: Optional[str] = None
    staff_count: Optional[str] = None
    salary_gross: Optional[str] = None
    funding_sought: Optional[str] = None
    period: Optional[str] = None


class Classification(BaseModel):
    request_type: RequestType
    need_summary: str = ""
    language: Literal["fr", "ar", "en", "mixed"] = "fr"
    intake: Intake = Field(default_factory=Intake)


class NextAction(BaseModel):
    action: str
    reason: str = ""


class EmailDraft(BaseModel):
    subject: str
    body: str
