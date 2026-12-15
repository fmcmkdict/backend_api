"""Workflow rules that do not need a database.

Keeping them as plain functions makes the approval and publish checks easy
to test, and keeps those decisions in one place.
"""

from __future__ import annotations

from src.payslips.constants import (
    BLOCKING_PAYSLIP_STATUSES,
    PAYSLIP_GENERATED,
    PAYSLIP_STORED,
    PAYSLIP_UNMATCHED,
    PAYSLIP_UPLOAD_FAILED,
)


def may_decide_own_batch(actor, uploaded_by_id: int | None) -> bool:
    """Uploader cannot approve or publish their own batch without an override."""
    if uploaded_by_id is None or actor.id != uploaded_by_id:
        return True
    if getattr(actor, "is_superuser", False):
        return True
    return actor.has_permission("payslip:approve_own") or actor.has_permission("payslip:manage")


def publish_block_reasons(open_groups: int, status_counts: dict[str, int]) -> list[str]:
    """Why a batch must not be submitted or published yet.

    Missing staff are reported on the batch, but they do not block publish:
    not every active employee is in every payroll file. Unmatched numbers,
    duplicate numbers, leftover pages, and failed uploads do block it.
    """
    reasons: list[str] = []
    if open_groups:
        reasons.append(
            f"{open_groups} page group(s) still need to be assigned or discarded."
        )
    labels = {
        PAYSLIP_UNMATCHED: "unmatched IPPIS number(s)",
        PAYSLIP_UPLOAD_FAILED: "payslip(s) that failed to store",
        PAYSLIP_GENERATED: "payslip(s) still waiting to be stored",
    }
    for status in BLOCKING_PAYSLIP_STATUSES:
        count = status_counts.get(status, 0)
        if count and status in labels:
            reasons.append(f"{count} {labels[status]}.")
        elif count and status == "DUPLICATE":
            reasons.append(f"{count} duplicate payslip row(s).")
    if status_counts.get(PAYSLIP_STORED, 0) < 1:
        reasons.append("There are no stored payslips to publish.")
    return reasons
