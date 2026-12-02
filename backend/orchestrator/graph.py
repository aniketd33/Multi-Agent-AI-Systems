
from langgraph.graph import StateGraph, START, END

from .state import OrchestratorState
from .nodes import (
    document_node,
    extraction_node,
    red_flag_node,
)


def _document_route(state: OrchestratorState) -> str:
    """
    Decide whether the workflow should continue
    after Document Agent execution.
    """
    document_result = state.get("results", {}).get("document", {})

    if not document_result.get("success", False):
        return "stop"

    return "continue"


def build_orchestrator():
    """
    Build the mandatory sequential multi-agent workflow.

    Workflow:
        START
          |
        Document Agent
          |
        Check Document Result
          |
        Extraction Agent
          |
        Red Flag Agent
          |
         END

    If Document Agent fails, the workflow stops.
    Extraction and Red Flag failures are recorded,
    and the remaining workflow continues.
    """

    builder = StateGraph(OrchestratorState)

    # Register agent nodes
    builder.add_node("document", document_node)
    builder.add_node("extraction", extraction_node)
    builder.add_node("red_flag", red_flag_node)

    # Workflow entry
    builder.add_edge(START, "document")

    # Continue only if Document Agent succeeds
    builder.add_conditional_edges(
        "document",
        _document_route,
        {
            "continue": "extraction",
            "stop": END,
        },
    )

    # Mandatory sequential execution
    builder.add_edge("extraction", "red_flag")
    builder.add_edge("red_flag", END)

    return builder.compile()
