"""What every test file shares: one Temporal dev server for the whole run."""

import os

import pytest_asyncio
from temporalio.client import Client
from temporalio.testing import WorkflowEnvironment

# A low threshold so Temporal suggests continue-as-new after a short chat.
CAN_EVENTS = 40


@pytest_asyncio.fixture(scope="session")
async def env():
    # The game's Deploy keeps a dev server running with the same dynamic config, so
    # its tests skip the start-up.
    if address := os.environ.get("TEMPORAL_TEST_ADDRESS"):
        yield WorkflowEnvironment.from_client(await Client.connect(address))
        return
    async with await WorkflowEnvironment.start_local(
        dev_server_extra_args=["--dynamic-config-value", f"limit.historyCount.suggestContinueAsNew={CAN_EVENTS}"],
    ) as env:
        yield env
