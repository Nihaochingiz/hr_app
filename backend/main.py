import hashlib
import os
import re
import secrets
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import JSON, BigInteger, DateTime, ForeignKey, String, Text, URL, create_engine, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from catalog import CATALOG

engine = create_engine(URL.create(
    "postgresql+psycopg", username="hr", password=os.environ["DB_PASSWORD"], host="db", database="hr"
), pool_pre_ping=True)
DEMO = os.getenv("DEMO_MODE", "true").lower() == "true"
SECURE_COOKIE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
COOKIE = "hr_session"
bot_name = os.getenv("TELEGRAM_BOT_USERNAME", "").strip().lstrip("@")
BOT_USERNAME = bot_name if re.fullmatch(r"[A-Za-z0-9_]{5,32}", bot_name) else ""
SESSION_TIME = timedelta(hours=12)
ACCOUNTS = {
    "employee": ("employee@hr.local", "Анна Смирнова", "EmployeeDemo123"),
    "accountant": ("accountant@hr.local", "Елена Волкова", "AccountantDemo123"),
}
TRANSITIONS = {
    "submitted": {"in_progress", "rejected"},
    "in_progress": {"completed", "rejected"},
    "completed": set(),
    "rejected": set(),
}


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(160))


class LoginSession(Base):
    __tablename__ = "login_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TelegramLink(Base):
    __tablename__ = "telegram_links"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True)


class TelegramCode(Base):
    __tablename__ = "telegram_codes"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Ticket(Base):
    __tablename__ = "tickets"
    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="submitted")
    details: Mapped[dict] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(Text)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(20))
    comment: Mapped[str] = mapped_column(Text)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class NewTicket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str = Field(max_length=30)
    details: dict[str, Annotated[str, Field(max_length=240)]] = Field(max_length=8)
    note: str = Field(default="", max_length=2000)


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["in_progress", "completed", "rejected"]
    comment: str = Field(default="", max_length=2000)


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1, dklen=32).hex()


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def user_view(user):
    return {"id": user.id, "email": user.email, "name": user.name, "role": user.role}


@asynccontextmanager
async def lifespan(_app):
    passwords = {role: os.getenv(role.upper() + "_PASSWORD") or (demo if DEMO else "")
                 for role, (_, _, demo) in ACCOUNTS.items()}
    if not DEMO and (os.environ["DB_PASSWORD"] == "hr_local_database" or
                     any(not 12 <= len(password) <= 256 or password in {a[2] for a in ACCOUNTS.values()}
                         for password in passwords.values())):
        raise RuntimeError("Set custom database and account passwords when DEMO_MODE=false.")
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        users = {}
        for role, (email, name, _) in ACCOUNTS.items():
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(email=email, name=name, role=role)
                db.add(user)
            existing_hash = user.password_hash
            salt = existing_hash.split(":")[0] if existing_hash else secrets.token_hex(16)
            new_hash = salt + ":" + password_hash(passwords[role], salt)
            if existing_hash and existing_hash != new_hash:
                db.query(LoginSession).filter_by(user_id=user.id).delete()
            user.password_hash = new_hash
            users[role] = user
        db.flush()
        if DEMO and db.scalar(select(Ticket.id).limit(1)) is None:
            seed_demo(db, users)
    yield


def seed_demo(db, users):
    examples = [
        ("payslip", {"period": date.today().strftime("%Y-%m")}, "completed", 7),
        ("income", {"year": str(date.today().year)}, "completed", 5),
        ("expenses", {"expense": "Такси до офиса клиента", "amount": "850", "spent": str(date.today() - timedelta(days=4))}, "in_progress", 3),
        ("paid_leave", {"start": str(date.today() + timedelta(days=21)), "end": str(date.today() + timedelta(days=27))}, "submitted", 1),
    ]
    for kind, details, status, age in examples:
        created = now() - timedelta(days=age)
        ticket = Ticket(author_id=users["employee"].id, kind=kind, details=details, note="",
                        status=status, created=created, updated=created)
        db.add(ticket)
        db.flush()
        db.add(Event(ticket_id=ticket.id, actor_id=ticket.author_id, status="submitted", comment="", created=created))
        if status != "submitted":
            for index, event_status in enumerate(["in_progress", "completed"] if status == "completed" else ["in_progress"], 1):
                ticket.updated = created + timedelta(hours=index)
                db.add(Event(ticket_id=ticket.id, actor_id=users["accountant"].id, status=event_status,
                             comment="Заявка обработана." if event_status == "completed" else "", created=ticket.updated))


app = FastAPI(title="rabotnichek", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request, _error):
    return JSONResponse({"detail": "Проверьте заполнение формы."}, status_code=422)


def get_db():
    with Session(engine) as db:
        yield db


DB = Annotated[Session, Depends(get_db)]


def current_user(request: Request, db: DB):
    token = request.cookies.get(COOKIE, "")
    login = db.get(LoginSession, token_hash(token)) if token else None
    if not login or login.expires <= now():
        raise HTTPException(401, "Войдите в систему.")
    return db.get(User, login.user_id)


CurrentUser = Annotated[User, Depends(current_user)]


@app.get("/api/health")
def health(db: DB):
    db.execute(text("SELECT 1"))
    return {"ok": True}


@app.get("/api/config")
def config():
    return {"demo": DEMO}


@app.post("/api/login")
def login(payload: Login, request: Request, response: Response, db: DB):
    user = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    salt, expected = user.password_hash.split(":") if user else ("0" * 32, "")
    if not secrets.compare_digest(password_hash(payload.password, salt), expected):
        raise HTTPException(401, "Неверная почта или пароль.")
    old_token = request.cookies.get(COOKIE)
    if old_token:
        db.query(LoginSession).filter_by(token_hash=token_hash(old_token)).delete()
    db.query(LoginSession).filter(LoginSession.expires <= now()).delete()
    token = secrets.token_urlsafe(32)
    db.add(LoginSession(token_hash=token_hash(token), user_id=user.id, expires=now() + SESSION_TIME))
    result = user_view(user)
    db.commit()
    response.set_cookie(COOKIE, token, max_age=int(SESSION_TIME.total_seconds()),
                        httponly=True, secure=SECURE_COOKIE, samesite="strict")
    return result


@app.post("/api/logout", status_code=204)
def logout(request: Request, response: Response, db: DB):
    token = request.cookies.get(COOKIE)
    if token:
        db.query(LoginSession).filter_by(token_hash=token_hash(token)).delete()
        db.commit()
    response.delete_cookie(COOKIE, secure=SECURE_COOKIE, httponly=True, samesite="strict")


@app.get("/api/me")
def me(user: CurrentUser):
    return user_view(user)


@app.get("/api/telegram")
def telegram_status(user: CurrentUser, db: DB):
    return {"bot": BOT_USERNAME, "linked": db.get(TelegramLink, user.id) is not None}


@app.post("/api/telegram/link")
def telegram_code(user: CurrentUser, db: DB):
    if not BOT_USERNAME:
        raise HTTPException(503, "Telegram-бот не настроен.")
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    if db.get(TelegramLink, user.id):
        raise HTTPException(409, "Сначала отключите текущую привязку.")
    code = secrets.token_urlsafe(24)
    db.merge(TelegramCode(user_id=user.id, digest=token_hash(code), expires=now() + timedelta(minutes=10)))
    db.commit()
    return {"url": f"https://t.me/{BOT_USERNAME}?start={code}"}


@app.delete("/api/telegram/link", status_code=204)
def unlink_telegram(user: CurrentUser, db: DB):
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    db.query(TelegramLink).filter_by(user_id=user.id).delete()
    db.query(TelegramCode).filter_by(user_id=user.id).delete()
    db.commit()


@app.get("/api/catalog")
def catalog(_user: CurrentUser):
    return CATALOG


def ticket_view(ticket, author):
    return {**{key: getattr(ticket, key) for key in
            ("id", "kind", "status", "details", "note", "created", "updated")}, "author": author}


def visible_tickets(user):
    query = select(Ticket, User.name).join(User, Ticket.author_id == User.id)
    return query.where(Ticket.author_id == user.id) if user.role == "employee" else query


@app.get("/api/tickets")
def list_tickets(user: CurrentUser, db: DB):
    rows = db.execute(visible_tickets(user).order_by(Ticket.created.desc(), Ticket.id.desc()))
    return [ticket_view(ticket, author) for ticket, author in rows]


@app.get("/api/tickets/{ticket_id}")
def get_ticket(ticket_id: int, user: CurrentUser, db: DB):
    row = db.execute(visible_tickets(user).where(Ticket.id == ticket_id)).first()
    if row is None:
        raise HTTPException(404, "Заявка не найдена.")
    events = db.execute(select(Event, User.name).join(User, Event.actor_id == User.id)
                        .where(Event.ticket_id == ticket_id).order_by(Event.id))
    return {**ticket_view(*row), "history": [
        {"status": event.status, "comment": event.comment, "actor": actor, "created": event.created}
        for event, actor in events
    ]}


def validate_details(kind, raw):
    fields = CATALOG[kind]["fields"]
    if set(raw) != {field["key"] for field in fields}:
        raise HTTPException(422, "Заполните все поля заявки.")
    details = {key: value.strip() for key, value in raw.items()}
    for field in fields:
        key, label, value = field["key"], field["label"], details[field["key"]]
        patterns = {"date": r"\d{4}-\d{2}-\d{2}", "month": r"\d{4}-(0[1-9]|1[0-2])",
                    "year": r"[1-9]\d{3}", "money": r"[0-9]{1,10}([.,][0-9]{1,2})?"}
        pattern = {"bic": r"[0-9]{9}", "account": r"[0-9]{20}"}.get(key, patterns.get(field["kind"]))
        try:
            if not value or (pattern and not re.fullmatch(pattern, value, flags=re.ASCII)):
                raise ValueError()
            if field["kind"] == "date":
                date.fromisoformat(value)
            if field["kind"] == "money" and float(value.replace(",", ".")) <= 0:
                raise ValueError()
        except ValueError:
            raise HTTPException(422, f"Проверьте поле «{label}».") from None
    if "start" in details and "end" in details and details["end"] < details["start"]:
        raise HTTPException(422, "Дата окончания должна быть не раньше даты начала.")
    return details


@app.post("/api/tickets", status_code=201)
def create_ticket(payload: NewTicket, user: CurrentUser, db: DB):
    if user.role != "employee":
        raise HTTPException(403, "Подавать заявки могут только сотрудники.")
    if payload.kind not in CATALOG:
        raise HTTPException(422, "Выберите вид заявки.")
    ticket = Ticket(author_id=user.id, kind=payload.kind, details=validate_details(payload.kind, payload.details),
                    note=payload.note.strip())
    db.add(ticket)
    db.flush()
    db.add(Event(ticket_id=ticket.id, actor_id=user.id, status="submitted", comment="", created=ticket.created))
    result = ticket_view(ticket, user.name)
    db.commit()
    return result


@app.patch("/api/tickets/{ticket_id}/status")
def change_status(ticket_id: int, payload: StatusChange, user: CurrentUser, db: DB):
    if user.role != "accountant":
        raise HTTPException(403, "Обрабатывать заявки может только бухгалтерия.")
    ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id).with_for_update())
    if ticket is None:
        raise HTTPException(404, "Заявка не найдена.")
    if payload.status not in TRANSITIONS[ticket.status]:
        raise HTTPException(409, "Статус уже изменился или действие недоступно.")
    comment = payload.comment.strip()
    if payload.status == "rejected" and not comment:
        raise HTTPException(422, "Укажите причину отклонения.")
    ticket.status = payload.status
    ticket.updated = now()
    db.add(Event(ticket_id=ticket.id, actor_id=user.id, status=ticket.status, comment=comment, created=ticket.updated))
    db.commit()
    return get_ticket(ticket_id, user, db)
