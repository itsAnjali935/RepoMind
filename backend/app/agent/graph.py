"""LangGraph StateGraph compilation for RepoMind investigation workflow."""

from langgraph.graph import END, START, StateGraph

from app.agent.nodes import AgentDependencies, make_agent_nodes
from app.agent.state import InvestigationState


def build_investigation_graph(deps: AgentDependencies):
    """Build and compile the RepoMind LangGraph agent workflow."""
    nodes = make_agent_nodes(deps)

    graph = StateGraph(InvestigationState)
    graph.add_node("classify_request", nodes["classify_request"])
    graph.add_node("retrieve_code", nodes["retrieve_code"])
    graph.add_node("analyze_dependencies", nodes["analyze_dependencies"])
    graph.add_node("formulate_hypotheses", nodes["formulate_hypotheses"])
    graph.add_node("generate_answer", nodes["generate_answer"])
    graph.add_node("verify_evidence", nodes["verify_evidence"])

    graph.add_edge(START, "classify_request")
    graph.add_edge("classify_request", "retrieve_code")
    graph.add_edge("retrieve_code", "analyze_dependencies")
    graph.add_edge("analyze_dependencies", "formulate_hypotheses")
    graph.add_edge("formulate_hypotheses", "generate_answer")
    graph.add_edge("generate_answer", "verify_evidence")

    graph.add_conditional_edges(
        "verify_evidence",
        nodes["route_after_verification"],
        {
            "retry_retrieve": "retrieve_code",
            "finish": END,
        },
    )

    return graph.compile()
