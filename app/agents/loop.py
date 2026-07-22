"""
The shared tool-use loop every specialist agent runs on top of.

This is the actual "orchestration infrastructure" — deliberately hand-written
instead of pulled from a framework (Claude Agent SDK, LangGraph, etc.) so
there's real logic here to explain in an interview.

How Claude's tool use works, concretely:
  1. We send Claude a system prompt (its role), the conversation so far, and
     a list of tool *definitions* (name + JSON schema for the arguments —
     no actual code crosses the wire, just descriptions).
  2. Claude replies with either plain text, or a `tool_use` content block
     saying "call `get_recent_filings` with these arguments".
  3. WE run that Python function (Claude never executes anything itself),
     and send the return value back as a `tool_result` message.
  4. Claude sees the result and decides what to do next — call another
     tool, or call the special "submit" tool with its final structured
     answer.

This loop keeps going until step 4 hits the submit tool, or we hit
`max_turns` (a safety valve against an agent looping forever and burning
tokens on a stuck ticker/API).
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from anthropic import AsyncAnthropic

from app.agents.pricing import estimate_cost_usd

ToolHandler = Callable[..., Awaitable[Any]]


@dataclass
class AgentTool:
    """One tool an agent is allowed to call.

    `handler` is optional because the special "submit" tool (see
    `run_tool_agent`'s `submit_tool` argument) is never actually executed —
    its call is intercepted and its `input` becomes the agent's result.
    """

    name: str
    description: str
    input_schema: dict[str, Any]
    handler: ToolHandler | None = None

    def to_anthropic_schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }


@dataclass
class AgentRunResult:
    findings: dict[str, Any]
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    turns_used: int
    error: str | None = None

    @property
    def cost_usd(self) -> float:
        return estimate_cost_usd(self.model, self.input_tokens, self.output_tokens)


@dataclass
class _Usage:
    input_tokens: int = 0
    output_tokens: int = 0


async def run_tool_agent(
    client: AsyncAnthropic,
    model: str,
    system_prompt: str,
    user_message: str,
    tools: list[AgentTool],
    submit_tool: AgentTool,
    max_turns: int = 6,
    max_tokens: int = 2048,
) -> AgentRunResult:
    """
    Runs one agent's tool-use conversation to completion.

    `submit_tool` is special: it's the tool Claude calls to hand back its
    final structured answer. Its `handler` isn't actually invoked as a data
    fetch — we intercept the call and treat its `input` as the result.
    """
    started = time.monotonic()
    usage = _Usage()

    all_tools = [*tools, submit_tool]
    tool_by_name = {t.name: t for t in all_tools}
    anthropic_tools = [t.to_anthropic_schema() for t in all_tools]

    messages: list[dict[str, Any]] = [{"role": "user", "content": user_message}]

    for turn in range(1, max_turns + 1):
        response = await client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system_prompt,
            tools=anthropic_tools,
            messages=messages,
        )
        usage.input_tokens += response.usage.input_tokens
        usage.output_tokens += response.usage.output_tokens

        if response.stop_reason != "tool_use":
            # Claude answered in plain text instead of calling a tool.
            # Nudge it once instead of failing outright.
            messages.append({"role": "assistant", "content": response.content})
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"You must respond by calling the `{submit_tool.name}` tool "
                        "with your final structured findings, not plain text."
                    ),
                }
            )
            continue

        # Claude may bundle multiple tool calls in one turn. We execute all
        # of them, but a `submit_tool` call always ends the loop immediately.
        tool_use_blocks = [b for b in response.content if b.type == "tool_use"]
        tool_results: list[dict[str, Any]] = []

        for block in tool_use_blocks:
            if block.name == submit_tool.name:
                latency_ms = int((time.monotonic() - started) * 1000)
                return AgentRunResult(
                    findings=block.input,
                    model=model,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    latency_ms=latency_ms,
                    turns_used=turn,
                )

            tool = tool_by_name.get(block.name)
            if tool is None:
                result_content = f"Error: unknown tool '{block.name}'"
            else:
                try:
                    result = await tool.handler(**block.input)
                    result_content = result if isinstance(result, str) else _to_json(result)
                except Exception as exc:  # noqa: BLE001 — deliberately broad: any tool failure becomes visible to the agent, not a crash
                    result_content = f"Error calling {block.name}: {exc}"

            tool_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result_content,
                }
            )

        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": tool_results})

    # Ran out of turns without the agent submitting — surface as a failure
    # rather than silently returning nothing.
    latency_ms = int((time.monotonic() - started) * 1000)
    return AgentRunResult(
        findings={},
        model=model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        latency_ms=latency_ms,
        turns_used=max_turns,
        error=f"Agent did not call {submit_tool.name} within {max_turns} turns",
    )


def _to_json(value: Any) -> str:
    import json

    return json.dumps(value, default=str)
