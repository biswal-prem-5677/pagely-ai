"""Generate the fictional NexaCart document set (PDFs) used for the showcase and the evaluation.

Run:  python scripts/make_sample_docs.py        -> writes ./sample_docs/*.pdf
All content is synthetic. NexaCart is not a real retailer.
"""
from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

OUT = Path(__file__).resolve().parent.parent / "sample_docs"

# ('h', heading) ('p', paragraph) ('b', bullet) ('pb',) page break
H, P, B, PB = "h", "p", "b", "pb"


def meta(pid: str, version: str, effective: str, audience: str = "customer", review_by: str | None = "31 December 2027") -> list:
    out = [(P, f"Policy ID: {pid}"), (P, f"Version: {version}"), (P, f"Effective date: {effective}")]
    if review_by:
        out.append((P, f"Review by: {review_by}"))
    out.append((P, f"Audience: {audience}"))
    return out


DOCS: dict[str, list] = {}

DOCS["company_overview.pdf"] = [(H, "NexaCart Company Overview")] + meta("NC-ABT", "1.0", "1 June 2025") + [
    (H, "1. About NexaCart"),
    (P, "NexaCart is an online electronics retailer founded in 2018 and headquartered in Bhubaneswar, Odisha, India. "
        "We sell smartphones, laptops, audio products, wearables and accessories sourced from authorised brand distributors."),
    (H, "2. Customer support contact details"),
    (P, "Customer support is available Monday to Saturday, 9:00 AM to 6:00 PM IST. Support is closed on Sundays and national holidays."),
    (B, "Email: support@nexacart.example. Emails are answered within 24 hours on business days."),
    (B, "Phone: 1800-000-0000 (toll free, during support hours only)."),
    (B, "Live chat is available on the website and app during support hours."),
    (H, "3. Genuine products"),
    (P, "All products are brand new and sold with the manufacturer warranty. Every order comes with a GST-compliant invoice."),
    (H, "4. Orders and accounts"),
    (P, "Orders are placed through the NexaCart website or app. You need an account to track orders, request returns and download invoices from the My Orders page."),
    (H, "5. Grievance officer"),
    (P, "Unresolved complaints can be sent to the Grievance Officer at grievance@nexacart.example. The Grievance Officer acknowledges complaints within 48 hours."),
]

DOCS["return_policy_2025.pdf"] = [(H, "NexaCart Return Policy")] + meta("NC-RET", "1.0", "1 January 2025", review_by=None) + [
    (H, "1. Return window"),
    (P, "Most products can be returned within 7 days of delivery. The return window starts on the delivery date shown in the tracking record."),
    (H, "2. Eligibility conditions"),
    (B, "The product must be unused and in its original packaging with all accessories, manuals and the invoice."),
    (B, "Return requests raised after the return window will be declined."),
    (H, "3. Items that cannot be returned"),
    (B, "Products marked as Final Sale."),
    (B, "Software licence keys and other digital goods."),
    (B, "Personalised or engraved items."),
    (B, "Consumables such as batteries and cleaning kits once opened."),
    (PB,),
    (H, "4. How to return a product"),
    (P, "Open My Orders, select the product and choose Return. A courier will collect the product within 2 to 3 business days of approval."),
    (H, "5. Reverse pickup fee"),
    (P, "A reverse pickup fee of Rs. 149 is deducted from the refund for change-of-mind returns. Pickup is free when the product is defective, damaged or the wrong item was delivered."),
    (H, "6. Promotional sales"),
    (P, "Products bought during promotional sales follow the same 7-day return window."),
    (H, "7. Refund processing"),
    (P, "Refunds are processed within 5 business days after the returned product passes the quality check."),
]

DOCS["return_policy_2026.pdf"] = [(H, "NexaCart Return Policy")] + meta("NC-RET", "2.0", "1 January 2026") + [
    (P, "This version replaces Return Policy version 1.0 (effective 1 January 2025)."),
    (H, "1. Return window"),
    (P, "Most products can be returned within 14 days of delivery. The return window starts on the delivery date shown in the tracking record."),
    (H, "2. Eligibility conditions"),
    (B, "The product must be unused and in its original packaging with all accessories, manuals and the invoice."),
    (B, "Return requests raised after the return window will be declined."),
    (H, "3. Items that cannot be returned"),
    (B, "Products marked as Final Sale, unless they are defective, damaged or the wrong item."),
    (B, "Software licence keys and other digital goods."),
    (B, "Personalised or engraved items."),
    (B, "Consumables such as batteries and cleaning kits once opened."),
    (PB,),
    (H, "4. Electronics"),
    (P, "Electronics (smartphones, laptops, audio products and wearables) follow the separate Electronics Policy, which has a 7-day return window and extra conditions for opened devices."),
    (H, "5. Promotional sales"),
    (P, "Products bought during promotional sale events such as Flash Sale or Mega Sale can be returned within the standard return window. "
        "Products marked Final Sale in a promotion can be returned only if they are defective, damaged or the wrong item was delivered. "
        "If a coupon was used, the refund is the amount actually paid."),
    (H, "6. How to return a product"),
    (P, "Open My Orders, select the product and choose Return. A courier will collect the product within 2 to 3 business days of approval."),
    (H, "7. Reverse pickup fee"),
    (P, "A reverse pickup fee of Rs. 99 is deducted from the refund for change-of-mind returns. Pickup is free when the product is defective, damaged or the wrong item was delivered."),
    (H, "8. Refund processing"),
    (P, "Refunds are processed within 3-5 business days after the returned product passes the quality check. See the Refund Policy for details."),
]

DOCS["electronics_policy.pdf"] = [(H, "NexaCart Electronics Policy")] + meta("NC-ELE", "1.0", "1 June 2025") + [
    (H, "1. Return window for electronics"),
    (P, "Smartphones, laptops, audio products and wearables can be returned within 7 days of delivery."),
    (H, "2. Sealed products"),
    (P, "Products with an intact manufacturer seal can be returned for change of mind within 7 days of delivery."),
    (H, "3. Opened or activated products"),
    (P, "Once the manufacturer seal is broken or the device has been activated, a return is accepted only if the product is defective (dead on arrival), "
        "damaged in transit, or the wrong item was delivered. A technician verifies the fault within 3 business days of pickup."),
    (PB,),
    (H, "4. Smartphones"),
    (B, "The IMEI number on the device must match the invoice."),
    (B, "Google or Apple account locks must be removed and the phone factory reset before pickup."),
    (H, "5. Laptops"),
    (B, "The serial number must match the invoice."),
    (B, "Return the laptop with the original box, charger and all accessories."),
    (B, "Laptops with physical damage or liquid damage are not eligible for return."),
    (H, "6. In-ear earphones and earbuds"),
    (P, "For hygiene reasons in-ear earphones and earbuds cannot be returned once the seal is broken, unless they are defective."),
    (H, "7. Reporting a defective product"),
    (P, "Report a defective or dead-on-arrival product within 7 days of delivery through My Orders. Reverse pickup is free and you can choose a replacement or a refund."),
    (H, "8. Accessories"),
    (P, "Chargers, cables and cases follow the standard Return Policy window."),
]

DOCS["refund_policy.pdf"] = [(H, "NexaCart Refund Policy")] + meta("NC-REF", "1.0", "1 June 2025") + [
    (H, "1. Refund processing time"),
    (P, "A refund is initiated within 3-5 business days after the returned product passes the quality check. The quality check is completed within 2 business days of the product reaching our warehouse."),
    (H, "2. Refund method and timelines"),
    (P, "Refunds go back to the original payment method."),
    (B, "UPI: 1 to 2 business days after the refund is initiated."),
    (B, "Credit and debit cards: 5 to 7 business days after the refund is initiated."),
    (B, "Net banking: 3 to 5 business days after the refund is initiated."),
    (B, "Cash on delivery orders: bank transfer within 3 to 5 business days after you share your bank details."),
    (B, "EMI orders: the refund goes back to the card and your bank may take up to 10 business days."),
    (PB,),
    (H, "3. Delivery charges"),
    (P, "The delivery fee (standard or express) is refunded in full when the return is because the product is defective, damaged or the wrong item, or when the order is cancelled before dispatch. "
        "The delivery fee is not refunded for change-of-mind returns. The express delivery fee is also refunded if we miss the promised delivery date."),
    (H, "4. Deductions and partial refunds"),
    (B, "If accessories are missing, the replacement cost of the accessory is deducted."),
    (B, "For change-of-mind returns the reverse pickup fee stated in the current Return Policy is deducted."),
    (H, "5. Order cancellation"),
    (P, "Orders can be cancelled before dispatch from My Orders. The full amount including delivery charges is refunded within 3-5 business days."),
]

DOCS["shipping_policy.pdf"] = [(H, "NexaCart Shipping Policy")] + meta("NC-SHP", "1.0", "1 June 2025") + [
    (H, "1. Delivery options and times"),
    (B, "Standard delivery takes 3-7 business days."),
    (B, "Express delivery takes 1-2 business days in Bhubaneswar, Cuttack, Kolkata, Delhi, Mumbai, Bengaluru, Chennai, Hyderabad and Pune."),
    (H, "2. Delivery charges"),
    (B, "Standard delivery is free on orders of Rs. 999 and above. Below Rs. 999 the standard delivery fee is Rs. 79."),
    (B, "Express delivery costs Rs. 199 per order."),
    (H, "3. Order processing"),
    (P, "Orders are dispatched within 24 hours on business days. You receive an SMS and email with a tracking link after dispatch."),
    (H, "4. Delivery attempts"),
    (P, "The courier makes up to 3 delivery attempts. After 3 failed attempts the order is returned to our warehouse and cancelled, and the refund follows the Refund Policy."),
    (PB,),
    (H, "5. Damaged or tampered packages"),
    (P, "If the package looks damaged or tampered with, refuse the delivery or report it within 48 hours of delivery with photos or an unboxing video."),
    (H, "6. Delivery days and addresses"),
    (P, "Deliveries are made Monday to Saturday and not on Sundays or national holidays. PO box addresses are not supported. Pin code serviceability is checked at checkout."),
]

DOCS["warranty_policy.pdf"] = [(H, "NexaCart Warranty Policy")] + meta("NC-WAR", "1.0", "1 June 2025") + [
    (H, "1. Manufacturer warranty periods"),
    (B, "Smartphones: 12 months."),
    (B, "Laptops: 12 months (laptop battery: 6 months)."),
    (B, "Smartwatches and other wearables: 12 months."),
    (B, "Audio products (headphones, earbuds, speakers): 6 months."),
    (B, "Chargers, cables and other accessories: 3 months."),
    (H, "2. What is not covered"),
    (P, "The warranty does not cover physical damage, liquid damage, unauthorised repairs or normal wear and tear."),
    (H, "3. How to make a warranty claim"),
    (P, "Keep your invoice and the product serial number or IMEI. Contact NexaCart support or the brand service centre. Repairs normally take 7-14 business days."),
    (H, "4. Replacement"),
    (P, "If the same defect cannot be fixed after 3 repair attempts, you are eligible for a replacement."),
    (H, "5. NexaCart Protect"),
    (P, "NexaCart Protect is an optional paid plan that adds 12 months of cover for manufacturing defects beyond the manufacturer warranty. "
        "It costs 9 percent of the product price and must be bought within 7 days of delivery. It does not cover accidental or liquid damage."),
]

DOCS["payment_faq.pdf"] = [(H, "NexaCart Payments FAQ")] + meta("NC-PAY", "1.0", "1 June 2025") + [
    (H, "1. Payment methods"),
    (P, "Which payment methods are accepted? We accept credit and debit cards (Visa, Mastercard, RuPay), UPI, net banking, EMI and cash on delivery."),
    (H, "2. Cash on delivery"),
    (P, "Is cash on delivery available? Cash on delivery is available on orders up to Rs. 25,000 in serviceable pin codes. A non-refundable COD fee of Rs. 49 applies."),
    (H, "3. EMI options"),
    (P, "EMI is available on orders of Rs. 5,000 and above. No-cost EMI for 3, 6 or 9 months is available on selected HDFC, ICICI, SBI and Axis cards for orders of Rs. 10,000 and above. "
        "Standard EMI up to 24 months is also available, and interest is charged by the bank."),
    (H, "4. Failed transactions"),
    (P, "What if money was debited but my order was not confirmed? The amount is automatically refunded within 5-7 business days. "
        "If it has not been refunded after 7 days, contact support with your transaction ID."),
    (PB,),
    (H, "5. Payment security"),
    (P, "Payments are processed through a PCI-DSS compliant gateway. NexaCart does not store your card number."),
    (H, "6. Coupons"),
    (P, "Only one coupon code can be used per order."),
    (H, "7. Invoices"),
    (P, "A GST invoice is emailed when your order is dispatched and can be downloaded from My Orders."),
]

DOCS["customer_support_faq.pdf"] = [(H, "NexaCart Customer Support FAQ")] + meta("NC-FAQ", "1.0", "1 June 2025") + [
    (H, "Orders"),
    (P, "How do I track my order? Open My Orders and select the order. A tracking link is also sent by SMS and email after dispatch."),
    (P, "Can I cancel my order? You can cancel before dispatch from My Orders. After dispatch, refuse the delivery or return the product after delivery."),
    (P, "Can I change my delivery address? The address can be changed only before dispatch, by contacting support within 12 hours of placing the order."),
    (H, "Returns and refunds"),
    (P, "What is the return window? Most products have the window stated in the Return Policy (currently 14 days). Electronics have a separate 7-day window in the Electronics Policy."),
    (P, "My item arrived damaged or the wrong item arrived. What should I do? Report it within 48 hours through My Orders. Pickup is free and you can choose a replacement or a refund."),
    (P, "How long does a refund take? Refunds are initiated 3-5 business days after the returned product passes the quality check. See the Refund Policy for timelines by payment method."),
    (H, "Contact"),
    (P, "How do I contact support? Email support@nexacart.example, call 1800-000-0000 or use live chat, Monday to Saturday, 9:00 AM to 6:00 PM IST."),
]

DOCS["employee_handbook.pdf"] = [(H, "NexaCart Employee Handbook")] + meta("NC-HR", "1.0", "1 June 2025", "internal") + [
    (H, "1. Working hours"),
    (P, "Office roles work 9:30 AM to 6:30 PM, Monday to Friday. Support agents work in shifts, Monday to Saturday, according to the published roster."),
    (H, "2. Leave"),
    (B, "Casual leave: 12 days per year."),
    (B, "Sick leave: 10 days per year. A medical certificate is required for more than 2 consecutive days."),
    (B, "Earned leave: 15 days per year, accrued monthly."),
    (B, "Apply for leave in the HR portal at least 3 days in advance, except in emergencies."),
    (H, "3. Work from home"),
    (P, "Non-support roles can work from home up to 2 days per week with manager approval."),
    (H, "4. Expense reimbursement"),
    (P, "Submit expense claims within 30 days with receipts. Claims above Rs. 5,000 need manager approval and claims above Rs. 25,000 need approval from the Finance Head. "
        "Approved claims are paid with the next payroll."),
    (PB,),
    (H, "5. Support agent playbook"),
    (B, "Refunds above Rs. 10,000 require Team Lead approval before they are issued."),
    (B, "Goodwill exceptions to the return window of up to 3 extra days need Team Lead approval."),
    (B, "Escalate legal threats, consumer court notices and media queries to the Grievance Officer on the same day."),
    (B, "Never promise a delivery date that is not shown in the tracking record."),
    (H, "6. Data handling"),
    (P, "Never share customer data outside NexaCart systems and never take screenshots of customer records."),
]


def build(name: str, items: list, out: Path | None = None) -> Path:
    out = out or OUT
    out.mkdir(parents=True, exist_ok=True)
    ss = getSampleStyleSheet()
    title = ParagraphStyle("t", parent=ss["Title"], fontSize=20, leading=24, alignment=0, spaceAfter=6)
    head = ParagraphStyle("h", parent=ss["Heading2"], fontSize=13, leading=16, spaceBefore=12, spaceAfter=4, textColor=colors.HexColor("#1f2a44"))
    body = ParagraphStyle("p", parent=ss["BodyText"], fontSize=10.5, leading=15, spaceAfter=4)
    bullet = ParagraphStyle("b", parent=body, leftIndent=14, bulletIndent=2)
    story, first = [], True
    for it in items:
        kind = it[0]
        if kind == H:
            story.append(Paragraph(it[1], title if first else head))
            first = False
        elif kind == P:
            story.append(Paragraph(it[1], body))
        elif kind == B:
            story.append(Paragraph(it[1], bullet, bulletText="\u2022"))
        elif kind == PB:
            story.append(PageBreak())
    path = out / name
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=22 * mm, rightMargin=22 * mm, topMargin=20 * mm, bottomMargin=20 * mm,
                      title=name.replace(".pdf", ""), author="Pagely AI sample documents (fictional)").build(story)
    return path


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from template_packs import PACKS

    for n, items in DOCS.items():
        print("wrote", build(n, items))
    for pack, docs in PACKS.items():
        for n, items in docs.items():
            print("wrote", build(n, items, OUT.parent / "templates" / pack))
