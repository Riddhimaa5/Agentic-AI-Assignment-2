"""Shared state that flows through the workflow (LangGraph 'state')."""
from __future__ import annotations

import operator
from typing import Annotated, TypedDict


class HelpdeskState(TypedDict, total=False):
    ticket_id: str
    question: str
    student_email: str
    # retrieval
    passages: list[dict]
    retrieval_weak: bool
    retrieval_reason: str
    # specialist (A2A)
    specialist: dict
    specialist_error: str
    # drafting / review loop
    draft: str
    crew_verdict: dict | None
    review: dict
    drafts: int                     # how many drafts were produced (1 = first attempt)
    feedback: str                   # reviewer feedback for the next redraft
    # escalation / human decision
    escalation_reasons: list[str]
    pending_review: dict            # what the staff panel shows
    human: dict                     # staff decision: {decision, reviewer, note, answer?}
    # outcome
    status: str                     # auto_approved | approved | approved_edited | rejected
    final_answer: str
    approved_by: str
    trace: Annotated[list[str], operator.add]   # human-readable path through the graph


# How partial updates from a node are merged into the state. LangGraph reads the
# Annotated type above; the offline test-runner uses this table to do the same.
REDUCERS = {"trace": operator.add}
