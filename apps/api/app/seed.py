"""Seed demo workspaces, their field schemas and business-rule checks. Safe to re-run (upserts).

Run as the owner role:  python -m app.seed
"""

import json

from sqlalchemy import create_engine, text

from app.config import get_settings


def f(key, label, type_, instructions, *, cuad=None, enum=None):
    return {"key": key, "label": label, "type": type_, "instructions": instructions,
            "meta": {"cuad_label": cuad} if cuad else {}, "enum_values": enum}


CONTRACTS_FIELDS = [
    f("parties", "Parties", "text", "The legal names of all parties to the agreement, separated by semicolons.",
      cuad="Parties"),
    f("agreement_date", "Agreement date", "date",
      "The date the agreement was signed or dated. Return ISO format YYYY-MM-DD.", cuad="Agreement Date"),
    f("effective_date", "Effective date", "date",
      "The date the agreement takes effect, if stated separately. Return ISO format YYYY-MM-DD.", cuad="Effective Date"),
    f("expiration_date", "Expiration", "text",
      "When the initial term ends: a date, or the rule (e.g. 'five years after the effective date').",
      cuad="Expiration Date"),
    f("renewal_term", "Renewal term", "duration",
      "How long each renewal lasts if the agreement renews (e.g. '1 year, automatic').", cuad="Renewal Term"),
    f("notice_to_terminate_renewal", "Notice to stop renewal", "duration",
      "How much notice is needed to prevent renewal (e.g. '60 days before end of term').",
      cuad="Notice Period To Terminate Renewal"),
    f("governing_law", "Governing law", "text", "The state or country whose law governs the agreement.",
      cuad="Governing Law"),
    f("cap_on_liability", "Liability cap", "text",
      "Any limit on a party's liability (amount or formula, and to whom it applies).", cuad="Cap On Liability"),
    f("termination_for_convenience", "Termination for convenience", "boolean",
      "true if a party may terminate without cause (for convenience); false if the contract says it cannot.",
      cuad="Termination For Convenience"),
    f("exclusivity", "Exclusivity", "boolean",
      "true if the agreement grants exclusive rights or requires exclusive dealing.", cuad="Exclusivity"),
]

INVOICE_FIELDS = [
    f("supplier_name", "Supplier", "text", "The company that issued the invoice (not the customer)."),
    f("supplier_vat_id", "Supplier VAT / tax ID", "text", "The supplier's VAT or tax registration number, as printed."),
    f("invoice_number", "Invoice number", "text", "The invoice number exactly as printed."),
    f("invoice_date", "Invoice date", "date", "The issue date. Return ISO format YYYY-MM-DD. US invoices use MM/DD/YYYY."),
    f("due_date", "Due date", "date", "The payment due date. Return ISO format YYYY-MM-DD."),
    f("currency", "Currency", "enum", "The invoice currency as an ISO code (₹ is INR).",
      enum=["GBP", "EUR", "USD", "INR", "OTHER"]),
    f("po_number", "PO number", "text", "The customer's purchase order number, if printed."),
    f("subtotal", "Subtotal", "money", "Total before tax, as a plain number like 1234.56 (no currency symbol)."),
    f("tax_amount", "Tax", "money", "The VAT or sales tax amount, as a plain number. 0 if tax is shown as zero."),
    f("total_amount", "Total due", "money", "The final total due exactly as printed, as a plain number."),
]

INVOICE_CHECKS = [
    {"rule": "sum_equals", "label": "Subtotal + tax = total", "terms": ["subtotal", "tax_amount"],
     "total": "total_amount", "tolerance": 0.02},
    {"rule": "date_order", "label": "Due date is after the invoice date", "before": "invoice_date", "after": "due_date"},
    {"rule": "required", "label": "PO number present", "fields": ["po_number"]},
    {"rule": "required", "label": "Supplier tax ID present", "fields": ["supplier_vat_id"]},
    {"rule": "unique", "label": "Not a duplicate", "fields": ["supplier_name", "invoice_number"]},
    {"rule": "outlier", "label": "Amount in this supplier's usual range", "field": "total_amount",
     "group_by": "supplier_name", "factor": 4, "direction": "high"},
]

TENDER_FIELDS = [
    f("buyer", "Buyer", "text", "The organisation issuing the tender."),
    f("reference", "Reference", "text", "The tender reference number exactly as printed."),
    f("title", "Title", "text", "The name of the contract or service being tendered."),
    f("clarification_deadline", "Questions deadline", "text",
      "Deadline for clarification questions as 'YYYY-MM-DD HH:MM' (24h)."),
    f("submission_deadline", "Submission deadline", "text", "Deadline for submitting the tender as 'YYYY-MM-DD HH:MM' (24h)."),
    f("contract_value", "Contract value", "text", "Estimated contract value as printed, including currency."),
    f("contract_term", "Contract term", "text", "Contract length, including any extension options."),
    f("submission_format", "How to submit", "text", "Required format, page limits and where to submit."),
]

TENDER_CHECKS = [
    {"rule": "date_order", "label": "Questions deadline is before the submission deadline",
     "before": "clarification_deadline", "after": "submission_deadline"},
    {"rule": "required", "label": "Submission deadline found", "fields": ["submission_deadline"]},
]

# Documents only the Legal team may see (demo of group-based access; enforced by row-level security).
CONTRACT_RESTRICTED_TITLES = ["%Intellectual Property%", "%Joint Venture%", "%Non Competition%", "%Strategic Alliance%"]
CONTRACT_PERSONAS = {"sales": {"label": "Sales team", "groups": []},
                     "legal": {"label": "Legal team", "groups": ["legal"]}}

WORKSPACES = [
    {
        "slug": "contracts",
        "name": "Contracts",
        "doc_type": "Commercial contracts",
        "description": "Public commercial contracts from the CUAD dataset. Ask about terms, renewals, "
        "liability and governing law, and extract key fields into a reviewed table.",
        "settings": {"provider": None, "refusal_threshold": None, "review_threshold": 0.75,
                     "personas": CONTRACT_PERSONAS},
        "fields": CONTRACTS_FIELDS,
    },
    {
        "slug": "tenders",
        "name": "Tenders",
        "doc_type": "Tenders and RFPs",
        "description": "Synthetic public-sector tenders from fictional buyers. An AI agent turns each one into a "
        "verified bid-compliance checklist and deadline timeline. One tender hides a prompt-injection attack.",
        "settings": {"provider": None, "refusal_threshold": None, "review_threshold": 0.8, "checks": TENDER_CHECKS,
                     "agents": ["checklist"]},
        "fields": TENDER_FIELDS,
    },
    {
        "slug": "invoices",
        "name": "Invoices",
        "doc_type": "Supplier invoices",
        "description": "Synthetic supplier invoices from fictional companies. Extract the key fields, let automatic "
        "checks catch totals that don't add up, duplicates and missing details, then review and export.",
        "settings": {"provider": None, "refusal_threshold": None, "review_threshold": 0.8, "checks": INVOICE_CHECKS},
        "fields": INVOICE_FIELDS,
    },
]


def seed() -> None:
    engine = create_engine(get_settings().database_owner_url)
    with engine.begin() as conn:
        for ws in WORKSPACES:
            ws_id = conn.execute(
                text(
                    """
                    INSERT INTO workspaces (slug, name, doc_type, description, settings)
                    VALUES (:slug, :name, :doc_type, :description, CAST(:settings AS jsonb))
                    ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name, doc_type = EXCLUDED.doc_type,
                        description = EXCLUDED.description,
                        settings = workspaces.settings || EXCLUDED.settings
                    RETURNING id
                    """
                ),
                {k: ws[k] for k in ("slug", "name", "doc_type", "description")}
                | {"settings": json.dumps(ws["settings"])},
            ).scalar_one()
            for pos, fd in enumerate(ws["fields"]):
                conn.execute(
                    text(
                        """
                        INSERT INTO field_definitions (workspace_id, key, label, type, instructions, enum_values, meta,
                                                       position)
                        VALUES (:ws, :key, :label, :type, :instructions, CAST(:enum AS jsonb), CAST(:meta AS jsonb), :pos)
                        ON CONFLICT (workspace_id, key) DO UPDATE SET label = EXCLUDED.label,
                            type = EXCLUDED.type, instructions = EXCLUDED.instructions, enum_values = EXCLUDED.enum_values,
                            meta = EXCLUDED.meta, position = EXCLUDED.position
                        """
                    ),
                    {"ws": ws_id, "key": fd["key"], "label": fd["label"], "type": fd["type"],
                     "instructions": fd["instructions"], "meta": json.dumps(fd["meta"]),
                     "enum": json.dumps(fd["enum_values"]) if fd["enum_values"] else None, "pos": pos},
                )
            print(f"seeded workspace '{ws['slug']}' ({len(ws['fields'])} fields)")
        restricted = conn.execute(
            text("UPDATE documents d SET visibility = '{legal}' FROM workspaces w "
                 "WHERE w.id = d.workspace_id AND w.slug = 'contracts' AND d.title LIKE ANY(:pats) RETURNING d.title"),
            {"pats": CONTRACT_RESTRICTED_TITLES}).fetchall()
        if restricted:
            print(f"marked {len(restricted)} contracts as Legal-only")


if __name__ == "__main__":
    seed()
