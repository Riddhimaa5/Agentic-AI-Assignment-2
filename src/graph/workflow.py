"""Builds the real LangGraph workflow from the shared topology.

Human-in-the-loop: the `human_review` node calls LangGraph's interrupt(), which PAUSES the
run and saves its state in the checkpointer. The staff decision later resumes the very same
run with Command(resume=decision). Nothing is lost between the pause and the decision.
"""
from __future__ import annotations

from .nodes import Deps, make_nodes, make_routes
from .state import HelpdeskState
from .topology import CONDITIONAL_EDGES, END, START_NODE, STATIC_EDGES


def build_graph(deps: Deps, checkpointer=None):
    try:
        from langgraph.graph import START, StateGraph
    except ImportError as e:
        raise RuntimeError("Live mode needs LangGraph: pip install langgraph "
                           "(or set HELPDESK_MODE=offline for a dry run)") from e
    if checkpointer is None:
        try:
            from langgraph.checkpoint.memory import InMemorySaver as Saver
        except ImportError:                      # older releases
            from langgraph.checkpoint.memory import MemorySaver as Saver
        checkpointer = Saver()

    nodes, routes = make_nodes(deps), make_routes(deps.max_revisions)
    g = StateGraph(HelpdeskState)
    for name, fn in nodes.items():
        g.add_node(name, fn)
    g.add_edge(START, START_NODE)
    for src, dst in STATIC_EDGES.items():
        g.add_edge(src, dst)                     # END == "__end__" == langgraph.graph.END
    for src, (route_name, targets) in CONDITIONAL_EDGES.items():
        g.add_conditional_edges(src, routes[route_name], {t: t for t in targets})
    return g.compile(checkpointer=checkpointer)
