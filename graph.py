from __future__ import annotations

from typing import Annotated, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph

from config import Settings

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

SYSTEM_PROMPT = (
    "Eres un asistente útil. Respondes en español, de forma concisa y clara. "
    "Tienes memoria de la conversación, así que puedes referirte a mensajes anteriores."
)


class BotState(TypedDict):
    messages: Annotated[list, add_messages]


class BotGraph:
    def __init__(self, settings: Settings) -> None:
        self._model = ChatOpenAI(
            model=settings.openrouter_model,
            api_key=settings.openrouter_api_key,
            base_url=OPENROUTER_BASE_URL,
            default_headers={
                "HTTP-Referer": settings.openrouter_site_url,
                "X-Title": settings.openrouter_app_name,
            },
            max_tokens=1024,
        )
        self._graph: CompiledStateGraph | None = None

    def build(self, saver: AsyncPostgresSaver) -> CompiledStateGraph:
        graph = StateGraph(BotState)
        graph.add_node("assistant", self._call_model)
        graph.add_edge(START, "assistant")
        graph.add_edge("assistant", END)
        self._graph = graph.compile(checkpointer=saver)
        return self._graph

    @property
    def graph(self) -> CompiledStateGraph:
        if self._graph is None:
            raise RuntimeError("El grafo no ha sido construido. Llama a build() primero.")
        return self._graph

    @staticmethod
    def _thread_config(chat_id: int) -> dict:
        return {"configurable": {"thread_id": str(chat_id)}}

    async def _call_model(self, state: BotState) -> dict:
        messages = [SystemMessage(content=SYSTEM_PROMPT), *state["messages"]]
        response = await self._model.ainvoke(messages)
        return {"messages": [response]}

    async def has_conversation(self, chat_id: int) -> bool:
        snapshot = await self.graph.aget_state(self._thread_config(chat_id))
        messages = snapshot.values.get("messages") or []
        return any(isinstance(message, HumanMessage) for message in messages)

    async def invoke(self, chat_id: int, text: str) -> str:
        result = await self.graph.ainvoke(
            {"messages": [HumanMessage(content=text)]},
            config=self._thread_config(chat_id),
        )
        last = result["messages"][-1]
        content = last.content
        if isinstance(content, list):
            parts = [
                part.get("text", "") for part in content if isinstance(part, dict)
            ]
            content = "\n".join(part for part in parts if part)
        return content or "..."