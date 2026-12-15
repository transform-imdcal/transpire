"""Browser previews of any email, with sample data, for the Notifications centre."""

import uuid

from jinja2 import ChainableUndefined

from app.domains.communications.policy import fill
from app.domains.communications.schemas import EmailMessage
from app.domains.communications.services import EmailTemplateRenderer


class _Sample(ChainableUndefined):
    """Anything the sample data doesn't cover renders as a readable placeholder."""

    def __str__(self) -> str:
        return f"[{self._undefined_name}]" if self._undefined_name else ""

    def __call__(self, *args: object, **kwargs: object) -> "_Sample":
        return self


SAMPLE: dict[str, object] = {
    "recipient_name": "Avery Morgan",
    "submitter_name": "Jordan Lee",
    "approver_name": "Priya Sharma",
    "approver_names": "Priya Sharma, Rahul Mehta",
    "author_name": "Priya Sharma",
    "owner_name": "Jordan Lee",
    "inviter_name": "Kavita Joshi",
    "changed_by": "Kavita Joshi",
    "admin_name": "Kavita Joshi",
    "reason": "The work happens at the Bavla plant, not Corporate Office.",
    "changes": [["Site", "Corporate Office → Bavla"], ["Department", "Not set → Production"]],
    "member_name": "Jordan Lee",
    "new_role": "Workspace Admin",
    "idea_reference": "IDEA-FY2627-AHD-0042",
    "idea_title": "Cut changeover time on line 3",
    "project_reference": "PRJ-2026-0007",
    "project_title": "Cut changeover time on line 3",
    "project_lead": "Jordan Lee",
    "problem_statement": "Changeovers take 90 minutes and stop the line.",
    "estimated_saving": "₹12,00,000",
    "stage_name": "Head of department",
    "due": "15 Dec 2026, 09:00 UTC",
    "overdue_by": "2 days",
    "relation": "reporting manager",
    "comment": "Please add last quarter's baseline.",
    "owner_message": "Your line sees this every week.",
    "expires_in": "48 hours",
    "effective_time": "16 Dec 2026 at 10:30 IST",
    "incident_reference": "INC-2041",
    "event_description": "Your password was changed",
    "event_time": "12 Dec 2026 at 14:30 IST",
    "heading": "We miss you",
    "detail": "Ideas are waiting for your view.",
    "rule_name": "HoD weekly summary",
    "event_label": "An idea is submitted",
    "event_summary": "Submitted IDEA-FY2627-AHD-0042 for approval.",
    "people": "Jordan Lee",
    "period": "this week",
    "date_label": "14 Dec 2026",
    "total": "3",
    "sections": [
        {
            "title": "Ideas in approval",
            "rows": [
                {
                    "reference": "IDEA-FY2627-AHD-0042",
                    "title": "Cut changeover time on line 3",
                    "people": "Jordan Lee",
                    "status": "In approval",
                    "url": "#",
                },
            ],
        },
        {
            "title": "Projects under way",
            "rows": [
                {
                    "reference": "PRJ-2026-0007",
                    "title": "Solvent recovery upgrade",
                    "people": "Avery Morgan, Sam Patel",
                    "status": "In progress",
                    "url": "#",
                },
                {
                    "reference": "PRJ-2026-0009",
                    "title": "Digital batch records",
                    "people": "Sam Patel",
                    "status": "On hold",
                    "url": "#",
                },
            ],
        },
    ],
    "action_url": "#",
    "action_label": "Open in TRANSPIRE",
    "secondary_url": "#",
    "secondary_label": "Manage preferences",
}


def render_preview(
    template_key: str,
    subject: str,
    *,
    tenant_name: str,
    public_app_url: str,
    custom_subject: str = "",
    custom_intro: str = "",
) -> dict[str, str]:
    renderer = EmailTemplateRenderer(public_app_url=public_app_url, inline_images=False)
    renderer.environment.undefined = _Sample
    data: dict[str, object] = {**SAMPLE, "tenant_name": tenant_name}
    if custom_intro.strip():
        data["custom_intro"] = fill(custom_intro, data)
    rendered = renderer.render(
        EmailMessage(
            tenant_id=uuid.uuid4(),
            recipient="avery@example.com",
            template_key=template_key,
            subject=fill(custom_subject, data) if custom_subject.strip() else subject,
            template_data=data,
        )
    )
    return {
        "subject": rendered.subject,
        "html_body": rendered.html_body,
        "text_body": rendered.text_body,
    }
