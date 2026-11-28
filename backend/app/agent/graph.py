"""Customer support agent graph.

    START -> guard --(flagged)--> END
               |
               v
             agent <--> tools      (tool-calling loop)
               |
               v
              END

Conversation history lives in the app's `messages` table (queryable for the dashboard and
analytics), so this graph is stateless per request; the durable checkpointer is reserved for
long-running workflows such as refund approval.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from app.agent.guardrails import REFUSAL_MESSAGE, check_input
from app.agent.llm import build_tool_model
from app.agent.prompts import build_system_prompt
from app.agent.tools import CUSTOMER_TOOLS


class SupportState(MessagesState):
    guardrail_flag: str | None


def build_chat_graph() -> Any:
    model = build_tool_model(CUSTOMER_TOOLS)

    async def guard(state: SupportState) -> dict[str, Any]:
        last = state["messages"][-1]
        text = last.content if isinstance(last.content, str) else str(last.content)
        if isinstance(last, HumanMessage):
            result = check_input(text)
            if result.flagged:
                return {
                    "guardrail_flag": result.reason,
                    "messages": [AIMessage(content=REFUSAL_MESSAGE)],
                }
        return {"guardrail_flag": None}

    def after_guard(state: SupportState) -> str:
        return END if state.get("guardrail_flag") else "agent"

    async def agent(state: SupportState, config: RunnableConfig) -> dict[str, Any]:
        configurable = config.get("configurable") or {}
        system = SystemMessage(
            content=build_system_prompt(
                configurable.get("tenant_name", "our store"),
                configurable.get("tenant_settings") or {},
            )
        )
        response = await model.ainvoke([system, *state["messages"]], config)
        return {"messages": [response]}

    builder = StateGraph(SupportState)
    builder.add_node("guard", guard)
    builder.add_node("agent", agent)
    builder.add_node("tools", ToolNode(CUSTOMER_TOOLS))
    builder.add_edge(START, "guard")
    builder.add_conditional_edges("guard", after_guard, ["agent", END])
    builder.add_conditional_edges("agent", tools_condition, ["tools", END])
    builder.add_edge("tools", "agent")
    return builder.compile(name="support_agent")
