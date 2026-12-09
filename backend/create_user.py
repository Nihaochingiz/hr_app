import argparse
import getpass
import re
import secrets

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from main import User, engine, password_hash


def main():
    parser = argparse.ArgumentParser(description="Create a rabotnichek account.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--role", required=True, choices=["employee", "accountant"])
    args = parser.parse_args()
    email, name = args.email.strip().lower(), args.name.strip()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+", email) or len(email) > 254 or not 1 <= len(name) <= 120:
        parser.error("Enter a valid email address and a name from 1 to 120 characters.")
    password = getpass.getpass("Password: ")
    if not 12 <= len(password) <= 256:
        parser.error("Use a password from 12 to 256 characters.")
    if password != getpass.getpass("Repeat password: "):
        parser.error("Passwords do not match.")
    salt = secrets.token_hex(16)
    try:
        with Session(engine) as db, db.begin():
            db.add(User(email=email, name=name, role=args.role,
                        password_hash=salt + ":" + password_hash(password, salt)))
    except IntegrityError:
        parser.exit(1, "An account with this email already exists.\n")
    print(f"Account created: {email} ({args.role})")


if __name__ == "__main__":
    main()
