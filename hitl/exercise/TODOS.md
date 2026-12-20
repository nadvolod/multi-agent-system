# TODOs

Every TODO in this Workshop, in the order you do them. Each Mission in Human in
the Loop covers one row, and its Deploy fails until that row is done.

| TODO | Mission | File | What to do |
|---|---|---|---|
| 1 | 1. Approve it | `workflow.py`, `approve` | Wait with `workflow.wait_condition` until the `decide` Update sets `self.decision`, with `timeout=APPROVAL_TIMEOUT`. |
| 2 | 2. Nobody answered | `workflow.py`, `APPROVAL_TIMEOUT` | Set it to `timedelta(seconds=20)`. |
| 3 | 3. Two keys | `workflow.py`, `approve_all` | A `high` blast radius change needs `["on-call", "db-owner"]`; anything else needs `["on-call"]`. |
| 4 | 4. Target down | `workflow.py`, `run_change` | Ask the human with `self.ask(...)`, offering retry, skip and abort. |
| 5 | 5. Long incident | `workflow.py`, `run` | `workflow.continue_as_new(IncidentInput(model=self.model, history=self.messages))`. |
| 6 | 6. Seal the chat | `codec.py`, `data_converter` | Return the default Data Converter with `EncryptionCodec()` as its `payload_codec`. |

Each TODO sits between a `# TODO N start` and a `# TODO N end` comment. Change
only the lines between them.
