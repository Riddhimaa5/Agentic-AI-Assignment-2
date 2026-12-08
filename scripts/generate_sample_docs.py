"""Generate the sample college documents used by the Campus Helpdesk Assistant.

The documents are fictional ("Greenfield Institute of Technology") and are written
with numbered clauses so that every retrieved passage can be cited as
[file, page, clause].

Planted on purpose, so the later agents have something real to handle:

  * CONFLICT  - Attendance_Regulations_2022.pdf says 75% minimum attendance,
                Circular_ATT_2024_12.pdf says 70% and never says it replaces
                the older rule (clause 1.3 is deliberately ambiguous).
  * RESOLVABLE CONFLICT - Notice_Late_Fee_Revision_2024.pdf explicitly says it
                supersedes Fee_Policy_2024.pdf clause 2.1, so the newer rule can be
                applied automatically (with both rules cited).
  * GAP       - Examination_Rules_2024.pdf mentions supplementary exams (4.4)
                but no document states their fee. Nothing at all covers hostel fees.
  * EXCEPTION - Fee_Policy_2024.pdf 4.1/4.2 (fee deferment for scholarship
                students) needs a human decision beyond 60 days.
  * CLEAN     - Library_Rules_2024.pdf has simple, unambiguous answers.

Run:  python scripts/generate_sample_docs.py
"""
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer)

OUT_DIR = Path(__file__).resolve().parent.parent / "docs"

# Each document: file name, title, meta line, and a list of sections.
# A section is (heading, [clauses], start_on_new_page)
DOCUMENTS = [
    {
        "file": "Attendance_Regulations_2022.pdf",
        "title": "Attendance Regulations, Academic Year 2022-23",
        "meta": "Ref: REG/ATT/2022 | Issued: 01 Aug 2022 | Issued by: Dean Academics",
        "sections": [
            ("SECTION 1. MINIMUM ATTENDANCE", [
                ("1.1", "A student must have a minimum of 75% attendance in each course "
                        "(theory and laboratory counted separately) to be eligible to appear "
                        "for the Semester End Examination (SEE)."),
                ("1.2", "Attendance is computed as classes attended divided by classes held, "
                        "from the first day of instruction to the last day of instruction as "
                        "per the academic calendar."),
                ("1.3", "Students representing the college in authorised sports, cultural or "
                        "technical events are granted on-duty attendance, which is counted as "
                        "present, subject to a maximum of 10% of classes held."),
            ], False),
            ("SECTION 2. CONDONATION OF SHORTAGE", [
                ("2.1", "A student with attendance between 65% and 74.99% in a course may "
                        "apply to the Head of Department for condonation of shortage."),
                ("2.2", "Condonation on medical grounds requires a certificate from a "
                        "registered medical practitioner, submitted within 7 days of the "
                        "student resuming classes."),
                ("2.3", "A condonation fee of Rs. 500 per course is payable at the time of "
                        "application."),
                ("2.4", "Condonation may be granted at most twice during the entire "
                        "programme. Approval rests with the Principal on the recommendation "
                        "of the Head of Department."),
            ], True),
            ("SECTION 3. DETENTION", [
                ("3.1", "A student with attendance below 65% in a course is not eligible "
                        "for condonation and shall be detained in that course. The student "
                        "must repeat the course in the next academic year."),
                ("3.2", "A detained student is not permitted to appear for the SEE in the "
                        "detained course."),
            ], False),
        ],
    },
    {
        "file": "Circular_ATT_2024_12.pdf",
        "title": "Circular No. ATT/2024/12: Revised Attendance Norms",
        "meta": "Ref: ATT/2024/12 | Issued: 12 Aug 2024 | Issued by: Office of the Controller",
        "sections": [
            ("SECTION 1. REVISED NORMS", [
                ("1.1", "With effect from the odd semester of 2024-25, the minimum "
                        "attendance required to appear for the Semester End Examination "
                        "shall be 70% in each course."),
                ("1.2", "Students with attendance between 60% and 69.99% may apply for "
                        "condonation on medical grounds only, with supporting documents."),
                ("1.3", "All other provisions of the existing Attendance Regulations "
                        "continue to apply."),
            ], False),
        ],
    },
    {
        "file": "Examination_Rules_2024.pdf",
        "title": "Examination Rules and Procedures, Academic Year 2024-25",
        "meta": "Ref: REG/EXM/2024 | Issued: 01 Aug 2024 | Issued by: Controller of Examinations",
        "sections": [
            ("SECTION 1. ELIGIBILITY AND HALL TICKETS", [
                ("1.1", "Hall tickets are issued only to students who satisfy the attendance "
                        "eligibility requirement and have cleared all college dues."),
                ("1.2", "Students must carry the college ID card and the hall ticket to every "
                        "examination. A student without an ID card may be allowed to write "
                        "the examination with written permission from the Controller of "
                        "Examinations on payment of a fine of Rs. 100."),
                ("1.3", "Students must report 20 minutes before the start of the examination. "
                        "Entry is not permitted after 30 minutes from the start time."),
            ], False),
            ("SECTION 2. CONDUCT IN THE EXAMINATION HALL", [
                ("2.1", "Mobile phones, smartwatches and any other electronic devices are "
                        "prohibited in the examination hall. Possession of such a device is "
                        "treated as malpractice."),
                ("2.2", "Malpractice cases are referred to the Malpractice Committee. "
                        "Penalties range from cancellation of the paper to debarment for up "
                        "to two semesters."),
            ], False),
            ("SECTION 3. INTERNAL ASSESSMENT AND PASSING", [
                ("3.1", "Each theory course carries 50 marks of Continuous Internal "
                        "Evaluation (CIE) and 50 marks in the SEE. A student must score at "
                        "least 35% in the SEE and 40% in aggregate of CIE and SEE to pass."),
                ("3.2", "A minimum of 40% of CIE marks (20 out of 50) is required to be "
                        "eligible to appear for the SEE."),
            ], True),
            ("SECTION 4. REVALUATION AND SUPPLEMENTARY EXAMINATIONS", [
                ("4.1", "A student may apply for revaluation of a theory paper within 7 days "
                        "of the declaration of results, through the examination portal."),
                ("4.2", "The revaluation fee is Rs. 800 per paper. No refund is made if the "
                        "marks remain unchanged."),
                ("4.3", "Laboratory courses and project work are not eligible for "
                        "revaluation."),
                ("4.4", "Supplementary examinations are conducted once a year, on dates "
                        "notified by the Controller of Examinations."),
            ], False),
        ],
    },
    {
        "file": "Fee_Policy_2024.pdf",
        "title": "Fee Payment Policy, Academic Year 2024-25",
        "meta": "Ref: FIN/FEE/2024 | Issued: 01 Jul 2024 | Issued by: Accounts Office",
        "sections": [
            ("SECTION 1. TUITION AND PAYMENT SCHEDULE", [
                ("1.1", "Tuition fee is payable in two instalments per academic year. The "
                        "first instalment is due by 15 August and the second by 15 January."),
                ("1.2", "Fees are paid through the college online payment portal or by demand "
                        "draft at the Accounts Office. Cash is not accepted."),
            ], False),
            ("SECTION 2. LATE PAYMENT", [
                ("2.1", "A late fee of Rs. 100 per day is charged after the due date, up to "
                        "a maximum of Rs. 2,000 per instalment."),
                ("2.2", "If fees remain unpaid 30 days after the due date, the student will "
                        "not be issued a hall ticket and may be removed from the rolls."),
            ], False),
            ("SECTION 3. REFUNDS", [
                ("3.1", "A student who withdraws before the start of instruction is eligible "
                        "for a refund of the tuition fee less Rs. 5,000 as processing "
                        "charges."),
                ("3.2", "No refund of tuition fee is made after instruction has commenced."),
                ("3.3", "Examination fees, condonation fees and revaluation fees are "
                        "non-refundable."),
            ], True),
            ("SECTION 4. SCHOLARSHIPS AND DEFERMENT", [
                ("4.1", "A student receiving a government scholarship may apply for deferment "
                        "of an instalment until the scholarship is disbursed, by submitting "
                        "a letter from the Scholarship Section."),
                ("4.2", "Deferment beyond 60 days requires the approval of the Principal."),
            ], False),
        ],
    },
    {
        "file": "Notice_Late_Fee_Revision_2024.pdf",
        "title": "Notice: Revision of Late Payment Fee",
        "meta": "Ref: FIN/NOT/2024-31 | Issued: 10 Oct 2024 | Issued by: Accounts Office",
        "sections": [
            ("SECTION 1. REVISED LATE FEE", [
                ("1.1", "This notice supersedes clause 2.1 of the Fee Payment Policy, "
                        "Academic Year 2024-25 (Ref: FIN/FEE/2024)."),
                ("1.2", "With effect from the second instalment of 2024-25, a late fee of "
                        "Rs. 150 per day shall be charged after the due date, up to a "
                        "maximum of Rs. 3,000 per instalment."),
                ("1.3", "All other clauses of the Fee Payment Policy remain unchanged."),
            ], False),
        ],
    },
    {
        "file": "Library_Rules_2024.pdf",
        "title": "Central Library Rules, Academic Year 2024-25",
        "meta": "Ref: LIB/RULES/2024 | Issued: 01 Aug 2024 | Issued by: Chief Librarian",
        "sections": [
            ("SECTION 1. MEMBERSHIP AND BORROWING", [
                ("1.1", "Every student is entitled to library membership on presenting the "
                        "college ID card."),
                ("1.2", "Undergraduate students may borrow up to 4 books at a time for 14 "
                        "days. Postgraduate students may borrow up to 6 books at a time for "
                        "21 days."),
                ("1.3", "Reference books, journals and project reports are for in-library "
                        "use only and cannot be issued."),
            ], False),
            ("SECTION 2. RENEWALS AND FINES", [
                ("2.1", "A book may be renewed once for a further 14 days, provided no other "
                        "member has reserved it."),
                ("2.2", "An overdue fine of Rs. 2 per day per book is charged for late "
                        "return."),
            ], False),
            ("SECTION 3. LOST OR DAMAGED BOOKS", [
                ("3.1", "A member who loses a book must replace it with the same edition or "
                        "pay its current cost plus a processing charge of Rs. 200."),
                ("3.2", "For a damaged book, the member is charged up to the full cost of "
                        "the book, as assessed by the Chief Librarian."),
            ], True),
            ("SECTION 4. TIMINGS", [
                ("4.1", "The library is open from 8:30 AM to 8:00 PM, Monday to Saturday. "
                        "During examination periods it remains open until 10:00 PM."),
                ("4.2", "The library is closed on Sundays and public holidays."),
            ], False),
        ],
    },
]


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.drawCentredString(A4[0] / 2, 1.2 * cm, f"Page {doc.page}")
    canvas.restoreState()


def build_pdf(spec: dict) -> Path:
    styles = getSampleStyleSheet()
    title = ParagraphStyle("T", parent=styles["Title"], fontSize=15, leading=19, spaceAfter=4)
    meta = ParagraphStyle("M", parent=styles["Normal"], fontSize=8.5, leading=11,
                          textColor="#444444", spaceAfter=14)
    head = ParagraphStyle("H", parent=styles["Heading2"], fontSize=11.5, spaceBefore=10,
                          spaceAfter=6)
    body = ParagraphStyle("B", parent=styles["Normal"], fontSize=10.5, leading=15, spaceAfter=7)

    story = [Paragraph(spec["title"], title), Paragraph(spec["meta"], meta)]
    for heading, clauses, new_page in spec["sections"]:
        if new_page:
            story.append(PageBreak())
        story.append(Paragraph(heading, head))
        for number, text in clauses:
            # KeepTogether stops a clause being split across two pages, which keeps
            # page citations unambiguous.
            story.append(KeepTogether([Paragraph(f"{number} {text}", body)]))
        story.append(Spacer(1, 4))

    path = OUT_DIR / spec["file"]
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2.5 * cm, rightMargin=2.5 * cm,
                      topMargin=2.5 * cm, bottomMargin=2.2 * cm,
                      title=spec["title"], author="Greenfield Institute of Technology"
                      ).build(story, onFirstPage=_footer, onLaterPages=_footer)
    return path


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for spec in DOCUMENTS:
        print("wrote", build_pdf(spec))
