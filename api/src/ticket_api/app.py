from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .agent_b import A2AAgentBClient, AgentB
from .config import Settings
from .model import ChatModel, OpenAIChatModel
from .models import Ticket, TicketCreated, TicketIn, TicketPage, TicketState
from .store import TicketStore
from .triage import Triage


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
    app = FastAPI(title="Support ticket API")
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

    app.include_router(router)
    return app
