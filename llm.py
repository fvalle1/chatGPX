"""Thin wrapper around chat.completions that always streams.

Some OpenAI-compatible servers (e.g. the local Apple Foundation Models
endpoint, model "system") reply with an SSE stream even when stream=False,
which breaks the SDK's non-streaming parser. Requesting stream=True and
assembling the chunks ourselves works with those *and* with regular providers
(OpenAI, Mistral, OpenRouter, ...).
"""

from dataclasses import dataclass, field

from openai import AsyncOpenAI


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class Completion:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str | None = None


async def complete(client: AsyncOpenAI, **kwargs) -> Completion:
    """Call client.chat.completions.create(stream=True, **kwargs) and merge
    the streamed deltas (text and tool calls) into a single Completion."""
    if not kwargs.get("tools"):
        kwargs.pop("tools", None)  # some servers reject tools=null / []
    stream = await client.chat.completions.create(stream=True, **kwargs)

    out = Completion()
    parts: list[str] = []
    calls: dict[int, dict] = {}
    async for chunk in stream:
        for choice in chunk.choices or []:
            delta = choice.delta
            if delta is not None:
                if delta.content:
                    parts.append(delta.content)
                for tc in delta.tool_calls or []:
                    idx = tc.index if tc.index is not None else len(calls)
                    acc = calls.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                    if tc.id:
                        acc["id"] = tc.id
                    if tc.function is not None:
                        if tc.function.name:
                            acc["name"] += tc.function.name
                        if tc.function.arguments:
                            acc["arguments"] += tc.function.arguments
            if choice.finish_reason:
                out.finish_reason = choice.finish_reason

    out.content = "".join(parts)
    out.tool_calls = [
        ToolCall(id=c["id"] or f"call_{i}", name=c["name"], arguments=c["arguments"])
        for i, c in sorted(calls.items())
        if c["name"]
    ]
    return out
