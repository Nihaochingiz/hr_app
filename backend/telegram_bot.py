import json
import logging
import os
import re
from datetime import timedelta, timezone
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from catalog import CATALOG
from main import (
    BOT_USERNAME, TRANSITIONS, NewTicket, StatusChange, TelegramCode, TelegramLink, Ticket, User,
    change_status, create_ticket, engine, get_ticket, now, token_hash, visible_tickets,
)

STATUSES = {
    "submitted": "Подана",
    "in_progress": "В работе",
    "completed": "Выполнена",
    "rejected": "Отклонена",
}
ACTIONS = {"in_progress": "Взять в работу", "completed": "Выполнить", "rejected": "Отклонить"}
PAGE_SIZE = 8
DRAFT_SECONDS = 1800
MOSCOW = timezone(timedelta(hours=3))


class TelegramError(Exception):
    def __init__(self, status, retry_after=0):
        self.status = status
        self.retry_after = retry_after
        super().__init__(f"Telegram API returned {status}")


class Telegram:
    def __init__(self, token):
        self.url = f"https://api.telegram.org/bot{token}/"

    def call(self, method, **params):
        request = Request(self.url + method, data=json.dumps(params).encode(),
                          headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=45) as response:
                result = json.load(response)
        except HTTPError as error:
            with error:
                try:
                    wait = json.load(error).get("parameters", {}).get("retry_after", 0)
                except (ValueError, AttributeError):
                    wait = 0
            raise TelegramError(error.code, wait) from None
        if not result.get("ok"):
            raise TelegramError(result.get("error_code", 500))
        return result["result"]


def button(label, action):
    return {"text": label, "callback_data": action}


def ticket_number(ticket_id):
    return f"HR-{ticket_id:04d}"


def redeem_code(db, telegram_id, code):
    if not re.fullmatch(r"[A-Za-z0-9_-]{32}", code):
        raise HTTPException(422, "Откройте свежую ссылку из кабинета.")
    digest = token_hash(code)
    user_id = db.scalar(select(TelegramCode.user_id).where(TelegramCode.digest == digest))
    if user_id is None:
        raise HTTPException(422, "Ссылка истекла или уже использована.")
    db.execute(select(User.id).where(User.id == user_id).with_for_update())
    record = db.get(TelegramCode, user_id)
    if not record or record.digest != digest or record.expires <= now():
        raise HTTPException(422, "Ссылка истекла или уже использована.")
    if db.get(TelegramLink, user_id) or db.scalar(select(TelegramLink).where(TelegramLink.telegram_id == telegram_id)):
        raise HTTPException(409, "Одна из учётных записей уже привязана. Отключите привязку в кабинете.")
    db.add(TelegramLink(user_id=user_id, telegram_id=telegram_id))
    db.delete(record)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Одна из учётных записей уже привязана.") from None


class Bot:
    def __init__(self, telegram, session_factory=None):
        self.telegram = telegram
        self.session_factory = session_factory or (lambda: Session(engine))
        self.drafts = {}

    def send(self, chat, message, rows=()):
        for start in range(0, len(message), 1800):
            params = {"chat_id": chat, "text": message[start:start + 1800], "protect_content": True}
            if rows and start + 1800 >= len(message):
                params["reply_markup"] = {"inline_keyboard": rows}
            self.telegram.call("sendMessage", **params)

    def menu(self, chat, user):
        rows = [[button("Мои заявки" if user.role == "employee" else "Очередь заявок", "list:all:0")]]
        if user.role == "employee":
            rows.insert(0, [button("Новая заявка", "new")])
        role = "сотрудник" if user.role == "employee" else "бухгалтерия"
        self.send(chat, f"rabotnichek · {user.name}\nРоль: {role}", rows)

    def handle(self, update):
        callback = update.get("callback_query")
        message = callback.get("message", {}) if callback else update.get("message", {})
        sender = (callback or message).get("from", {})
        chat = message.get("chat", {})
        if chat.get("type") != "private" or chat.get("id") != sender.get("id") or not sender.get("id"):
            return
        chat_id = chat["id"]
        if callback:
            try:
                self.telegram.call("answerCallbackQuery", callback_query_id=callback["id"])
            except TelegramError as error:
                if error.status != 400:
                    raise
        content = message.get("text", "").strip() if not callback else ""
        command, _, argument = content.partition(" ")
        command = command.split("@", 1)[0]
        with self.session_factory() as db:
            try:
                if command == "/start" and argument:
                    redeem_code(db, chat_id, argument.strip())
                    self.drafts.pop(chat_id, None)
                user = db.scalar(select(User).join(TelegramLink).where(TelegramLink.telegram_id == chat_id))
                if not user:
                    self.drafts.pop(chat_id, None)
                    self.send(chat_id, "Войдите в веб-портал, откройте «Telegram» и перейдите по ссылке привязки.")
                elif callback:
                    self.action(chat_id, callback.get("data", ""), user, db)
                elif command in {"/start", "/menu", "/cancel"}:
                    self.drafts.pop(chat_id, None)
                    self.menu(chat_id, user)
                elif command == "/tickets":
                    self.drafts.pop(chat_id, None)
                    self.tickets(chat_id, user, db, "all", 0)
                elif command == "/search":
                    self.drafts.pop(chat_id, None)
                    self.search(chat_id, user, db, argument.strip())
                elif command == "/new":
                    self.action(chat_id, "new", user, db)
                elif content:
                    self.reply(chat_id, content, user, db)
                else:
                    self.send(chat_id, "Отправьте текст или откройте /menu.")
            except HTTPException as error:
                self.send(chat_id, error.detail)
            except ValidationError:
                self.send(chat_id, "Проверьте длину полей. Допустимо до 240 символов на поле и до 2000 в комментарии.")

    def action(self, chat, data, user, db):
        parts = data.split(":")
        action = parts[0]
        self.drafts.pop(chat, None)
        if data == "menu":
            self.menu(chat, user)
        elif data == "search":
            self.search(chat, user, db, "")
        elif data == "new" and user.role == "employee":
            self.send(chat, "Выберите вид заявки.", [[button(item["label"], "form:" + key)] for key, item in CATALOG.items()])
        elif action == "form" and len(parts) == 2 and parts[1] in CATALOG and user.role == "employee":
            self.form(chat, parts[1])
        elif action == "list" and len(parts) == 3 and parts[1] in {*STATUSES, "all"} and re.fullmatch(r"[0-9]{1,6}", parts[2]):
            self.tickets(chat, user, db, parts[1], int(parts[2]))
        elif action == "ticket" and len(parts) == 2 and re.fullmatch(r"[0-9]{1,10}", parts[1]):
            self.detail(chat, get_ticket(int(parts[1]), user, db), user)
        elif (action == "status" and len(parts) == 3 and re.fullmatch(r"[0-9]{1,10}", parts[1])
              and parts[2] in ACTIONS and user.role == "accountant"):
            ticket = get_ticket(int(parts[1]), user, db)
            if parts[2] not in TRANSITIONS[ticket["status"]]:
                raise HTTPException(409, "Статус изменился. Откройте заявку снова.")
            self.drafts[chat] = (monotonic(), "status", (ticket["id"], parts[2]))
            prompt = ("Укажите причину отклонения." if parts[2] == "rejected"
                      else "Отправьте комментарий или один дефис, чтобы продолжить без комментария.")
            self.send(chat, prompt, [[button("Отмена", f"ticket:{ticket['id']}")]])
        else:
            self.send(chat, "Действие недоступно. Откройте /menu.")

    def form(self, chat, kind):
        self.drafts[chat] = (monotonic(), "form", kind)
        item = CATALOG[kind]
        formats = {"date": "ГГГГ-ММ-ДД", "month": "ГГГГ-ММ", "year": "ГГГГ", "money": "например, 850,50"}
        fields = [field["label"] + (f" ({formats[field['kind']]})" if field["kind"] in formats else "")
                  for field in item["fields"]]
        lines = "\n".join(f"{i}. {label}" for i, label in enumerate(fields, 1))
        self.send(chat, f"{item['label']}\n\n"
                  f"Пришлите одним сообщением по одному значению на строку, без нумерации.\n\n"
                  f"{lines}\n\nПосле полей можно добавить комментарий.",
                  [[button("Отмена", "menu")]])

    def reply(self, chat, content, user, db):
        draft = self.drafts.get(chat)
        if not draft or monotonic() - draft[0] > DRAFT_SECONDS:
            self.drafts.pop(chat, None)
            self.menu(chat, user)
            return
        _, action, value = draft
        if action == "form":
            keys = [field["key"] for field in CATALOG[value]["fields"]]
            lines = content.splitlines()
            if len(lines) < len(keys):
                raise HTTPException(422, "Заполните все поля, по одному значению на строку.")
            ticket = create_ticket(NewTicket(kind=value, details=dict(zip(keys, lines)),
                                             note="\n".join(lines[len(keys):])), user, db)
            self.drafts.pop(chat, None)
            self.send(chat, f"{ticket_number(ticket['id'])} отправлена в бухгалтерию.",
                      [[button("Открыть заявку", f"ticket:{ticket['id']}")]])
        else:
            ticket_id, status = value
            comment = "" if content == "-" else content
            ticket = change_status(ticket_id, StatusChange(status=status, comment=comment), user, db)
            self.drafts.pop(chat, None)
            self.detail(chat, ticket, user)

    def tickets(self, chat, user, db, status, page):
        query = visible_tickets(user).order_by(Ticket.created.desc(), Ticket.id.desc())
        if status != "all":
            query = query.where(Ticket.status == status)
        found = db.execute(query.offset(page * PAGE_SIZE).limit(PAGE_SIZE + 1)).all()
        rows = [[button(f"{ticket_number(ticket.id)} · {CATALOG[ticket.kind]['label']} · {STATUSES[ticket.status]}",
                        f"ticket:{ticket.id}")] for ticket, _ in found[:PAGE_SIZE]]
        pagination = []
        if page:
            pagination.append(button("Назад", f"list:{status}:{page - 1}"))
        if len(found) > PAGE_SIZE:
            pagination.append(button("Далее", f"list:{status}:{page + 1}"))
        if pagination:
            rows.append(pagination)
        rows.extend([
            [button("Все", "list:all:0"), button("Новые", "list:submitted:0"), button("В работе", "list:in_progress:0")],
            [button("Выполненные", "list:completed:0"), button("Отклонённые", "list:rejected:0")],
            [button("Поиск", "search"), button("Меню", "menu")],
        ])
        self.send(chat, "Выберите заявку." if found else "В этом списке пока нет заявок.", rows)

    def search(self, chat, user, db, query):
        menu = [[button("К списку", "list:all:0"), button("Меню", "menu")]]
        if not query or len(query) > 120:
            self.send(chat, "Введите /search и номер, вид заявки или имя автора.", menu)
            return
        kind_matches = [key for key, item in CATALOG.items() if query.casefold() in item["label"].casefold()]
        conditions = [Ticket.kind.in_(kind_matches), User.name.icontains(query, autoescape=True)]
        number = re.fullmatch(r"(?:HR-)?([0-9]{1,10})", query, flags=re.IGNORECASE)
        if number and int(number[1]) <= 2147483647:
            conditions.append(Ticket.id == int(number[1]))
        found = db.execute(visible_tickets(user).where(or_(*conditions))
                           .order_by(Ticket.created.desc(), Ticket.id.desc()).limit(PAGE_SIZE + 1)).all()
        rows = [[button(f"{ticket_number(ticket.id)} · {CATALOG[ticket.kind]['label']}", f"ticket:{ticket.id}")]
                for ticket, _ in found[:PAGE_SIZE]]
        message = "Выберите заявку." if found else "По запросу ничего не найдено."
        if len(found) > PAGE_SIZE:
            message += " Уточните запрос, чтобы сузить список."
        self.send(chat, message, rows + menu)

    def detail(self, chat, ticket, user):
        item = CATALOG[ticket["kind"]]
        lines = [f"{ticket_number(ticket['id'])} · {item['label']}", STATUSES[ticket["status"]], f"Автор: {ticket['author']}"]
        lines.extend(f"{field['label']}: {ticket['details'][field['key']]}" for field in item["fields"])
        if ticket["note"]:
            lines.append("Комментарий сотрудника: " + ticket["note"])
        lines.append("\nИстория обработки (МСК)")
        for event in ticket["history"]:
            lines.append(f"{event['created'].astimezone(MOSCOW):%d.%m.%Y %H:%M} · {STATUSES[event['status']]} · {event['actor']}")
            if event["comment"]:
                lines.append(event["comment"])
        rows = []
        if user.role == "accountant":
            rows.extend([button(label, f"status:{ticket['id']}:{status}")]
                        for status, label in ACTIONS.items() if status in TRANSITIONS[ticket["status"]])
        rows.append([button("К списку", "list:all:0"), button("Меню", "menu")])
        self.send(chat, "\n".join(lines), rows)


def run():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token) or not BOT_USERNAME:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN and TELEGRAM_BOT_USERNAME in .env.")
    try:
        telegram = Telegram(token)
        profile = telegram.call("getMe")
        if profile.get("username", "").lower() != BOT_USERNAME.lower():
            raise SystemExit("TELEGRAM_BOT_USERNAME does not match the token.")
        telegram.call("setMyCommands", commands=[
            {"command": "menu", "description": "Открыть меню"},
            {"command": "tickets", "description": "Посмотреть заявки"},
            {"command": "search", "description": "Найти заявку"},
            {"command": "new", "description": "Подать заявку (для сотрудника)"},
            {"command": "cancel", "description": "Отменить ввод"},
        ])
    except (TelegramError, URLError, TimeoutError, ValueError):
        raise SystemExit("Could not initialize the Telegram bot. Check the token and connection.") from None

    bot = Bot(telegram)
    offset = 0
    logging.info("Telegram bot started")
    while True:
        try:
            updates = telegram.call("getUpdates", offset=offset, timeout=30, allowed_updates=["message", "callback_query"])
            for update in updates:
                try:
                    bot.handle(update)
                except TelegramError as error:
                    if error.status not in {400, 403}:
                        raise
                offset = update["update_id"] + 1
        except TelegramError as error:
            logging.warning("Telegram request failed with status %s", error.status)
            sleep(max(3, error.retry_after))
        except (URLError, TimeoutError, SQLAlchemyError, ValueError):
            logging.warning("Temporary transport or database error")
            sleep(3)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()
