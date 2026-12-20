"""A scripted stand-in for the LLM: same tools, same Activities, no API key.

The Worker uses it when AGENT_MODEL is "scripted" (tests, the playthrough, and a
Sandbox without an LLM key). It reads the last chat message and picks the tool a
real model would pick, so everything Temporal does is the same.
"""

import json
import re
from typing import Any

from agents import Model, ModelProvider, ModelResponse, Usage
from openai.types.responses import ResponseFunctionToolCall, ResponseOutputMessage, ResponseOutputText

# (pattern in the user's message, tool, arguments)
PLAYBOOK = [
    (r"\b500|crash|restart", "restart_service", {"service": "payments-api"}),
    (r"slow|scale", "scale_service", {"service": "search", "replicas": 12}),
    (r"corrupt|roll ?back|migration", "rollback_database", {"database": "orders-db", "snapshot": "06:00"}),
    (r"stale|flush", "flush_cache", {"cache": "price-cache"}),
    (r"resync|rotated", "resync_replica", {"replica": "replica-2"}),
    (r"replication|lag", "check", {"service": "orders-db"}),
]


def message(text: str) -> ModelResponse:
    out = ResponseOutputMessage(id="msg", role="assistant", status="completed", type="message",
                                content=[ResponseOutputText(text=text, annotations=[], type="output_text")])
    return ModelResponse(output=[out], usage=Usage(), response_id=None)


def tool_call(name: str, args: dict, n: int) -> ModelResponse:
    call = ResponseFunctionToolCall(arguments=json.dumps(args), call_id=f"call-{n}", name=name,
                                    type="function_call", id=f"fc-{n}", status="completed")
    return ModelResponse(output=[call], usage=Usage(), response_id=None)


def field(item: Any, name: str) -> Any:
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


def text_of(item: Any) -> str:
    content = field(item, "content")
    if isinstance(content, list):
        return " ".join(str(field(c, "text") or "") for c in content)
    return str(content or "")


class ScriptedModel(Model):
    async def get_response(self, system_instructions, input, model_settings, tools, output_schema,
                           handoffs, tracing, **kwargs) -> ModelResponse:
        items = [{"role": "user", "content": input}] if isinstance(input, str) else list(input)
        last = items[-1]
        if field(last, "type") == "function_call_output":
            return message(str(field(last, "output")))
        said = text_of(last).lower()
        if re.search(r"so far|what have we|recap", said):
            notes = [text_of(i) for i in items if field(i, "role") == "assistant"]
            return message(f"{len(items)} messages so far. Latest: " + " ".join(notes[-3:]))
        for pattern, name, args in PLAYBOOK:
            if re.search(pattern, said):
                return tool_call(name, args, len(items))
        if re.search(r"log|incident|open", said):
            return message("Incident log open. I'll keep every step here.")
        return message("I can check, restart, scale, roll back, flush or resync. What's wrong?")

    def stream_response(self, *args, **kwargs):
        raise NotImplementedError


class ScriptedModelProvider(ModelProvider):
    def get_model(self, model_name: str | None) -> Model:
        return ScriptedModel()
