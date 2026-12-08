"""Agents #1 and #2: the Student Enquiry Agent and the Response Reviewer, as a CrewAI crew.

One crew run = three sequential tasks, i.e. the two agents genuinely collaborate:
    1. Enquiry Agent   drafts a student-facing answer from the evidence + specialist ruling
    2. Reviewer Agent  critiques that draft (grounding, citations, conflict handling)
    3. Enquiry Agent   produces the final answer, fixing whatever the Reviewer raised

The LangGraph workflow then applies the deterministic gate (analysis/review_logic.py) to
the crew's final answer, so an LLM slip can never reach a student.

Two implementations share one interface `run(question, passages, specialist, feedback)`:
    CrewAICrew    live mode: real CrewAI agents + Gemini/Ollama
    OfflineCrew   offline mode: deterministic stand-in, for plumbing tests only
"""
from __future__ import annotations

from ..config import Settings, get_settings
from ..llm import extract_json


class OfflineCrew:
    """No LLM. The 'draft' is the specialist's deterministic, cited ruling."""
    name = "offline"

    def run(self, question: str, passages: list[dict], specialist: dict, feedback: str = "") -> dict:
        return {"draft": specialist["ruling"], "crew_verdict": None}


class CrewAICrew:
    name = "crewai"

    def __init__(self, settings: Settings | None = None):
        s = settings or get_settings()
        try:
            from crewai import LLM
        except ImportError as e:  # explicit failure: live mode must really use CrewAI
            raise RuntimeError("Live mode needs CrewAI: pip install crewai  "
                               "(or set HELPDESK_MODE=offline for a dry run)") from e
        if s.llm_provider == "gemini":
            self.llm = LLM(model=f"gemini/{s.llm_model}", api_key=s.gemini_api_key, temperature=0.1)
        elif s.llm_provider == "ollama":
            self.llm = LLM(model=f"ollama/{s.llm_model}", base_url=s.ollama_url, temperature=0.1)
        else:
            raise RuntimeError(f"Unsupported LLM_PROVIDER for CrewAI: {s.llm_provider}")

    def run(self, question: str, passages: list[dict], specialist: dict, feedback: str = "") -> dict:
        from crewai import Agent, Crew, Process, Task

        evidence = "\n".join(f"{p['citation']} (issued {p['issued']}): {p['text']}" for p in passages)
        findings = (f"Specialist ruling (already cited): {specialist['ruling']}\n"
                    f"Unresolved conflicts: {[c for c in specialist['conflicts'] if c['status'] == 'unresolved']}\n"
                    f"Superseded (replaced) rules: {specialist['superseded']}\n"
                    f"Needs staff approval: {specialist['needs_human']}")
        redo = f"\nA previous attempt was REJECTED for these reasons, fix them:\n{feedback}\n" if feedback else ""

        enquiry = Agent(
            role="Student Enquiry Agent",
            goal="Answer a student's question accurately, using only the college documents provided.",
            backstory="You work at a college helpdesk. You never guess: every fact you state comes "
                      "from a provided passage and carries its citation tag.",
            llm=self.llm, allow_delegation=False, verbose=False)
        reviewer = Agent(
            role="Response Reviewer",
            goal="Reject any answer that contains a claim not supported by the cited passage.",
            backstory="You audit helpdesk answers. You check every number against its citation, "
                      "that conflicting rules are disclosed, and that superseded rules are not "
                      "presented as current.",
            llm=self.llm, allow_delegation=False, verbose=False)

        draft_task = Task(
            description=(f"Student question: {question}\n\nEvidence passages:\n{evidence}\n\n{findings}\n{redo}\n"
                         "Write a short, friendly answer (max 120 words). Rules: use ONLY the evidence; "
                         "copy citation tags exactly as written, directly after the sentence they support; "
                         "never state a number that is not in a cited passage; if rules conflict and the "
                         "conflict is unresolved, present both rules with their citations and say staff "
                         "will confirm; if the evidence does not state what was asked, say so; do not "
                         "invent a fee or deadline."),
            expected_output="A short plain-text answer with citation tags.",
            agent=enquiry)
        review_task = Task(
            description=("Review the draft answer against the evidence passages above. Reply with a JSON "
                         "object only, with the keys approved (true or false) and issues (a list of short "
                         "strings, empty if approved). Reject if any number or claim is not in the cited "
                         "passage, a citation is missing or invented, an unresolved conflict is hidden, or a "
                         "replaced rule is presented as current."),
            expected_output="A JSON object with approved and issues.",
            agent=reviewer, context=[draft_task])
        final_task = Task(
            description=("Produce the final answer. If the reviewer raised issues, fix them; otherwise "
                         "return the draft unchanged. Output ONLY the answer text, with citation tags."),
            expected_output="The final plain-text answer with citation tags.",
            agent=enquiry, context=[draft_task, review_task])

        Crew(agents=[enquiry, reviewer], tasks=[draft_task, review_task, final_task],
             process=Process.sequential, verbose=False).kickoff()

        try:
            verdict = extract_json(review_task.output.raw)
        except (ValueError, AttributeError):
            verdict = None
        return {"draft": final_task.output.raw.strip(), "crew_verdict": verdict}


def make_crew(settings: Settings | None = None):
    s = settings or get_settings()
    return OfflineCrew() if s.offline else CrewAICrew(s)
