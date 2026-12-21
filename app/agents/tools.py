from __future__ import annotations

import ast
import asyncio
import logging
import math
import operator
import re
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx
from langchain_core.tools import BaseTool, tool

from app.agents.context import AgentContext

logger = logging.getLogger(__name__)

_USER_AGENT = "Mozilla/5.0 (compatible; tg-chatbot/0.2; +https://telegram.org)"
_MAX_FETCH_BYTES = 1_500_000
_MAX_FETCH_CHARS = 8000


# --- calculator -----------------------------------------------------------------

_EXPRESSION_LIMIT = 200
_POW_EXPONENT_LIMIT = 100

_CONSTANTS: dict[str, float] = {"pi": math.pi, "e": math.e}
_FUNCTIONS: dict[str, object] = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
}
_BINARY_OPS: dict[type[ast.operator], object] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}


def _eval_node(node: ast.AST) -> float | int:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in _CONSTANTS:
            return _CONSTANTS[node.id]
        raise ValueError(f"unknown name '{node.id}'")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        operand = _eval_node(node.operand)
        return operand if isinstance(node.op, ast.UAdd) else -operand
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow):
            if abs(right) > _POW_EXPONENT_LIMIT:
                raise ValueError("exponent too large")
            return left**right
        operation = _BINARY_OPS.get(type(node.op))
        if operation is None:
            raise ValueError("unsupported operator")
        return operation(left, right)  # type: ignore[operator]
    if isinstance(node, ast.Call):
        if (
            not isinstance(node.func, ast.Name)
            or node.func.id not in _FUNCTIONS
            or node.keywords
            or len(node.args) != 1
        ):
            raise ValueError("unsupported function call")
        return _FUNCTIONS[node.func.id](_eval_node(node.args[0]))  # type: ignore[operator]
    raise ValueError("unsupported expression")


@tool
async def calculator(expression: str) -> str:
    """Evaluate an arithmetic expression. Supports numbers, parentheses, + - * / // % **,
    and the functions sqrt, sin, cos, tan, log, log10, exp, abs, round, floor, ceil."""
    if len(expression) > _EXPRESSION_LIMIT:
        return "Error: expression is too long."
    try:
        tree = ast.parse(expression, mode="eval")
        result = _eval_node(tree.body)
    except (SyntaxError, ValueError, TypeError, ZeroDivisionError, OverflowError) as exc:
        return f"Error: {exc}"
    if isinstance(result, float):
        if result != result or result in (float("inf"), float("-inf")):
            return "Error: result is not a finite number."
        if result.is_integer():
            return f"{int(result)}"
        return f"{result:.10g}"
    return str(result)


# --- datetime -------------------------------------------------------------------


@tool
async def current_datetime() -> str:
    """Return the current UTC date, time and weekday."""
    now = datetime.now(UTC)
    return now.strftime("%Y-%m-%d %H:%M UTC (%A)")


# --- fetch_url ------------------------------------------------------------------


class _HTMLTextExtractor(HTMLParser):
    _SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "head"}
    _BLOCK_TAGS = {
        "p", "div", "br", "li", "tr", "td", "th", "section", "article",
        "header", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "blockquote",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1
        elif tag in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self._parts.append(data)

    def get_text(self) -> str:
        return "".join(self._parts)


def _html_to_text(html: str) -> str:
    parser = _HTMLTextExtractor()
    try:
        parser.feed(html)
    except Exception:  # noqa: BLE001 - malformed HTML should not fail the tool
        return html
    return parser.get_text()


@tool
async def fetch_url(url: str) -> str:
    """Fetch a web page and return its readable text content (truncated)."""
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return "Error: only http:// and https:// URLs are supported."

    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(20.0),
            headers={"User-Agent": _USER_AGENT},
        ) as client:
            async with client.stream("GET", url) as response:
                if response.status_code >= 400:
                    return f"Error: the page returned HTTP {response.status_code}."
                content_type = response.headers.get("content-type", "")
                encoding = response.encoding or "utf-8"
                buffer = bytearray()
                async for chunk in response.aiter_bytes():
                    buffer.extend(chunk)
                    if len(buffer) >= _MAX_FETCH_BYTES:
                        break
    except httpx.HTTPError as exc:
        logger.info("fetch_url failed for %s: %s", url, exc)
        return f"Error: could not fetch the URL ({type(exc).__name__})."

    raw = bytes(buffer).decode(encoding, errors="replace")
    if "html" in content_type.lower() or raw.lstrip().lower().startswith(("<!doctype html", "<html")):
        text = _html_to_text(raw)
    else:
        text = raw
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return "Error: the page has no readable text content."
    return f"Content of {url}:\n\n{text[:_MAX_FETCH_CHARS]}"


# --- web_search -----------------------------------------------------------------


def _ddg_search(query: str, max_results: int) -> list[dict]:
    from ddgs import DDGS

    return list(DDGS().text(query, max_results=max_results))


@tool
async def web_search(query: str, max_results: int = 5) -> str:
    """Search the web and return the top results with title, URL and snippet."""
    max_results = max(1, min(int(max_results), 10))
    try:
        results = await asyncio.to_thread(_ddg_search, query, max_results)
    except Exception as exc:  # noqa: BLE001 - network/backends fail in many ways
        logger.warning("web_search failed: %s", exc)
        return f"Error: web search failed ({type(exc).__name__})."
    if not results:
        return "No results found."
    lines: list[str] = []
    for index, item in enumerate(results, start=1):
        title = str(item.get("title", "")).strip()
        href = str(item.get("href", "")).strip()
        body = str(item.get("body", "")).strip()
        lines.append(f"{index}. {title}\n{href}\n{body}")
    return "\n\n".join(lines)


# --- document search (per-user RAG) ---------------------------------------------


def _make_rag_tool(ctx: AgentContext) -> BaseTool:
    @tool
    async def search_documents(query: str) -> str:
        """Search the user's uploaded documents for passages relevant to the query."""
        async with ctx.db.session() as session:
            matches = await ctx.rag.search(
                session,
                user_id=ctx.user_id,
                query=query,
                limit=ctx.settings.rag_top_k,
                min_score=ctx.settings.rag_min_score,
            )
        if not matches:
            return "No relevant passages were found in the user's documents."
        parts = [
            f"[{index}] {match.filename} (relevance {match.score:.2f})\n{match.content}"
            for index, match in enumerate(matches, start=1)
        ]
        return "\n\n".join(parts)

    return search_documents


def build_tools(ctx: AgentContext) -> list[BaseTool]:
    """Tools available to the agent for one request."""
    tools: list[BaseTool] = [web_search, fetch_url, calculator, current_datetime]
    if ctx.has_documents:
        tools.append(_make_rag_tool(ctx))
    return tools
