"""Types shared by the Workflow, its Activities, the Worker and the game."""

from dataclasses import dataclass, field

TASK_QUEUE = "ops-agent"


@dataclass
class Change:
    """A change to production the agent wants to make."""

    action: str             # restart, scale, rollback, flush, resync
    target: str             # the service it changes
    summary: str            # what a human reads: "Restart payments-api"
    blast_radius: str = "low"   # "high" needs two approvals
    args: dict = field(default_factory=dict)
    # Names this change, so production can tell a repeat from a new one. "" means no key.
    key: str = ""


@dataclass
class Decision:
    verdict: str            # "approve", "reject", or "auto-rejected" when nobody answered
    approver: str


@dataclass
class IncidentInput:
    model: str = "scripted"
    # The conversation so far, carried over by continue-as-new.
    history: list[dict] = field(default_factory=list)
