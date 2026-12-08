"""Runners: start a ticket, and resume it after the staff decision.

LangGraphRunner   the real thing (live mode)
OfflineRunner     runs the SAME node functions and the SAME topology in a plain loop. It exists
                  so the workflow logic can be tested without LangGraph installed. It is not a
                  substitute for the LangGraph run in your submission.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable

from .nodes import Deps, make_nodes, make_routes
from .state import REDUCERS
from .topology import CONDITIONAL_EDGES, END, START_NODE, STATIC_EDGES


@dataclass
class RunResult:
    status: str          # "done" | "waiting" (paused for a staff decision)
    state: dict


# ------------------------------------------------------------------ LangGraph
class LangGraphRunner:
    def __init__(self, deps: Deps, checkpointer=None):
        from langgraph.types import interrupt
        from .workflow import build_graph
        self.graph = build_graph(replace(deps, ask_human=interrupt), checkpointer)

    @staticmethod
    def _config(ticket_id: str) -> dict:
        return {"configurable": {"thread_id": ticket_id}}

    def _result(self, ticket_id: str) -> RunResult:
        snap = self.graph.get_state(self._config(ticket_id))
        return RunResult("waiting" if snap.next else "done", dict(snap.values))

    def start(self, ticket_id: str, initial: dict) -> RunResult:
        self.graph.invoke(initial, self._config(ticket_id))
        return self._result(ticket_id)

    def resume(self, ticket_id: str, decision: dict) -> RunResult:
        from langgraph.types import Command
        self.graph.invoke(Command(resume=decision), self._config(ticket_id))
        return self._result(ticket_id)


# -------------------------------------------------------------------- offline
class PauseForHuman(Exception):
    def __init__(self, payload: dict):
        self.payload = payload


class OfflineRunner:
    def __init__(self, deps: Deps):
        self._box: dict = {"decision": None}

        def ask_human(payload: dict) -> dict:
            if self._box["decision"] is None:
                raise PauseForHuman(payload)       # behaves like interrupt(): stop here
            decision, self._box["decision"] = self._box["decision"], None
            return decision

        self.nodes = make_nodes(replace(deps, ask_human=ask_human))
        self.routes = make_routes(deps.max_revisions)
        self._parked: dict[str, dict] = {}         # ticket_id -> state at the pause

    @staticmethod
    def _merge(state: dict, update: dict) -> dict:
        out = dict(state)
        for k, v in update.items():
            out[k] = REDUCERS[k](out.get(k, []), v) if k in REDUCERS else v
        return out

    def _run_from(self, ticket_id: str, state: dict, node: str) -> RunResult:
        while node != END:
            try:
                update = self.nodes[node](state)
            except PauseForHuman:
                self._parked[ticket_id] = state
                return RunResult("waiting", state)
            state = self._merge(state, update)
            if node in CONDITIONAL_EDGES:
                node = self.routes[CONDITIONAL_EDGES[node][0]](state)
            else:
                node = STATIC_EDGES[node]
        return RunResult("done", state)

    def start(self, ticket_id: str, initial: dict) -> RunResult:
        return self._run_from(ticket_id, dict(initial), START_NODE)

    def resume(self, ticket_id: str, decision: dict) -> RunResult:
        self._box["decision"] = decision
        return self._run_from(ticket_id, self._parked.pop(ticket_id), "human_review")
