"""The ops agent's Worker: runs the Workflows, their Activities, and every LLM call as an Activity.

    uv run python worker.py

AGENT_MODEL picks the provider: "scripted" (no key needed), or anything else for
an OpenAI-compatible LLM, read with OPENAI_API_KEY (and OPENAI_BASE_URL for a
gateway). The model name itself travels with each incident, in IncidentInput.model.
"""

import asyncio
import os
import signal
from datetime import timedelta

from agents import set_tracing_disabled
from temporalio.client import Client
from temporalio.contrib.openai_agents import ModelActivityParameters, OpenAIAgentsPlugin
from temporalio.worker import Worker

from activities import apply_change, ask_model, check_status, page_manager
from codec import data_converter
from durable import DurableAgent
from model import ScriptedModelProvider
from shared import TASK_QUEUE
from workflow import IncidentAgent


def plugin() -> OpenAIAgentsPlugin:
    set_tracing_disabled(True)  # traces would go to OpenAI; Temporal's history is the record here
    scripted = os.environ.get("AGENT_MODEL", "scripted") == "scripted"
    return OpenAIAgentsPlugin(
        # Every LLM call is an Activity: retried, timed out, and recorded in history.
        model_params=ModelActivityParameters(start_to_close_timeout=timedelta(seconds=60)),
        model_provider=ScriptedModelProvider() if scripted else None,
    )


async def main() -> None:
    client = await Client.connect(
        os.environ.get("TEMPORAL_ADDRESS", "localhost:7233"),
        data_converter=data_converter(),
        plugins=[plugin()],
    )
    worker = Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[IncidentAgent, DurableAgent],
        activities=[apply_change, page_manager, check_status, ask_model],
    )
    # Stop Service sends SIGTERM. Shutting down cleanly tells Temporal at once, so
    # the next Worker picks up this one's Workflows without waiting out a timeout.
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    async with worker:
        print(f"Worker connected. Listening on task queue '{TASK_QUEUE}'.", flush=True)
        await stop.wait()


if __name__ == "__main__":
    asyncio.run(main())
