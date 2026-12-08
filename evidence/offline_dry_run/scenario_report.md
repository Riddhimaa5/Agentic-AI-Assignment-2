# Demo scenario report

- Generated: 2026-12-08T09:09:24
- Mode: **OFFLINE DRY RUN (rules-only, no LLM, no CrewAI) - NOT valid submission evidence**
- A2A specialist: http://localhost:9001
- n8n result webhook: (not configured)

| # | Scenario | Path | Final status | Ticket |
|---|---|---|---|---|
| S1 | Clean question, fully automatic | auto_approved -> auto_approved | PASS (auto_approved) | HD-3EBEBD62 |
| S2 | Conflict resolved automatically (newer notice explicitly supersedes) | auto_approved -> auto_approved | PASS (auto_approved) | HD-7E1A03C7 |
| S3 | UNRESOLVED conflict between circulars -> staff APPROVES | pending_approval -> approved | PASS (approved) | HD-B96148BD |
| S4 | Exceptional request with conflicting rules -> staff REJECTS the draft | pending_approval -> rejected | PASS (rejected) | HD-B81D55F9 |
| S5 | Missing evidence (no document states a supplementary exam fee) -> staff EDITS | pending_approval -> approved_edited | PASS (approved_edited) | HD-D949262E |
| S6 | Topic not covered by any document (hostel) -> holding reply approved by staff | pending_approval -> approved | PASS (approved) | HD-B3DADA1F |

## S1: Clean question, fully automatic
**Question:** What is the library fine per day?
**Ticket:** HD-3EBEBD62  |  **Final status:** auto_approved  |  **Approved by:** auto (all automated checks passed)

**Answer sent to student:** An overdue fine of Rs. 2 per day per book is charged for late return. [Library_Rules_2024.pdf, p.1, §2.2]

**Workflow trace:**
1. `retrieve: 5 passages, top=[Library_Rules_2024.pdf, p.1, §2.2], evidence ok`
1. `specialist(A2A): conflicts=['none'], exceptional=False, needs_human=False, mode=rules-only`
1. `draft #1 (offline crew)`
1. `review: PASS issues=['none'] fixable=True`
1. `finalize: auto_approved`

**Audit events:** submitted -> auto_approved -> n8n_notified

## S2: Conflict resolved automatically (newer notice explicitly supersedes)
**Question:** What is the late fee for paying tuition after the due date?
**Ticket:** HD-7E1A03C7  |  **Final status:** auto_approved  |  **Approved by:** auto (all automated checks passed)

**Answer sent to student:** The newer rule applies: FIN/NOT/2024-31 (issued 10 Oct 2024) states: With effect from the second instalment of 2024-25, a late fee of Rs. 150 per day shall be charged after the due date, up to a maximum of Rs. 3,000 per instalment. [Notice_Late_Fee_Revision_2024.pdf, p.1, §1.2] This replaces the earlier rule [Fee_Policy_2024.pdf, p.1, §2.1].

**Workflow trace:**
1. `retrieve: 5 passages, top=[Fee_Policy_2024.pdf, p.1, §2.1], evidence ok`
1. `specialist(A2A): conflicts=['resolved'], exceptional=False, needs_human=False, mode=rules-only`
1. `draft #1 (offline crew)`
1. `review: PASS issues=['none'] fixable=True`
1. `finalize: auto_approved`

**Audit events:** submitted -> auto_approved -> n8n_notified

## S3: UNRESOLVED conflict between circulars -> staff APPROVES
**Question:** What is the minimum attendance required for exams?
**Ticket:** HD-B96148BD  |  **Final status:** approved  |  **Approved by:** Dr. Rao (HoD)

**Why it needed a human:**
- Unresolved conflict between [Attendance_Regulations_2022.pdf, p.1, §1.1] and [Circular_ATT_2024_12.pdf, p.1, §1.1]: Circular_ATT_2024_12.pdf (issued 12 Aug 2024) changes the figure but says other provisions of the existing rules continue to apply. It never states that it replaces Attendance_Regulations_2022.pdf (issued 01 Aug 2022), so it is unclear which applies.

**Draft shown to staff:**
> The college documents give conflicting rules on this point. REG/ATT/2022 (issued 01 Aug 2022) states: A student must have a minimum of 75% attendance in each course (theory and laboratory counted separately) to be eligible to appear for the Semester End Examination (SEE). [Attendance_Regulations_2022.pdf, p.1, §1.1] ATT/2024/12 (issued 12 Aug 2024) states: With effect from the odd semester of 2024-25, the minimum attendance required to appear for the Semester End Examination shall be 70% in each course. [Circular_ATT_2024_12.pdf, p.1, §1.1] The newer document does not state that it replaces the older one, so the documents alone cannot settle which rule applies.

**Evidence retrieved:**
- [Attendance_Regulations_2022.pdf, p.1, §1.1] (issued 01 Aug 2022): A student must have a minimum of 75% attendance in each course (theory and laboratory counted separately) to be eligible to appear for the Semester End Examination (SEE).
- [Circular_ATT_2024_12.pdf, p.1, §1.1] (issued 12 Aug 2024): With effect from the odd semester of 2024-25, the minimum attendance required to appear for the Semester End Examination shall be 70% in each course.
- [Attendance_Regulations_2022.pdf, p.1, §1.2] (issued 01 Aug 2022): Attendance is computed as classes attended divided by classes held, from the first day of instruction to the last day of instruction as per the academic calendar.
- [Attendance_Regulations_2022.pdf, p.1, §1.3] (issued 01 Aug 2022): Students representing the college in authorised sports, cultural or technical events are granted on-duty attendance, which is counted as present, subject to a maximum of 10% of classes held.
- [Examination_Rules_2024.pdf, p.2, §3.2] (issued 01 Aug 2024): A minimum of 40% of CIE marks (20 out of 50) is required to be eligible to appear for the SEE.

**Staff decision note:** Checked with the Controller: both rules shown to the student for now.

**Answer sent to student:** The college documents give conflicting rules on this point. REG/ATT/2022 (issued 01 Aug 2022) states: A student must have a minimum of 75% attendance in each course (theory and laboratory counted separately) to be eligible to appear for the Semester End Examination (SEE). [Attendance_Regulations_2022.pdf, p.1, §1.1] ATT/2024/12 (issued 12 Aug 2024) states: With effect from the odd semester of 2024-25, the minimum attendance required to appear for the Semester End Examination shall be 70% in each course. [Circular_ATT_2024_12.pdf, p.1, §1.1] The newer document does not state that it replaces the older one, so the documents alone cannot settle which rule applies.

**Workflow trace:**
1. `retrieve: 5 passages, top=[Attendance_Regulations_2022.pdf, p.1, §1.1], evidence ok`
1. `specialist(A2A): conflicts=['unresolved'], exceptional=False, needs_human=True, mode=rules-only`
1. `draft #1 (offline crew)`
1. `review: PASS issues=['none'] fixable=True`
1. `escalate: 1 reason(s) -> waiting for staff decision`
1. `human_review: approve by Dr. Rao (HoD)`
1. `finalize: approved`

**Audit events:** submitted -> pending_approval -> staff_approve -> approved -> n8n_notified

## S4: Exceptional request with conflicting rules -> staff REJECTS the draft
**Question:** I have a medical certificate and 68% attendance, can I get condonation?
**Ticket:** HD-B81D55F9  |  **Final status:** rejected  |  **Approved by:** Dr. Rao (HoD)

**Why it needed a human:**
- Unresolved conflict between [Circular_ATT_2024_12.pdf, p.1, §1.2] and [Attendance_Regulations_2022.pdf, p.2, §2.1]: Circular_ATT_2024_12.pdf (issued 12 Aug 2024) changes the figure but says other provisions of the existing rules continue to apply. It never states that it replaces Attendance_Regulations_2022.pdf (issued 01 Aug 2022), so it is unclear which applies.
- Exceptional case: The request depends on discretionary approval ([Circular_ATT_2024_12.pdf, p.1, §1.2]: 'may apply').

**Draft shown to staff:**
> The college documents give conflicting rules on this point. ATT/2024/12 (issued 12 Aug 2024) states: Students with attendance between 60% and 69.99% may apply for condonation on medical grounds only, with supporting documents. [Circular_ATT_2024_12.pdf, p.1, §1.2] REG/ATT/2022 (issued 01 Aug 2022) states: A student with attendance between 65% and 74.99% in a course may apply to the Head of Department for condonation of shortage. [Attendance_Regulations_2022.pdf, p.2, §2.1] The newer document does not state that it replaces the older one, so the documents alone cannot settle which rule applies. This is a request that depends on discretionary approval, so staff will confirm the outcome.

**Evidence retrieved:**
- [Attendance_Regulations_2022.pdf, p.2, §2.2] (issued 01 Aug 2022): Condonation on medical grounds requires a certificate from a registered medical practitioner, submitted within 7 days of the student resuming classes.
- [Circular_ATT_2024_12.pdf, p.1, §1.2] (issued 12 Aug 2024): Students with attendance between 60% and 69.99% may apply for condonation on medical grounds only, with supporting documents.
- [Attendance_Regulations_2022.pdf, p.2, §2.1] (issued 01 Aug 2022): A student with attendance between 65% and 74.99% in a course may apply to the Head of Department for condonation of shortage.
- [Attendance_Regulations_2022.pdf, p.2, §2.3] (issued 01 Aug 2022): A condonation fee of Rs. 500 per course is payable at the time of application.
- [Attendance_Regulations_2022.pdf, p.2, §3.1] (issued 01 Aug 2022): A student with attendance below 65% in a course is not eligible for condonation and shall be detained in that course. The student must repeat the course in the next academic year.

**Staff decision note:** Draft cannot be sent: the applicable threshold (65% vs 60%) must be confirmed first.

**Answer sent to student:** (nothing - ticket rejected)

**Workflow trace:**
1. `retrieve: 5 passages, top=[Attendance_Regulations_2022.pdf, p.2, §2.2], evidence ok`
1. `specialist(A2A): conflicts=['unresolved'], exceptional=True, needs_human=True, mode=rules-only`
1. `draft #1 (offline crew)`
1. `review: PASS issues=['none'] fixable=True`
1. `escalate: 2 reason(s) -> waiting for staff decision`
1. `human_review: reject by Dr. Rao (HoD)`
1. `finalize: rejected`

**Audit events:** submitted -> pending_approval -> staff_reject -> rejected -> n8n_notified

## S5: Missing evidence (no document states a supplementary exam fee) -> staff EDITS
**Question:** What is the fee for a supplementary exam?
**Ticket:** HD-D949262E  |  **Final status:** approved_edited  |  **Approved by:** Exam Cell

**Why it needed a human:**
- Reviewer: No document states an amount for: supplementary.

**Draft shown to staff:**
> Supplementary examinations are conducted once a year, on dates notified by the Controller of Examinations. [Examination_Rules_2024.pdf, p.2, §4.4]

**Evidence retrieved:**
- [Examination_Rules_2024.pdf, p.2, §4.4] (issued 01 Aug 2024): Supplementary examinations are conducted once a year, on dates notified by the Controller of Examinations.
- [Examination_Rules_2024.pdf, p.2, §4.2] (issued 01 Aug 2024): The revaluation fee is Rs. 800 per paper. No refund is made if the marks remain unchanged.
- [Examination_Rules_2024.pdf, p.2, §4.3] (issued 01 Aug 2024): Laboratory courses and project work are not eligible for revaluation.
- [Examination_Rules_2024.pdf, p.2, §4.1] (issued 01 Aug 2024): A student may apply for revaluation of a theory paper within 7 days of the declaration of results, through the examination portal.
- [Notice_Late_Fee_Revision_2024.pdf, p.1, §1.3] (issued 10 Oct 2024): All other clauses of the Fee Payment Policy remain unchanged.

**Staff decision note:** Fee is not published in the documents.

**Answer sent to student:** The college documents do not state a fee for supplementary examinations. Please contact the Controller of Examinations' office for the current fee.

**Workflow trace:**
1. `retrieve: 5 passages, top=[Examination_Rules_2024.pdf, p.2, §4.4], evidence ok`
1. `specialist(A2A): conflicts=['none'], exceptional=False, needs_human=False, mode=rules-only`
1. `draft #1 (offline crew)`
1. `review: FAIL issues=['missing_specific'] fixable=False`
1. `escalate: 1 reason(s) -> waiting for staff decision`
1. `human_review: edit by Exam Cell`
1. `finalize: approved_edited`

**Audit events:** submitted -> pending_approval -> staff_edit -> approved_edited -> n8n_notified

## S6: Topic not covered by any document (hostel) -> holding reply approved by staff
**Question:** What are the hostel mess charges?
**Ticket:** HD-B3DADA1F  |  **Final status:** approved  |  **Approved by:** Front Office

**Why it needed a human:**
- Missing evidence: Documents never mention: hostel, mess.

**Draft shown to staff:**
> I could not find this in the college documents I have access to, so I cannot answer it reliably. I have passed your question to the college staff, who will get back to you.

**Evidence retrieved:**
- [Fee_Policy_2024.pdf, p.2, §3.1] (issued 01 Jul 2024): A student who withdraws before the start of instruction is eligible for a refund of the tuition fee less Rs. 5,000 as processing charges.
- [Fee_Policy_2024.pdf, p.1, §2.1] (issued 01 Jul 2024): A late fee of Rs. 100 per day is charged after the due date, up to a maximum of Rs. 2,000 per instalment.
- [Library_Rules_2024.pdf, p.1, §2.2] (issued 01 Aug 2024): An overdue fine of Rs. 2 per day per book is charged for late return.
- [Library_Rules_2024.pdf, p.2, §3.2] (issued 01 Aug 2024): For a damaged book, the member is charged up to the full cost of the book, as assessed by the Chief Librarian.
- [Notice_Late_Fee_Revision_2024.pdf, p.1, §1.2] (issued 10 Oct 2024): With effect from the second instalment of 2024-25, a late fee of Rs. 150 per day shall be charged after the due date, up to a maximum of Rs. 3,000 per instalment.

**Staff decision note:** Hostel office will reply.

**Answer sent to student:** I could not find this in the college documents I have access to, so I cannot answer it reliably. I have passed your question to the college staff, who will get back to you.

**Workflow trace:**
1. `retrieve: 5 passages, top=[Fee_Policy_2024.pdf, p.2, §3.1], WEAK evidence`
1. `no_evidence: holding reply prepared, specialist and drafting skipped`
1. `escalate: 1 reason(s) -> waiting for staff decision`
1. `human_review: approve by Front Office`
1. `finalize: approved`

**Audit events:** submitted -> pending_approval -> staff_approve -> approved -> n8n_notified

## Email verification
Run for each emailed ticket, then add a screenshot of the inbox:
```
python scripts/verify_email.py HD-3EBEBD62
python scripts/verify_email.py HD-7E1A03C7
python scripts/verify_email.py HD-B96148BD
python scripts/verify_email.py HD-D949262E
python scripts/verify_email.py HD-B3DADA1F
```
