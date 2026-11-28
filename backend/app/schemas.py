"""Request and response models."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Auth -------------------------------------------------------------------------------
class RegisterIn(BaseModel):
    business_name: str = Field(min_length=2, max_length=120)
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(ORM):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    tenant_id: uuid.UUID


class MeOut(UserOut):
    tenant_name: str
    tenant_slug: str


class UserCreateIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: Literal["admin", "agent"] = "agent"


# --- Tenant -----------------------------------------------------------------------------
class TenantSettings(BaseModel):
    welcome_message: str = "Hi! How can we help you today?"
    brand_color: str = "#2f6f5e"
    refund_window_days: int = Field(default=2, ge=0, le=60)
    support_hours: str | None = "Mon-Sat, 10am-7pm IST"
    whatsapp: str | None = None


class TenantOut(ORM):
    id: uuid.UUID
    name: str
    slug: str
    widget_key: str
    settings: dict[str, Any]
    created_at: datetime


class TenantUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    settings: TenantSettings | None = None


# --- Knowledge base ---------------------------------------------------------------------
class DocumentTextIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    content: str = Field(min_length=10, max_length=200_000)


class DocumentOut(ORM):
    id: uuid.UUID
    title: str
    source: str
    chunk_count: int
    embedding_model: str
    created_at: datetime


class SearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    k: int = Field(default=4, ge=1, le=10)


class SearchHit(BaseModel):
    title: str
    content: str
    score: float
    vector_rank: int | None
    keyword_rank: int | None


# --- Orders -----------------------------------------------------------------------------
class OrderItem(BaseModel):
    name: str
    qty: int = 1
    price: Decimal | None = None


class OrderIn(BaseModel):
    order_number: str = Field(min_length=2, max_length=40)
    customer_name: str
    customer_phone: str = Field(min_length=4, max_length=20)
    customer_email: str | None = None
    items: list[OrderItem] = []
    total_amount: Decimal
    status: Literal["pending", "paid", "shipped", "delivered", "cancelled", "refunded"] = "paid"
    payment_method: str | None = None
    carrier: str | None = None
    tracking_number: str | None = None
    tracking_url: str | None = None
    placed_at: datetime
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None


class OrderOut(ORM):
    id: uuid.UUID
    order_number: str
    customer_name: str
    customer_phone: str
    items: list[dict[str, Any]]
    total_amount: Decimal
    status: str
    carrier: str | None
    tracking_number: str | None
    placed_at: datetime
    shipped_at: datetime | None
    delivered_at: datetime | None


class ImportResult(BaseModel):
    created: int
    updated: int


# --- Conversations ----------------------------------------------------------------------
class MessageOut(ORM):
    id: uuid.UUID
    role: str
    content: str
    tools_used: list[str]
    sources: list[dict[str, Any]]
    run_id: uuid.UUID | None
    model: str | None
    latency_ms: int | None
    input_tokens: int
    output_tokens: int
    guardrail_flag: str | None
    feedback_score: int | None
    feedback_comment: str | None
    created_at: datetime


class ConversationOut(ORM):
    id: uuid.UUID
    channel: str
    status: str
    customer_name: str | None
    customer_contact: str | None
    started_at: datetime
    last_message_at: datetime
    message_count: int = 0
    last_message: str | None = None


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class ConversationUpdateIn(BaseModel):
    status: Literal["open", "escalated", "resolved"]


class AgentReplyIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


# --- Refunds & tickets ------------------------------------------------------------------
class RefundOut(ORM):
    id: uuid.UUID
    reference: str
    order_number: str
    customer_name: str
    conversation_id: uuid.UUID | None
    reason: str
    video_confirmed: bool
    requested_amount: Decimal
    approved_amount: Decimal | None
    status: str
    policy_check: dict[str, Any]
    decision_note: str | None
    created_at: datetime
    decided_at: datetime | None


class RefundDecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    amount: Decimal | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=1000)


class TicketOut(ORM):
    id: uuid.UUID
    reference: str
    conversation_id: uuid.UUID | None
    subject: str
    summary: str
    priority: str
    status: str
    created_at: datetime
    updated_at: datetime


class TicketUpdateIn(BaseModel):
    status: Literal["open", "in_progress", "closed"] | None = None
    priority: Literal["low", "normal", "high"] | None = None


# --- Widget (public) --------------------------------------------------------------------
class WidgetConfigOut(BaseModel):
    business_name: str
    welcome_message: str
    brand_color: str


class WidgetStartIn(BaseModel):
    customer_name: str | None = Field(default=None, max_length=120)
    customer_contact: str | None = Field(default=None, max_length=160)
    channel: Literal["widget", "playground"] = "widget"


class WidgetStartOut(BaseModel):
    conversation_id: uuid.UUID
    conversation_token: str
    welcome_message: str


class ChatIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


class PublicMessageOut(ORM):
    id: uuid.UUID
    role: str
    content: str
    tools_used: list[str]
    sources: list[dict[str, Any]]
    feedback_score: int | None
    created_at: datetime


class ChatOut(BaseModel):
    customer_message: PublicMessageOut
    reply: PublicMessageOut
    conversation_status: str


class FeedbackIn(BaseModel):
    score: Literal[0, 1]
    comment: str | None = Field(default=None, max_length=1000)


# --- Analytics --------------------------------------------------------------------------
class AnalyticsOut(BaseModel):
    period_days: int
    conversations: int
    customer_messages: int
    ai_replies: int
    ai_resolution_rate: float
    escalated_conversations: int
    pending_refunds: int
    open_tickets: int
    avg_latency_ms: float | None
    p95_latency_ms: float | None
    helpful_rate: float | None
    feedback_count: int
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    guardrail_blocks: int
    tool_usage: dict[str, int]
    daily: list[dict[str, Any]]
    tracing_enabled: bool
    langsmith_project: str | None
