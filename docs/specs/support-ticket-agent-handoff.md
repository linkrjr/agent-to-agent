# Support ticket triage with agent-to-agent hand-off

Type: FEATURE
Tech stack: Python (uv), FastAPI, pytest, SQLite (one database per service), local Ollama through the OpenAI SDK (OpenAI-compatible endpoint), A2A protocol over HTTP between agents

## Problem
We need a working sample of two AI agents working together behind an API. A caller submits a support ticket. Agent A triages it and hands refunds to a separate agent B over the A2A protocol. B tells A when it's done so A can record the final state. The sample must show a real agent-to-agent hand-off, with each service owning its own data, and must run fully on a local machine.

## User stories
- As an API caller, I can submit a support ticket and get an id back at once, so that I don't have to wait for slow model calls.
- As an API caller, I can look up a ticket by id to see its current state, category and reply.
- As an API caller, I can list tickets, optionally filtered by state, to see what the system has processed.
- As a developer, I can start the API service and agent B with one command each against my own Ollama, so that I can watch the hand-off locally.

## Acceptance criteria
- AC1: `POST /tickets` with a valid body returns 202 with a ticket id and state `received`.
- AC2: `POST /tickets` rejects with 422 and a per-field error when: `customer_email` is missing or not a valid email; `subject` is missing, empty or longer than 200 characters; `message` is missing, empty or longer than 5000 characters; `order_id` is longer than 64 characters; `refund_amount` is 0 or less or has more than 2 decimal places. No ticket is created.
- AC3: `GET /tickets/{id}` returns the ticket's id, state, category, reply, failure reason, created and updated timestamps. An unknown id returns 404.
- AC4: `GET /tickets` returns tickets newest first, 20 per page by default. A page size above 100 is rejected with 422. `?state=<state>` returns only tickets in that state. An unknown state value returns 422. With no tickets it returns an empty list.
- AC5: After a ticket is accepted, it moves to `triaging` while agent A classifies it as exactly one of `question`, `refund` or `other`.
- AC6: A ticket A classifies as `question` ends in state `resolved`, with a non-empty reply written by A. B is not called.
- AC7: A ticket A classifies as `other` ends in state `escalated`. B is not called.
- AC8: A ticket A classifies as `refund` with no `refund_amount` ends in state `escalated`. B is not called.
- AC9: A ticket A classifies as `refund` with a `refund_amount` is sent to agent B over A2A, and moves to `awaiting_refund`.
- AC10: Agent B publishes an A2A agent card that describes its refund skill.
- AC11: B approves a refund (outcome `refunded`) only when the amount is at or under the refund limit and the model judges the reason valid. Otherwise B's outcome is `escalated`. The limit defaults to 100.00 and can be set by configuration.
- AC12: B records every refund decision (ticket reference, amount, outcome, reason) in its own database. The API service never reads or writes B's database, and B never reads or writes the API service's database.
- AC13: B acknowledges a hand-off at once as "working", then sends the finished task to A's notification URL as an A2A push notification. A then sets the ticket to `refunded` or `escalated`, with B's reply.
- AC14: A rejects a push notification with a missing or wrong shared token, or for a task it doesn't know, and changes no ticket.
- AC15: When a model call or the call to B fails, it is retried up to 3 times after the first attempt, with backoff. If all 4 attempts fail, the ticket ends in state `failed` with a failure reason saying which step failed.
- AC16: If a ticket in `awaiting_refund` gets no notification from B within the timeout (default 5 minutes, configurable), it ends in state `failed` with a timeout reason.
- AC17: A notification that arrives for a ticket that is already `failed` or in another final state does not change the ticket.
- AC18: Ticket state in the API service and refund decisions in B survive a restart of either service.
- AC19: Each service starts with a single `uv run` command. Ollama URL, model name, B's URL, A's notification URL, refund limit, notification timeout and shared token are all read from environment variables.
- AC20: The test suite runs offline with a fake model, needing no running Ollama.

## Detailed behaviour

### Ticket lifecycle
States: `received` → `triaging` → one of:
- `resolved` (question, answered by A)
- `escalated` (other, or refund with no amount, or B escalated)
- `awaiting_refund` → `refunded` or `escalated` (outcome from B)
- `failed` (from any non-final state after retries run out, or on notification timeout)

Final states: `resolved`, `refunded`, `escalated`, `failed`. A ticket in a final state never changes again.

### Submitting a ticket
The caller posts the ticket. The service validates it, stores it as `received` and returns 202 straight away. Triage runs in the background.

### Agent A (inside the API service)
A asks the model to classify the ticket. For `question`, A asks the model for a reply and stores it. For `refund` with an amount, A creates an A2A task on B. The task carries the ticket reference, the customer message, `order_id` if given, the amount, and a push-notification config with A's notification URL and the shared token.

### Agent B (separate service)
B is an A2A server. On a new task it stores the request in its own database, answers with task state "working", then decides:
- Amount above the limit → escalated, without asking the model.
- Otherwise it asks the model whether the reason is valid: valid → refunded, not valid → escalated.

B stores the decision, marks the A2A task completed with the outcome and a customer-facing reply, and pushes the completed task to A's notification URL with the token.

### Loading, empty and error states
- While processing is underway, `GET /tickets/{id}` shows the current non-final state (`received`, `triaging` or `awaiting_refund`), with reply and failure reason empty.
- An empty list returns `[]` with page details.
- When the model or B can't be reached after retries: `failed`, with a reason such as "triage model unavailable", "agent B unreachable" or "agent B did not respond within timeout".

## Access and permissions
- The ticket endpoints (`POST /tickets`, `GET /tickets`, `GET /tickets/{id}`) need no auth. This is a local sample.
- A's push-notification endpoint accepts only requests carrying the shared token set in configuration.
- B's A2A endpoint and agent card need no auth.

## Business rules
- `customer_email`: required, valid email.
- `subject`: required, 1–200 characters.
- `message`: required, 1–5000 characters.
- `order_id`: optional, up to 64 characters.
- `refund_amount`: optional, greater than 0, at most 2 decimal places.
- Categories: `question`, `refund`, `other`. If the model's answer isn't one of these, it counts as `other`.
- Refund limit: default 100.00, inclusive (an amount equal to the limit can be approved).
- Retries: up to 3 retries after the first attempt (4 attempts in total) per model call and per call to B, with backoff.
- Notification timeout: default 5 minutes.
- List: newest first, default page size 20, maximum 100.

## Scope
- In scope: the ticket API (submit, get, list), agent A's triage and replies, agent B as an A2A server with a push-notification callback, one SQLite database per service, retries and timeout, configuration through environment variables, offline tests with a fake model.
- Out of scope: Docker Compose; auth for API callers; any UI; actually moving money; editing or deleting tickets; categories beyond question, refund and other; A publishing its own A2A agent card or server.
- Must stay unchanged: nothing exists yet (new project).

## API contract
API service (agent A):
- `POST /tickets` — body `{customer_email, subject, message, order_id?, refund_amount?}` → 202 `{id, state: "received"}`; 422 `{detail: [{field, message}]}`.
- `GET /tickets/{id}` → 200 `{id, customer_email, subject, message, order_id, refund_amount, state, category, reply, failure_reason, created_at, updated_at}`; 404 `{detail}`.
- `GET /tickets?state=&page=&page_size=` → 200 `{items: [ticket], page, page_size, total}`; 422 for an unknown state or page_size > 100.
- Push-notification endpoint (path chosen by implementation, given to B in the task config): accepts the A2A completed task carrying the shared token; 401 for a bad or missing token; 404 for an unknown task.

Agent B:
- Standard A2A agent card and A2A JSON-RPC endpoint (send message / get task) with push-notification support. The task result carries `{outcome: "refunded" | "escalated", reply}`.
