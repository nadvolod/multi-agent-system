# TODOs

Every TODO in the Lab, in the order you do them. Each Mission covers one row, and its
Deploy fails until that row is done. Mission 2 has nothing to write.

| Mission | TODO | File | What to do |
|---|---|---|---|
| 1. Build | TODO 1 | `agent.py`, `step` | Ask the model with `ask_model`, add its reply, then return its `content` or run each tool call and add its `tool_message`. |
| 2. Break | none | | Stop the agent mid-incident, then make the LLM provider flaky. |
| 3. Retry | TODO 3 | `agent.py`, `ask_model` | Try `call_model` up to 5 times, sleeping `0.2 * 2**attempt` seconds after an `openai.APIError`. |
| 4. Resume | TODO 4 | `agent.py`, `checkpoint` and `restore` | Write `messages` to `PROGRESS` as JSON, and read them back when the agent starts. |
| 5. Durable | TODO 5 | `durable.py`, `run_tool` | Run `apply_change` with `workflow.execute_activity`, a `start_to_close_timeout` and a `RetryPolicy`. |
| 6. Approve it | TODO 1 | `workflow.py`, `approve` | Wait with `workflow.wait_condition` until the `decide` Update sets `self.decision`, with `timeout=APPROVAL_TIMEOUT`. |
| 7. Nobody answered | TODO 2 | `workflow.py`, `APPROVAL_TIMEOUT` | Set it to `timedelta(seconds=20)`. |
| 8. Two keys | TODO 3 | `workflow.py`, `approve_all` | A `high` blast radius change needs `["on-call", "db-owner"]`; anything else needs `["on-call"]`. |
| 9. Target down | TODO 4 | `workflow.py`, `run_change` | Ask the human with `self.ask(...)`, offering retry, skip and abort. |
| 10. Long incident | TODO 5 | `workflow.py`, `run` | `workflow.continue_as_new(IncidentInput(model=self.model, history=self.messages))`. |
| 11. Seal the chat | TODO 6 | `codec.py`, `data_converter` | Return the default Data Converter with `EncryptionCodec()` as its `payload_codec`. |

TODO numbers start again in each file: `agent.py` and `durable.py` use the Mission's
number, `workflow.py` and `codec.py` count from 1.

Each TODO sits between a `# TODO N start` and a `# TODO N end` comment. Change
only the lines between them.
