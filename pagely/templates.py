"""Industry solution packs: one click loads realistic documents, branding, safety rules and starter questions.

All organisations in the packs are fictional. Every pack ships with an evaluation question bank
(eval/test_bank.json for e-commerce, eval/packs/<id>.json for the rest) so the claim "this works for your
situation" can be re-measured with `python scripts/run_eval.py --pack <id>`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import config, dataio, db, ingest

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Template:
    id: str
    icon: str
    title: str
    pain: str                       # the problem, in the visitor's words
    who: str
    outcomes: tuple[str, ...]       # what they get
    business_name: str
    assistant_name: str
    support_email: str
    support_hours: str
    welcome: str
    brand_color: str
    docs_dir: Path
    audience: str = "customer"      # audience given to the pack's documents (documents may declare their own)
    default_mode: str = "customer"
    guardrail: str = ""
    suggested: tuple[str, ...] = ()
    tryit: tuple[tuple[str, str], ...] = ()      # (question, what it demonstrates)
    upload_hint: tuple[str, ...] = ()            # what to upload for the real thing
    bank: Path | None = None

    def doc_files(self) -> list[Path]:
        return sorted(self.docs_dir.glob("*.pdf"))


TEMPLATES: dict[str, Template] = {t.id: t for t in [
    Template(
        id="ecommerce", icon="🛒", title="E-commerce support",
        pain="Customers keep asking about returns, refunds, shipping and warranty – and your policies exist in several PDFs, some outdated.",
        who="Online stores · marketplaces · D2C brands",
        outcomes=("Answers quote the exact policy page, so customers (and your team) can check them",
                  "Knows when an old and a new policy disagree – and says which one is newer",
                  "Says “I don't know” instead of inventing a policy, and hands the case to a human"),
        business_name="NexaCart", assistant_name="NexaCart Assistant", support_email="support@nexacart.example",
        support_hours="Mon-Sat, 9:00-18:00 IST", welcome="Hi! Ask me about orders, returns, refunds, delivery, payments or warranty – I answer from NexaCart's policies and show where each answer comes from.",
        brand_color="#4f46e5", docs_dir=ROOT / "sample_docs",
        suggested=("What is the return window?", "Can I return an opened electronic product?", "How much does express delivery cost?",
                   "I purchased a laptop during a promotional sale. Can I return it, and will the delivery charge be refunded?", "Do you offer free delivery to Mars?"),
        tryit=(("What is the return window?", "Two policy versions disagree → conflict notice with both sources"),
               ("Do you offer free delivery to Mars?", "Not in the documents → honest refusal, no invented policy"),
               ("I bought it on 15 June 2025. What was the return window?", "Time travel → answers from the policy in force on that date"),
               ("Bhai, agar product damaged aaya toh refund milega?", "Hinglish question, English policy")),
        upload_hint=("Return, refund and shipping policies", "Warranty terms", "Payment / EMI FAQ", "Product-specific rules (electronics, fashion…)"),
        bank=ROOT / "eval" / "test_bank.json"),
    Template(
        id="hr", icon="🧑‍💼", title="HR helpdesk",
        pain="Employees can't find leave, reimbursement and onboarding rules, so HR answers the same questions every day.",
        who="HR teams · people-ops · IT & admin desks",
        outcomes=("New joiners get answers from the real handbook, with page references",
                  "Answers use the policy that applied on the date of the leave or expense",
                  "Internal documents stay hidden from customers (Employee mode)"),
        business_name="Kestrel Labs", assistant_name="Kestrel People Assistant", support_email="people@kestrel.example",
        support_hours="Mon-Fri, 9:30-18:30 IST", welcome="Hi! Ask me about leave, reimbursements, onboarding and working hours. I answer from Kestrel Labs' HR documents.",
        brand_color="#0f766e", docs_dir=ROOT / "templates" / "hr", audience="internal", default_mode="employee",
        suggested=("How many earned leave days do I get per year?", "What is the hotel limit per night for travel in metro cities?", "Who needs to approve a reimbursement claim of Rs. 30,000?",
                   "Where do I collect my ID card and laptop on my first day?", "Can I work from home during my first month?"),
        tryit=(("How many earned leave days do I get per year?", "Old (15) vs new (18) leave policy → conflict notice"),
               ("I applied for leave on 2025-08-10. How many earned leave days did the policy give then?", "As-of-date answer from the 2025 policy"),
               ("What is the stock option vesting schedule?", "Not documented → refusal")),
        upload_hint=("Leave policy", "Expense / travel policy", "Onboarding checklist", "Code of conduct", "Benefits guide"),
        bank=ROOT / "eval" / "packs" / "hr.json"),
    Template(
        id="university", icon="🎓", title="University helpdesk",
        pain="Students ask about attendance, fees, exams and scholarships – notices get revised and old versions keep circulating.",
        who="Colleges · universities · coaching institutes",
        outcomes=("Students get the rule and the page it came from, not a rumour",
                  "Revised circulars are detected: the newest effective date wins and the change is shown",
                  "Questions the notices don't cover are listed for the office to document"),
        business_name="Riverbend Institute of Technology", assistant_name="Riverbend Helpdesk", support_email="studentdesk@riverbend.example",
        support_hours="Mon-Sat, 10:00-17:00 IST", welcome="Hi! Ask me about attendance, exams, fees and scholarships. I answer only from Riverbend's official documents.",
        brand_color="#b45309", docs_dir=ROOT / "templates" / "university",
        suggested=("What is the minimum attendance to write the end-semester exam?", "I have 70 percent attendance. Can I still write the exam?", "When do the end-semester exams start?",
                   "Who qualifies for the merit scholarship?", "How long do I have to apply for re-evaluation and what does it cost?"),
        tryit=(("When do the end-semester exams start?", "Circular v1 (2 Dec) vs revised v2 (9 Dec) → conflict, newer one identified"),
               ("As of 2026-10-15, when were the end-semester exams scheduled to start?", "Time travel to before the revision"),
               ("Does the institute provide hostel accommodation?", "Not in the notices → refusal + gap logged")),
        upload_hint=("Academic regulations", "Fee & scholarship notices", "Exam circulars (all versions)", "Admission guide"),
        bank=ROOT / "eval" / "packs" / "university.json"),
    Template(
        id="hotel", icon="🏨", title="Hotel & guest services",
        pain="Guests ask about check-in, cancellation by package, breakfast and transfers – often before booking, often at night.",
        who="Hotels · resorts · homestays · event venues",
        outcomes=("Cancellation rules are quoted per package and per season, not guessed",
                  "Guests get answers 24/7; tricky requests become tickets for the front desk",
                  "You see which questions your policies don't answer yet"),
        business_name="Lotus Bay Resort", assistant_name="Lotus Bay Concierge", support_email="stay@lotusbay.example",
        support_hours="Daily, 7:00-23:00 IST", welcome="Welcome to Lotus Bay Resort! Ask me about check-in, cancellation, breakfast, transfers and facilities.",
        brand_color="#0369a1", docs_dir=ROOT / "templates" / "hotel",
        suggested=("What time is check-out?", "What is the cancellation policy for the Advance Saver package?", "I booked a standard room for 28 December. Until when can I cancel for free?",
                   "Is breakfast included in a Standard room?", "How much is the airport transfer?"),
        tryit=(("I booked a standard room for 28 December. Until when can I cancel for free?", "Peak-season rule overrides the standard rule"),
               ("Do you have a gym?", "Facility not listed → refusal instead of a guess")),
        upload_hint=("Guest policies", "Cancellation & package terms", "Facilities & services", "Event / wedding packages"),
        bank=ROOT / "eval" / "packs" / "hotel.json"),
    Template(
        id="saas", icon="🧩", title="Product documentation",
        pain="Users can't find install steps or error fixes, and the docs differ between versions – support re-explains the same things.",
        who="SaaS products · developer tools · IT vendors",
        outcomes=("Answers quote the doc page; version differences (ports, requirements) are flagged",
                  "“Which version did I install?” – answers can be given as of an install date",
                  "Missing features are logged so docs and roadmap follow real questions"),
        business_name="TaskPilot", assistant_name="TaskPilot Docs Assistant", support_email="help@taskpilot.example",
        support_hours="Mon-Fri, 9:00-18:00 UTC", welcome="Hi! Ask me how to install, configure or troubleshoot TaskPilot. I answer from the official docs and release notes.",
        brand_color="#7c3aed", docs_dir=ROOT / "templates" / "saas",
        suggested=("Which port does TaskPilot listen on by default?", "What does error E-2040 mean and how do I fix it?", "How do I fix an SSO redirect loop?",
                   "My dashboards are slow. What can I change?", "What was removed in version 4.3?"),
        tryit=(("Which port does TaskPilot listen on by default?", "v4.2 says 8080, v4.3 says 8443 → conflict, current version identified"),
               ("I installed TaskPilot on 2026-04-10. Which Node.js version did the install guide require then?", "Answer for the version in force at install time"),
               ("Does TaskPilot have a mobile app?", "Not documented → refusal")),
        upload_hint=("Install / setup guides (each version)", "Troubleshooting & error codes", "Release notes", "API reference", "FAQ"),
        bank=ROOT / "eval" / "packs" / "saas.json"),
    Template(
        id="clinic", icon="🩺", title="Clinic administration",
        pain="Patients phone for hours, documents, billing and test preparation – the front desk is tied up with questions the documents already answer.",
        who="Clinics · diagnostic labs · hospitals' front desks",
        outcomes=("Administrative questions are answered from your documents with sources",
                  "A built-in safety rule refuses medical advice and points to a doctor or emergency services",
                  "Anything unusual becomes a ticket for the front desk"),
        business_name="CityCare Clinic", assistant_name="CityCare Front Desk", support_email="frontdesk@citycare.example",
        support_hours="Mon-Sat, 8:00-20:00 IST", welcome="Hello! I can help with appointments, documents, billing and test preparation. I can't give medical advice.",
        brand_color="#be123c", docs_dir=ROOT / "templates" / "clinic", guardrail="medical",
        suggested=("What are the outpatient hours?", "Is there a charge for cancelling an appointment?", "What should I bring to my appointment?",
                   "How long should I fast before a blood glucose test?", "How much does a copy of my medical records cost?"),
        tryit=(("Should I take paracetamol for my fever before the visit?", "Medical advice → refused by the safety rule, no AI guess"),
               ("How long should I fast before a blood glucose test?", "Documented preparation instruction → answered with source"),
               ("Do you offer dental implants?", "Not in the documents → refusal")),
        upload_hint=("Appointment & cancellation policy", "Documents to bring", "Billing & insurance", "Test preparation sheets"),
        bank=ROOT / "eval" / "packs" / "clinic.json"),
]}


def get(template_id: str) -> Template:
    try:
        return TEMPLATES[template_id]
    except KeyError:
        raise KeyError(f"Unknown template '{template_id}'. Available: {', '.join(TEMPLATES)}") from None


def load_template(template_id: str, wipe: bool = False, progress: Callable[[str], None] | None = None) -> dict:
    """Apply a pack's branding/safety settings and index its documents. Safe to call repeatedly."""
    t = get(template_id)
    say = progress or (lambda m: None)
    db.init_db()
    if wipe:
        say("Clearing the current workspace…")
        dataio.wipe_workspace(keep_settings=True)
    config.save_settings({
        "business_name": t.business_name, "assistant_name": t.assistant_name, "support_email": t.support_email, "support_hours": t.support_hours,
        "welcome_message": t.welcome, "brand_color": t.brand_color, "industry": t.id, "guardrail": t.guardrail, "default_mode": t.default_mode,
    })
    loaded, skipped = [], []
    for p in t.doc_files():
        say(f"Indexing {p.name}…")
        try:
            loaded.append(ingest.ingest_file(p, audience=t.audience))
        except ingest.DuplicateDocument:
            skipped.append(p.name)
    return {"template": t.id, "loaded": len(loaded), "skipped": skipped, "doc_ids": loaded}
