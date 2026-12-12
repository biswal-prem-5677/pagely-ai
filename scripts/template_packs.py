"""Content for the industry solution packs (all organisations and facts are fictional).

Each pack is written to templates/<pack>/*.pdf by scripts/make_sample_docs.py.
Items: ('h', heading) ('p', paragraph) ('b', bullet) ('pb',) page break.
"""
H, P, B, PB = "h", "p", "b", "pb"


def meta(pid, version, effective, audience="customer", review_by="31 December 2027"):
    out = [(P, f"Policy ID: {pid}"), (P, f"Version: {version}"), (P, f"Effective date: {effective}")]
    if review_by:
        out.append((P, f"Review by: {review_by}"))
    out.append((P, f"Audience: {audience}"))
    return out


PACKS: dict[str, dict[str, list]] = {}

# ---------------------------------------------------------------- HR helpdesk (Kestrel Labs)
PACKS["hr"] = {
    "leave_policy_2025.pdf": [(H, "Kestrel Labs Leave Policy")] + meta("KL-LV", "1.0", "1 April 2025", "internal", review_by=None) + [
        (H, "1. Leave entitlements"),
        (B, "Earned leave: 15 days per year."),
        (B, "Casual leave: 8 days per year."),
        (B, "Sick leave: 10 days per year."),
        (B, "Parental leave: 16 weeks for the birth parent."),
        (H, "2. Carry forward"),
        (P, "Up to 20 days of earned leave can be carried forward to the next year."),
        (H, "3. Applying for leave"),
        (P, "Apply for leave in the HR portal at least 3 working days in advance."),
    ],
    "leave_policy_2026.pdf": [(H, "Kestrel Labs Leave Policy")] + meta("KL-LV", "2.0", "1 April 2026", "internal", "31 March 2027") + [
        (P, "This version replaces Leave Policy version 1.0 (effective 1 April 2025)."),
        (H, "1. Leave entitlements"),
        (B, "Earned leave: 18 days per year."),
        (B, "Casual leave: 8 days per year."),
        (B, "Sick leave: 10 days per year. A medical certificate is required for more than 2 consecutive days."),
        (B, "Parental leave: 26 weeks for the birth parent and 2 weeks for the other parent."),
        (H, "2. Carry forward and encashment"),
        (P, "Up to 30 days of earned leave can be carried forward. Earned leave above the carry-forward limit is encashed at the end of the year."),
        (H, "3. Applying for leave"),
        (P, "Apply for leave in the HR portal. Leave of 3 or more consecutive days needs at least 5 working days notice."),
    ],
    "reimbursement_policy.pdf": [(H, "Kestrel Labs Expense Reimbursement Policy")] + meta("KL-EXP", "1.0", "1 January 2026", "internal") + [
        (H, "1. Submitting a claim"),
        (P, "Submit claims within 30 days of the expense. Receipts are required for every item above Rs. 500."),
        (H, "2. Travel limits"),
        (B, "Flights: economy class only."),
        (B, "Hotels: up to Rs. 6,000 per night in metro cities and Rs. 4,000 per night elsewhere."),
        (B, "Meals while travelling: up to Rs. 1,200 per day."),
        (H, "3. Approvals"),
        (B, "Claims up to Rs. 10,000 need manager approval."),
        (B, "Claims above Rs. 10,000 and up to Rs. 50,000 need department head approval."),
        (B, "Claims above Rs. 50,000 need Finance Head approval."),
        (H, "4. Payment"),
        (P, "Claims approved by the 15th are paid in the same month's payroll; later claims are paid the following month. Alcohol and personal expenses are not reimbursed."),
    ],
    "onboarding_guide.pdf": [(H, "Kestrel Labs Onboarding Guide")] + meta("KL-ONB", "1.0", "1 January 2026", "internal") + [
        (H, "1. Your first day"),
        (B, "Collect your ID card from the Security Desk at 10:00 AM."),
        (B, "Collect your laptop from the IT Helpdesk. Your accounts are activated within 4 hours of joining."),
        (B, "You are assigned a buddy who helps you for the first month."),
        (H, "2. First two weeks"),
        (P, "Complete the Information Security Awareness training (2 hours) and the Workplace Conduct training (1 hour) within your first 2 weeks."),
        (H, "3. Benefits and payroll"),
        (P, "Enrol in the company health insurance within 30 days of joining; otherwise cover starts at the next enrolment window. Salary is credited on the last working day of each month."),
        (H, "4. Working pattern"),
        (P, "Office hours are 9:30 AM to 6:30 PM, Monday to Friday. Work from home for up to 2 days per week is available after the 6-month probation period."),
    ],
}

# ---------------------------------------------------------------- University helpdesk (Riverbend Institute of Technology)
PACKS["university"] = {
    "academic_regulations.pdf": [(H, "Riverbend Institute of Technology Academic Regulations")] + meta("RIT-ACR", "1.0", "1 July 2025") + [
        (H, "1. Attendance"),
        (P, "A student needs at least 75 percent attendance in each course to be eligible for the end-semester examination."),
        (P, "Attendance between 65 and 74 percent can be condoned once per semester with a medical certificate and a condonation fee of Rs. 500 per course. Below 65 percent there is no condonation and the course must be repeated."),
        (H, "2. Passing and grades"),
        (P, "A student passes a course with at least 40 percent marks (grade D). Results are reported as a CGPA on a 10-point scale."),
        (PB,),
        (H, "3. Re-evaluation"),
        (P, "Apply for re-evaluation within 7 days of the result declaration. The fee is Rs. 1,000 per paper and the outcome is published within 15 days."),
        (H, "4. Supplementary examinations"),
        (P, "Supplementary examinations are held once a year in June. A student gets up to 3 supplementary attempts per course."),
        (H, "5. Examination conduct"),
        (P, "Reach the examination hall 30 minutes before the start. The college ID card is compulsory and mobile phones are prohibited in the hall."),
    ],
    "fees_and_scholarships.pdf": [(H, "Riverbend Fees and Scholarships")] + meta("RIT-FEE", "1.0", "1 June 2026", review_by="31 May 2027") + [
        (H, "1. Tuition fee"),
        (P, "The tuition fee is Rs. 62,500 per semester and is due within the first 15 days of the semester."),
        (H, "2. Late payment"),
        (P, "A late fee of Rs. 100 per day applies after the due date, capped at Rs. 1,500. Semester registration is held until the fee and late fee are paid."),
        (H, "3. Scholarships"),
        (B, "Merit scholarship: a 50 percent tuition waiver for students with a CGPA of 9.0 and above."),
        (B, "Need-based scholarship: a 25 percent tuition waiver for families with an annual income below Rs. 3,00,000."),
        (B, "Scholarship applications close on 31 August every year."),
        (H, "4. Refund on withdrawal"),
        (P, "A student who withdraws before classes begin gets a 100 percent fee refund. A withdrawal within 15 days of the start of classes gets 50 percent. No refund is given after that."),
    ],
    "exam_circular_nov2026_v1.pdf": [(H, "End-Semester Examination Circular")] + meta("RIT-EXC", "1.0", "1 October 2026", review_by=None) + [
        (H, "1. Schedule"),
        (P, "End-semester examinations begin on 2 December 2026. The timetable is published on the student portal."),
        (H, "2. Hall tickets"),
        (P, "Hall tickets are available on the student portal 7 days before the first examination."),
    ],
    "exam_circular_nov2026_v2.pdf": [(H, "End-Semester Examination Circular")] + meta("RIT-EXC", "2.0", "20 November 2026", review_by=None) + [
        (P, "This circular replaces version 1.0 because of a local holiday."),
        (H, "1. Schedule"),
        (P, "End-semester examinations begin on 9 December 2026. The timetable is published on the student portal."),
        (H, "2. Hall tickets"),
        (P, "Hall tickets are available on the student portal 7 days before the first examination."),
    ],
}

# ---------------------------------------------------------------- Hotel (Lotus Bay Resort)
PACKS["hotel"] = {
    "guest_policies.pdf": [(H, "Lotus Bay Resort Guest Policies")] + meta("LBR-GST", "1.0", "1 June 2026", review_by="31 May 2027") + [
        (H, "1. Check-in and check-out"),
        (B, "Check-in time is 2:00 PM and check-out time is 11:00 AM."),
        (B, "Early check-in from 10:00 AM is subject to availability and costs Rs. 1,000."),
        (B, "Late check-out until 3:00 PM is available at 50 percent of the room rate, subject to availability."),
        (H, "2. Guests and rooms"),
        (B, "Children under 6 stay free using existing bedding. An extra bed costs Rs. 1,500 per night."),
        (B, "Every adult guest must show a valid government photo ID at check-in."),
        (B, "Pets are not allowed. Smoking is permitted only in designated areas."),
    ],
    "cancellation_and_packages.pdf": [(H, "Lotus Bay Resort Cancellation and Packages")] + meta("LBR-CAN", "1.0", "1 June 2026", review_by="31 May 2027") + [
        (H, "1. Standard rate"),
        (P, "Free cancellation until 48 hours before check-in. Within 48 hours the first night is charged. A no-show is charged for the full stay."),
        (H, "2. Packages"),
        (B, "Advance Saver package: 15 percent discount; the booking is non-refundable and cannot be changed."),
        (B, "Honeymoon package: includes a candlelight dinner and room decoration; free cancellation until 7 days before check-in."),
        (H, "3. Peak season"),
        (P, "For stays between 20 December and 5 January, free cancellation until 14 days before check-in applies to all bookings except the Advance Saver package."),
        (H, "4. Refunds"),
        (P, "Refunds are returned to the original payment method within 7 business days."),
    ],
    "facilities_and_services.pdf": [(H, "Lotus Bay Resort Facilities and Services")] + meta("LBR-FAC", "1.0", "1 June 2026", review_by="31 May 2027") + [
        (H, "1. Dining"),
        (B, "Breakfast is served from 7:30 AM to 10:30 AM. It is included in Deluxe and Suite rooms and costs Rs. 450 per person for Standard rooms."),
        (B, "Room service is available 24 hours."),
        (H, "2. Leisure"),
        (B, "The swimming pool is open from 6:00 AM to 9:00 PM."),
        (B, "The spa is open from 10:00 AM to 8:00 PM by prior booking."),
        (H, "3. Services"),
        (B, "Airport transfer costs Rs. 1,800 each way; the airport is about 65 km from the resort."),
        (B, "Wi-Fi is free for all guests."),
        (B, "Laundry is returned the same day if handed over by 9:00 AM."),
    ],
}

# ---------------------------------------------------------------- SaaS documentation (TaskPilot)
PACKS["saas"] = {
    "install_guide_v4_2.pdf": [(H, "TaskPilot Installation Guide")] + meta("TP-INS", "4.2", "1 March 2026", review_by=None) + [
        (H, "1. Requirements"),
        (B, "Node.js 18 or later."),
        (B, "PostgreSQL 13 or later."),
        (B, "4 GB RAM minimum."),
        (H, "2. Installation"),
        (P, "Install with Docker Compose. The web interface listens on port 8080 by default. Set the DATABASE_URL variable in the taskpilot.env file."),
        (H, "3. First administrator"),
        (P, "Create the first administrator with the command taskpilot admin create."),
    ],
    "install_guide_v4_3.pdf": [(H, "TaskPilot Installation Guide")] + meta("TP-INS", "4.3", "1 June 2026") + [
        (P, "This guide replaces version 4.2."),
        (H, "1. Requirements"),
        (B, "Node.js 20 or later."),
        (B, "PostgreSQL 14 or later."),
        (B, "4 GB RAM minimum; 8 GB is recommended for more than 200 users."),
        (H, "2. Installation"),
        (P, "Install with Docker Compose. TLS is enabled by default and the web interface listens on port 8443. Set the DATABASE_URL variable in the taskpilot.env file."),
        (H, "3. First administrator"),
        (P, "Create the first administrator with the command taskpilot admin create."),
    ],
    "troubleshooting.pdf": [(H, "TaskPilot Troubleshooting Guide")] + meta("TP-TRB", "1.0", "1 June 2026") + [
        (H, "1. Error E-1001: Database connection refused"),
        (P, "Check that PostgreSQL is running and that the DATABASE_URL value is correct."),
        (H, "2. Error E-2040: License expired"),
        (P, "Renew the license under Billing and then License. TaskPilot stays read-only until the license is renewed."),
        (H, "3. Error E-3302: SSO redirect loop"),
        (P, "Make sure the callback URL in your identity provider is exactly https://your-host/auth/callback."),
        (H, "4. Slow dashboards"),
        (P, "Increase WORKER_CONCURRENCY from the default value of 4 to 8. Logs are written to /var/log/taskpilot."),
    ],
    "release_notes.pdf": [(H, "TaskPilot Release Notes")] + meta("TP-REL", "1.0", "1 June 2026") + [
        (H, "Version 4.3 (June 2026)"),
        (B, "API v1 has been removed. Use API v2."),
        (B, "TLS is now enabled by default."),
        (B, "Gantt export now supports PDF."),
        (H, "Version 4.2 (March 2026)"),
        (B, "Gantt charts were added to projects."),
        (B, "API v1 is deprecated and will be removed in version 4.3."),
    ],
}

# ---------------------------------------------------------------- Clinic administration (CityCare Clinic)
PACKS["clinic"] = {
    "appointments_and_hours.pdf": [(H, "CityCare Clinic Appointments and Hours")] + meta("CCC-APT", "1.0", "1 June 2026", review_by="31 May 2027") + [
        (H, "1. Outpatient hours"),
        (P, "The outpatient department is open Monday to Saturday from 8:00 AM to 8:00 PM and is closed on Sundays."),
        (H, "2. Booking and walk-ins"),
        (P, "Book by phone or on the website. Walk-in patients are seen subject to availability."),
        (H, "3. Cancellation"),
        (P, "Appointments can be cancelled or rescheduled free of charge up to 4 hours before the appointment. A no-show fee of Rs. 200 applies."),
        (H, "4. Follow-up teleconsultation"),
        (P, "A follow-up teleconsultation is available within 14 days of the visit."),
    ],
    "documents_and_billing.pdf": [(H, "CityCare Clinic Documents and Billing")] + meta("CCC-DOC", "1.0", "1 June 2026", review_by="31 May 2027") + [
        (H, "1. What to bring"),
        (P, "Bring a photo ID, your previous prescriptions and reports, and your insurance card if you have one."),
        (H, "2. Cashless insurance"),
        (P, "Cashless treatment for planned procedures needs pre-authorisation from your insurer at least 24 hours before the procedure."),
        (H, "3. Reports"),
        (P, "Blood test reports are ready in 24 to 48 hours. Imaging reports are ready in 3 working days."),
        (H, "4. Medical records"),
        (P, "A copy of your medical records costs Rs. 100 per copy and is ready in 3 working days. Collect it in person with a photo ID."),
        (H, "5. Payment methods"),
        (P, "We accept cash, cards and UPI."),
    ],
    "preparation_instructions.pdf": [(H, "CityCare Clinic Test Preparation Instructions")] + meta("CCC-PRP", "1.0", "1 June 2026", review_by="31 May 2027") + [
        (P, "Follow these instructions as written. For any medical question, speak to your doctor."),
        (H, "1. Fasting blood tests"),
        (P, "For fasting blood glucose and lipid profile tests, fast for 8 to 12 hours before the test. Water is allowed. Sample collection is from 7:30 AM to 11:00 AM."),
        (H, "2. Abdominal ultrasound"),
        (P, "Do not eat for 6 hours before the scan and drink 1 litre of water one hour before it."),
    ],
}
