from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    full_name: str
    role: str


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    response_minutes: int


class TicketCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=10000)
    category_id: int = Field(gt=0)

    @field_validator("title", "description")
    @classmethod
    def strip_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Поле не должно быть пустым")
        return value


class CommentCreate(BaseModel):
    body: str = Field(min_length=2, max_length=5000)

    @field_validator("body")
    @classmethod
    def strip_body(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Комментарий не должен быть пустым")
        return value


class StatusUpdate(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str) -> str:
        if value not in {"new", "in_work", "closed"}:
            raise ValueError("Допустимы статусы new, in_work и closed")
        return value


class CommentOut(BaseModel):
    id: int
    body: str
    created_at: datetime
    author_id: int
    author_name: str
    author_role: str


class TicketListItem(BaseModel):
    id: int
    title: str
    status: str
    status_label: str
    category_id: int
    category_name: str
    author_id: int
    author_name: str
    created_at: datetime
    response_due_at: datetime
    first_response_at: datetime | None
    is_overdue: bool


class TicketDetail(TicketListItem):
    description: str
    assignee_id: int | None
    updated_at: datetime
    comments: list[CommentOut]


class TicketListOut(BaseModel):
    items: list[TicketListItem]
    total: int
    page: int
    page_size: int
    pages: int


class SummaryItem(BaseModel):
    id: int
    name: str
    response_minutes: int
    open_count: int
    violated_count: int


class HealthOut(BaseModel):
    status: str
    database: str
    summary_strategy: str
    notification_mode: str
    active_database_connections: int
