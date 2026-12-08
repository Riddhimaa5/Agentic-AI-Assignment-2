"""The workflow's wiring, defined ONCE.

Both the real LangGraph build (workflow.py) and the offline runner (runners.py) read this,
so the diagram, the real graph and the tests cannot drift apart.

    retrieve ─┬─ weak evidence ─▶ no_evidence ───────────────┐
              └─ ok ─▶ specialist(A2A) ─┬─ error ────────────┤
                                        └─ ok ─▶ draft ◀─┐   │
                                                  │      │fix│
                                                  ▼      │   │
                                                review ──┤   │
                                         pass,no flags   │   │
                                                  │      └───┤ not fixable / flags
                                                  ▼          ▼
                                              finalize ◀─ human_review ◀─ prepare_escalation
"""
END = "__end__"
START_NODE = "retrieve"

STATIC_EDGES = {
    "no_evidence": "prepare_escalation",
    "draft": "review",
    "prepare_escalation": "human_review",
    "human_review": "finalize",
    "finalize": END,
}

# node -> (name of routing function, possible targets)
CONDITIONAL_EDGES = {
    "retrieve": ("after_retrieve", ["no_evidence", "specialist"]),
    "specialist": ("after_specialist", ["draft", "prepare_escalation"]),
    "review": ("after_review", ["draft", "prepare_escalation", "finalize"]),
}
