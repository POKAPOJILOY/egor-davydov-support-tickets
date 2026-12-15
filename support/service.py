from __future__ import annotations

from datetime import datetime, timedelta, timezone
from math import ceil

from fastapi import HTTPException, status
from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from .models import Category, Comment, Ticket, User
from .schemas import CommentOut, TicketDetail, TicketListItem, TicketListOut

STATUS_LABELS = {"new": "новая", "in_work": "в работе", "closed": "закрыта"}
OPEN_STATUSES = ("new", "in_work")


def _ticket_options():
    return (
        joinedload(Ticket.category),
        joinedload(Ticket.author),
        joinedload(Ticket.assignee),
        selectinload(Ticket.comments).joinedload(Comment.author),
    )


def _check_ticket_access(ticket: Ticket, user: User) -> None:
    if user.role != "support" and ticket.author_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Нет доступа к этой заявке")


def get_ticket(db: Session, ticket_id: int, user: User) -> Ticket:
    ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id).options(*_ticket_options()))
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Заявка не найдена")
    _check_ticket_access(ticket, user)
    return ticket


def _response_due_at(ticket: Ticket) -> datetime:
    return ticket.created_at + timedelta(minutes=ticket.category.response_minutes)


def _is_overdue(ticket: Ticket, now: datetime) -> bool:
    if ticket.status not in OPEN_STATUSES:
        return False
    response_at = ticket.first_response_at or now
    return response_at > _response_due_at(ticket)


def ticket_list_item(ticket: Ticket, now: datetime | None = None) -> TicketListItem:
    now = now or datetime.now(timezone.utc)
    return TicketListItem(
        id=ticket.id,
        title=ticket.title,
        status=ticket.status,
        status_label=STATUS_LABELS[ticket.status],
        category_id=ticket.category_id,
        category_name=ticket.category.name,
        author_id=ticket.author_id,
        author_name=ticket.author.full_name,
        created_at=ticket.created_at,
        response_due_at=_response_due_at(ticket),
        first_response_at=ticket.first_response_at,
        is_overdue=_is_overdue(ticket, now),
    )


def ticket_detail(ticket: Ticket) -> TicketDetail:
    base = ticket_list_item(ticket).model_dump()
    return TicketDetail(
        **base,
        description=ticket.description,
        assignee_id=ticket.assignee_id,
        updated_at=ticket.updated_at,
        comments=[
            CommentOut(
                id=comment.id,
                body=comment.body,
                created_at=comment.created_at,
                author_id=comment.author_id,
                author_name=comment.author.full_name,
                author_role=comment.author.role,
            )
            for comment in ticket.comments
        ],
    )


def list_tickets(
    db: Session,
    user: User,
    page: int,
    page_size: int,
    ticket_status: str | None,
    category_id: int | None,
    query_text: str | None,
) -> TicketListOut:
    filters = []
    if user.role != "support":
        filters.append(Ticket.author_id == user.id)
    if ticket_status:
        if ticket_status not in STATUS_LABELS:
            raise HTTPException(status_code=422, detail="Неизвестный статус")
        filters.append(Ticket.status == ticket_status)
    if category_id:
        filters.append(Ticket.category_id == category_id)
    if query_text and query_text.strip():
        text = query_text.strip()
        filters.append(or_(Ticket.title.icontains(text, autoescape=True), Ticket.description.icontains(text, autoescape=True)))

    total = db.scalar(select(func.count(Ticket.id)).where(*filters)) or 0
    pages = ceil(total / page_size) if total else 0
    statement: Select = (
        select(Ticket)
        .where(*filters)
        .options(joinedload(Ticket.category), joinedload(Ticket.author))
        .order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    tickets = list(db.scalars(statement).unique())
    now = datetime.now(timezone.utc)
    return TicketListOut(
        items=[ticket_list_item(ticket, now) for ticket in tickets],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


def summary_grouped(db: Session) -> list[dict]:
    response_limit = Ticket.created_at + Category.response_minutes * _postgres_interval_minute()
    violated = func.coalesce(Ticket.first_response_at, func.now()) > response_limit
    statement = (
        select(
            Category.id,
            Category.name,
            Category.response_minutes,
            func.count(Ticket.id).label("open_count"),
            func.count(Ticket.id).filter(violated).label("violated_count"),
        )
        .outerjoin(Ticket, and_(Ticket.category_id == Category.id, Ticket.status.in_(OPEN_STATUSES)))
        .group_by(Category.id, Category.name, Category.response_minutes)
        .order_by(Category.id)
    )
    return [
        {
            "id": row.id,
            "name": row.name,
            "response_minutes": row.response_minutes,
            "open_count": row.open_count,
            "violated_count": row.violated_count,
        }
        for row in db.execute(statement)
    ]


def _postgres_interval_minute():
    from sqlalchemy import text

    return text("INTERVAL '1 minute'")


def summary_naive(db: Session) -> list[dict]:
    categories = list(db.scalars(select(Category).order_by(Category.id)))
    now = datetime.now(timezone.utc)
    result = []
    for category in categories:
        open_count = db.scalar(
            select(func.count(Ticket.id)).where(
                Ticket.category_id == category.id,
                Ticket.status.in_(OPEN_STATUSES),
            )
        ) or 0
        open_tickets = db.scalars(
            select(Ticket).where(
                Ticket.category_id == category.id,
                Ticket.status.in_(OPEN_STATUSES),
            )
        ).all()
        violated_count = sum(
            1
            for ticket in open_tickets
            if (ticket.first_response_at or now) > ticket.created_at + timedelta(minutes=category.response_minutes)
        )
        result.append(
            {
                "id": category.id,
                "name": category.name,
                "response_minutes": category.response_minutes,
                "open_count": open_count,
                "violated_count": violated_count,
            }
        )
    return result


def create_ticket(db: Session, user: User, title: str, description: str, category_id: int) -> Ticket:
    if db.get(Category, category_id) is None:
        raise HTTPException(status_code=422, detail="Выбранная категория не существует")
    ticket = Ticket(title=title, description=description, category_id=category_id, author_id=user.id, status="new")
    db.add(ticket)
    db.commit()
    return get_ticket(db, ticket.id, user)


def add_comment(db: Session, ticket_id: int, user: User, body: str) -> Comment:
    ticket = get_ticket(db, ticket_id, user)
    if ticket.status == "closed":
        raise HTTPException(status_code=409, detail="Нельзя комментировать закрытую заявку")
    comment = Comment(ticket_id=ticket.id, author_id=user.id, body=body)
    db.add(comment)
    if user.role == "support" and ticket.first_response_at is None:
        ticket.first_response_at = datetime.now(timezone.utc)
        if ticket.assignee_id is None:
            ticket.assignee_id = user.id
    db.commit()
    db.refresh(comment)
    _ = comment.author
    return comment
