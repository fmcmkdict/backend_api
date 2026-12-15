"""HTML emails for payslip publishing and payroll workflow.

The link always points at the staff portal. It is never a Cloudinary URL.
"""

from __future__ import annotations

from src.core.config import settings
from src.payslips.constants import MONTH_NAMES


def _portal_link(payslip_id: str) -> str:
    base = settings.frontend_url.rstrip("/")
    return f"{base}/payslips/{payslip_id}"


def _shell(heading: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333333; max-width: 600px; margin: 0 auto; padding: 20px;">
  <h2 style="color: #1e3a8a;">{heading}</h2>
  {body}
  <hr style="border: none; border-top: 1px solid #e2e8f0; margin: 20px 0;">
  <p style="color: #94a3b8; font-size: 12px;">Federal Medical Centre, Makurdi. This message is about your payslip. Do not forward it.</p>
</body>
</html>"""


def period_label(year: int, month: int) -> str:
    name = MONTH_NAMES[month] if 1 <= month <= 12 else str(month)
    return f"{name} {year}"


def staff_published_message(full_name: str, year: int, month: int, payslip_id: str) -> tuple[str, str, str]:
    period = period_label(year, month)
    link = _portal_link(payslip_id)
    subject = f"Your {period} payslip is available"
    html = _shell(
        f"Your {period} payslip is ready",
        f"""<p>Hello {full_name},</p>
        <p>Your payslip for <strong>{period}</strong> has been published. Sign in to view or download it.</p>
        <p style="margin: 25px 0;">
          <a href="{link}" style="background-color: #2563eb; color: #ffffff; padding: 12px 24px; text-decoration: none; border-radius: 6px; font-weight: bold; display: inline-block;">View payslip</a>
        </p>
        <p style="color: #64748b; font-size: 14px;">If the button does not work, copy this address into your browser:<br>
          <a href="{link}" style="color: #2563eb;">{link}</a>
        </p>""",
    )
    text = (
        f"Hello {full_name},\n\n"
        f"Your payslip for {period} has been published.\n"
        f"Sign in to view it: {link}\n"
    )
    return subject, html, text


def approver_waiting_message(year: int, month: int, batch_id: str) -> tuple[str, str, str]:
    period = period_label(year, month)
    link = f"{settings.frontend_url.rstrip('/')}/payslips/batches/{batch_id}"
    subject = f"Payroll batch for {period} is waiting for approval"
    html = _shell(
        "A payroll batch is waiting for approval",
        f"<p>The {period} payroll batch has been submitted for approval.</p>"
        f"<p><a href=\"{link}\" style=\"color: #2563eb;\">Open the batch</a></p>",
    )
    text = f"The {period} payroll batch is waiting for approval.\n{link}\n"
    return subject, html, text


def admin_outcome_message(year: int, month: int, succeeded: bool, detail: str) -> tuple[str, str, str]:
    period = period_label(year, month)
    if succeeded:
        subject = f"Payroll processing finished for {period}"
        heading = "Payroll processing finished"
    else:
        subject = f"Payroll processing failed for {period}"
        heading = "Payroll processing failed"
    html = _shell(heading, f"<p>{detail}</p>")
    text = f"{heading}\n\n{detail}\n"
    return subject, html, text
