from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db, initialize_database
from .models import Category, Ticket, User
from .schemas import (
    CategoryOut,
    CommentCreate,
    CommentOut,
    HealthOut,
    LoginRequest,
    StatusUpdate,
    SummaryItem,
    TicketCreate,
    TicketDetail,
    TicketListOut,
    UserOut,
)
from .security import (
    create_session_token,
    current_user,
    current_user_optional,
    support_user,
    verify_password,
)
from .service import (
    STATUS_LABELS,
    add_comment,
    create_ticket,
    get_ticket,
    list_tickets,
    summary_grouped,
    summary_naive,
    ticket_detail,
    ticket_list_item,
)
from .status import change_status

settings = get_settings()
BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.globals["status_labels"] = STATUS_LABELS
templates.env.globals["prefix"] = "egor_davydov"


def format_datetime(value) -> str:
    if value is None:
        return "—"
    return value.astimezone(ZoneInfo("Europe/Moscow")).strftime("%d.%m.%Y, %H:%M")


templates.env.filters["ru_datetime"] = format_datetime


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="egor_davydov — заявки в службу поддержки",
    version="1.0.0",
    description="Учебный клиент-серверный сервис для курсовой работы Давыдова Егора Михайловича",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/tickets", status_code=303)


@app.get("/login", response_class=HTMLResponse, include_in_schema=False)
def login_page(request: Request, user: User | None = Depends(current_user_optional)):
    if user:
        return RedirectResponse("/tickets", status_code=303)
    return templates.TemplateResponse(request, "login.html", {"title": "Вход"})


@app.get("/tickets", response_class=HTMLResponse, include_in_schema=False)
def tickets_page(request: Request, user: User | None = Depends(current_user_optional)):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "tickets.html", {"title": "Заявки", "user": user, "active_page": "tickets"})


@app.get("/tickets/{ticket_id}", response_class=HTMLResponse, include_in_schema=False)
def ticket_page(request: Request, ticket_id: int, user: User | None = Depends(current_user_optional), db: Session = Depends(get_db)):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    ticket = get_ticket(db, ticket_id, user)
    return templates.TemplateResponse(
        request,
        "ticket.html",
        {"title": f"Заявка №{ticket.id}", "user": user, "ticket": ticket, "active_page": "tickets"},
    )


@app.get("/summary", response_class=HTMLResponse, include_in_schema=False)
def summary_page(request: Request, user: User | None = Depends(current_user_optional)):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if user.role != "support":
        return templates.TemplateResponse(request, "forbidden.html", {"title": "Нет доступа", "user": user, "active_page": ""}, status_code=403)
    return templates.TemplateResponse(request, "summary.html", {"title": "Сводка", "user": user, "active_page": "summary"})


@app.post("/api/auth/login", response_model=UserOut)
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None or not verify_password(payload.password, user.password_hash):
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail="Неверное имя пользователя или пароль")
    response.set_cookie(
        settings.session_cookie,
        create_session_token(user),
        max_age=60 * 60 * 24 * 14,
        httponly=True,
        secure=False,
        samesite="lax",
        path="/",
    )
    return user


@app.post("/api/auth/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(settings.session_cookie, path="/")
    response.status_code = 204


@app.get("/api/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@app.get("/api/categories", response_model=list[CategoryOut])
def categories(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return list(db.scalars(select(Category).order_by(Category.id)))


@app.get("/api/tickets", response_model=TicketListOut)
def tickets(
    page: int = Query(1, ge=1, le=100000),
    page_size: int = Query(20, ge=1, le=100),
    ticket_status: str | None = Query(None, alias="status"),
    category_id: int | None = Query(None, gt=0),
    q: str | None = Query(None, max_length=200),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return list_tickets(db, user, page, page_size, ticket_status, category_id, q)


@app.post("/api/tickets", response_model=TicketDetail, status_code=201)
def new_ticket(payload: TicketCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ticket = create_ticket(db, user, payload.title, payload.description, payload.category_id)
    return ticket_detail(ticket)


@app.get("/api/tickets/{ticket_id}", response_model=TicketDetail)
def ticket(ticket_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return ticket_detail(get_ticket(db, ticket_id, user))


@app.post("/api/tickets/{ticket_id}/comments", response_model=CommentOut, status_code=201)
def new_comment(ticket_id: int, payload: CommentCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    comment = add_comment(db, ticket_id, user, payload.body)
    return CommentOut(
        id=comment.id,
        body=comment.body,
        created_at=comment.created_at,
        author_id=comment.author_id,
        author_name=comment.author.full_name,
        author_role=comment.author.role,
    )


@app.patch("/api/tickets/{ticket_id}/status", response_model=TicketDetail)
def update_status(ticket_id: int, payload: StatusUpdate, user: User = Depends(support_user), db: Session = Depends(get_db)):
    ticket = get_ticket(db, ticket_id, user)
    ticket, _ = change_status(db, ticket, payload.status, user)
    return ticket_detail(get_ticket(db, ticket_id, user))


@app.get("/api/summary", response_model=list[SummaryItem])
def summary(_: User = Depends(support_user), db: Session = Depends(get_db)):
    rows = summary_naive(db) if settings.summary_strategy == "naive" else summary_grouped(db)
    return rows


@app.get("/api/health", response_model=HealthOut)
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    active = db.scalar(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")) or 0
    return {
        "status": "ok",
        "database": "postgresql",
        "summary_strategy": settings.summary_strategy,
        "notification_mode": settings.notification_mode,
        "active_database_connections": active,
    }
