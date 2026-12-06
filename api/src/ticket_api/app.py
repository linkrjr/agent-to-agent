import asyncio
import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .agent_b import A2AAgentBClient, AgentB
from .config import Settings
from .model import ChatModel, OpenAIChatModel
from .models import Ticket, TicketCreated, TicketIn, TicketPage, TicketState
from .notifications import MalformedNotification, apply_notification, parse_task, task_id_of
from .store import TicketStore
from .sweeper import run_sweeper, sweep_once
from .triage import Triage

TOKEN_HEADER = "X-A2A-Notification-Token"


def _field_errors(request: Request, exc: RequestValidationError) -> JSONResponse:
    detail = []
    for err in exc.errors():
        loc = [p for p in err["loc"] if p not in ("body", "query")]
        detail.append({"field": str(loc[-1]) if loc else "body", "message": err["msg"]})
    return JSONResponse(status_code=422, content={"detail": detail})


def create_app(
    settings: Settings | None = None,
    model: ChatModel | None = None,
    agent_b: AgentB | None = None,
) -> FastAPI:
    """Build the API. `model` and `agent_b` are injected by tests; by default they use Ollama
    and A2A over HTTP."""
    settings = settings or Settings.from_env()
    store = TicketStore(settings.database_path)
    model = model or OpenAIChatModel(settings.ollama_base_url, settings.model_name)
    agent_b = agent_b or A2AAgentBClient(
        settings.agent_b_url, settings.notification_url, settings.shared_token
    )
    triage = Triage(store, model, agent_b, settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # Sweep at startup so timeouts that elapsed while the service was down are applied.
        sweep_once(store, settings.notification_timeout_seconds)
        sweeper = asyncio.create_task(
            run_sweeper(
                store, settings.notification_timeout_seconds, settings.sweep_interval_seconds
            )
        )
        try:
            yield
        finally:
            sweeper.cancel()
            await asyncio.gather(sweeper, return_exceptions=True)

    app = FastAPI(title="Support ticket API", lifespan=lifespan)
    app.state.settings = settings
    app.state.store = store
    app.add_exception_handler(RequestValidationError, _field_errors)  # type: ignore[arg-type]

    router = APIRouter()

    @router.post("/tickets", status_code=202, response_model=TicketCreated)
    def submit_ticket(body: TicketIn, background: BackgroundTasks) -> TicketCreated:
        ticket = store.create(body)
        background.add_task(triage.run, ticket.id)
        return TicketCreated(id=ticket.id, state=ticket.state)

    @router.get("/tickets", response_model=TicketPage)
    def list_tickets(
        state: TicketState | None = None,
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> TicketPage:
        items, total = store.list(state, page, page_size)
        return TicketPage(items=items, page=page, page_size=page_size, total=total)

    @router.get("/tickets/{ticket_id}", response_model=Ticket)
    def get_ticket(ticket_id: str) -> Ticket:
        ticket = store.get(ticket_id)
        if ticket is None:
            raise HTTPException(status_code=404, detail="Ticket not found")
        return ticket

    @router.post("/a2a/notifications")
    async def receive_notification(
        request: Request,
        token: Annotated[str | None, Header(alias=TOKEN_HEADER)] = None,
    ) -> dict[str, bool]:
        """Push-notification endpoint for agent B's finished A2A task."""
        if token is None or not hmac.compare_digest(token.encode(), settings.shared_token.encode()):
            raise HTTPException(status_code=401, detail="Invalid notification token")
        try:
            payload = await request.json()
            task_id = task_id_of(payload)
            ticket = None if task_id is None else store.get_by_b_task_id(task_id)
            if ticket is None:
                raise HTTPException(status_code=404, detail="Unknown task")
            updated = apply_notification(store, ticket, parse_task(payload))
        except (ValueError, MalformedNotification) as exc:  # bad JSON or not a Task
            raise HTTPException(status_code=400, detail=f"Malformed notification: {exc}") from exc
        return {"updated": updated}

    app.include_router(router)
    return app
