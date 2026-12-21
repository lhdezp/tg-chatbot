from __future__ import annotations

import json
import logging
from typing import Annotated, Any, TypedDict

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime

from app.agents.context import AgentContext
from app.agents.prompts import build_system_prompt
from app.agents.tools import build_tools
from app.llm.factory import get_chat_model

logger = logging.getLogger(__name__)


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


def trim_history(messages: list[AnyMessage], limit: int) -> list[AnyMessage]:
    """Keep the most recent messages, never starting with a dangling tool result."""
    trimmed = list(messages) if limit <= 0 or len(messages) <= limit else list(messages[-limit:])
    while trimmed:
        first = trimmed[0]
        if isinstance(first, ToolMessage):
            trimmed.pop(0)
        elif isinstance(first, AIMessage) and first.tool_calls:
            trimmed.pop(0)
        else:
            break
    return trimmed


async def _call_model(state: AgentState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    model = get_chat_model(ctx.model_config)
    tools = build_tools(ctx)
    runnable = model.bind_tools(tools) if tools else model
    history = trim_history(state["messages"], ctx.settings.max_history_messages)
    messages = [
        SystemMessage(content=build_system_prompt(has_documents=ctx.has_documents)),
        *history,
    ]
    response = await runnable.ainvoke(messages)
    return {"messages": [response]}


async def _run_tools(state: AgentState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    ctx = runtime.context
    last = state["messages"][-1]
    tools_by_name = {tool.name: tool for tool in build_tools(ctx)}
    outputs: list[ToolMessage] = []
    for call in last.tool_calls:
        name = str(call.get("name", ""))
        args = call.get("args") or {}
        tool = tools_by_name.get(name)
        try:
            if tool is None:
                raise ValueError(f"unknown tool '{name}'")
            result = await tool.ainvoke(args)
            content = (
                result
                if isinstance(result, str)
                else json.dumps(result, ensure_ascii=False, default=str)
            )
        except Exception as exc:  # noqa: BLE001 - tool errors are fed back to the model
            logger.warning("Tool %s failed: %s", name, exc)
            content = f"Tool error: {type(exc).__name__}: {exc}"
        outputs.append(
            ToolMessage(content=content, tool_call_id=str(call.get("id", "")), name=name)
        )
    return {"messages": outputs}


def _route_after_model(state: AgentState) -> str:
    last = state["messages"][-1]
    if isinstance(last, AIMessage) and last.tool_calls:
        return "tools"
    return "end"


def build_agent_graph(
    checkpointer: BaseCheckpointSaver | None = None,
) -> CompiledStateGraph:
    """Compile the single agent graph. Model and tools are resolved per request
    from the runtime context, so one graph serves every user."""
    builder = StateGraph(AgentState, context_schema=AgentContext)
    builder.add_node("assistant", _call_model)
    builder.add_node("tools", _run_tools)
    builder.add_edge(START, "assistant")
    builder.add_conditional_edges(
        "assistant", _route_after_model, {"tools": "tools", "end": END}
    )
    builder.add_edge("tools", "assistant")
    return builder.compile(checkpointer=checkpointer)
