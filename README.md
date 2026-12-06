# agent-to-agent

A small support-ticket sample of two agents cooperating over the A2A protocol (v1.0).

- **Agent A** (`api/`) is a FastAPI service. Customers submit tickets. A classifies each one as `question`, `refund` or `other` with a local model. It answers questions itself and escalates everything else. A refund ticket that carries a `refund_amount` is handed to agent B over A2A.
- **Agent B** (`agent_b/`) is an A2A server. It acknowledges the hand-off at once as `working`, decides the refund, then pushes the finished task back to A's notification URL. A turns that into the final ticket state.

The two are independent uv projects. They share no code and each has its own SQLite database.

## Prerequisites

- [uv](https://docs.astral.sh/uv/)
- [Ollama](https://ollama.com) running locally with the model pulled: `ollama pull llama3.2:3b`

## Run

Start both services, each in its own terminal:

```sh
cd agent_b && uv run agent-b   # http://localhost:8001
cd api && uv run api           # http://localhost:8000
```

Agent B's agent card is at `http://localhost:8001/.well-known/agent-card.json`. The API's OpenAPI spec is `api/openapi.yaml`. The running API also serves interactive docs at `/docs`.

## Configuration

All settings are environment variables. The defaults work for a local run.

API service (agent A):

| Variable | Default | Meaning |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://localhost:11434/v1` | OpenAI-compatible endpoint of Ollama |
| `MODEL_NAME` | `llama3.2:3b` | Model used for triage and replies |
| `AGENT_B_URL` | `http://localhost:8001` | Where A reaches agent B |
| `NOTIFICATION_URL` | `http://localhost:8000/a2a/notifications` | A's push URL, given to B on each hand-off |
| `NOTIFICATION_TIMEOUT_SECONDS` | `300` | How long a ticket may wait in `awaiting_refund` before it fails |
| `SHARED_TOKEN` | `dev-shared-token` | Token B must echo in `X-A2A-Notification-Token`. Change it for anything beyond local use |
| `DATABASE_PATH` | `./api.db` | SQLite file |
| `PORT` | `8000` | Listen port (binds `0.0.0.0`) |
| `RETRY_BASE_DELAY_SECONDS` | `0.5` | First retry delay for model and B calls; doubles on each retry |
| `SWEEP_INTERVAL_SECONDS` | `30` | How often the timeout sweeper runs (it also runs at startup) |

Agent B:

| Variable | Default | Meaning |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://localhost:11434/v1` | OpenAI-compatible endpoint of Ollama |
| `MODEL_NAME` | `llama3.2:3b` | Model that judges the refund reason |
| `REFUND_LIMIT` | `100.00` | Largest amount B approves |
| `DATABASE_PATH` | `./agent_b.db` | SQLite file for refund decisions |
| `PORT` | `8001` | Listen port (binds `127.0.0.1`) |
| `PUBLIC_URL` | `http://localhost:8001` | URL advertised in B's agent card |

B has no token setting. A sends the shared token to B with each hand-off, and B echoes it back on its push.

## Try it

```sh
# Submit a ticket (202, returns {"id": "...", "state": "received"})
curl -s -X POST localhost:8000/tickets -H 'content-type: application/json' -d '{
  "customer_email": "ana@example.com",
  "subject": "Damaged mug",
  "message": "The mug arrived broken, I would like my money back.",
  "order_id": "A-1001",
  "refund_amount": "25.50"
}'

# Get one ticket (404 for an unknown id)
curl -s localhost:8000/tickets/<id>

# List tickets, newest first (page starts at 1, page_size 1-100, default 20)
curl -s 'localhost:8000/tickets?state=refunded&page=1&page_size=20'
```

`refund_amount` must be greater than 0 with at most 2 decimal places. It is returned as a JSON string such as `"25.50"`. Validation errors return 422 with `{"detail": [{"field": ..., "message": ...}]}`. Other limits: `subject` 1-200 characters, `message` 1-5000, `order_id` up to 64.

`POST /a2a/notifications` is the endpoint B pushes to. It is not for ticket clients.

## Ticket lifecycle

```
received -> triaging -> resolved          category question, with a reply written by A
                     -> escalated         category other, or refund without refund_amount
                     -> awaiting_refund -> refunded    B approved
                                        -> escalated   B declined
                     -> failed            see below
```

- `resolved`, `refunded`, `escalated` and `failed` are final. Once a ticket reaches one, later notifications do not change it.
- B approves (`refunded`) only when the amount is at or under `REFUND_LIMIT` and the model judges the reason valid. Otherwise it escalates. B's reply is stored on the ticket.
- Model calls and the call to B are retried 3 times after the first attempt, with exponential backoff. If all four attempts fail the ticket is `failed`, and `failure_reason` names the step (for example `triage model unavailable (classification)` or `agent B unreachable`).
- If B's own model fails after its retries, it pushes a failed task and the ticket becomes `failed` with reason `refund model unavailable`.
- A ticket still in `awaiting_refund` after `NOTIFICATION_TIMEOUT_SECONDS` becomes `failed` with a timeout reason.
- A rejects a notification with a missing or wrong token (401) or for an unknown task (404), and changes no ticket.

## Tests and checks

The tests run offline with a fake model. They need neither Ollama nor the network. Run each project from its own folder:

```sh
cd api && uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy .
cd agent_b && uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy .
```
