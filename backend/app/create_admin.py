"""Create the first super administrator (production bootstrap, no demo data).
    python -m app.create_admin --email you@company.com --name "Your Name"
The password is read interactively (never passed on the command line)."""
import argparse
import getpass

from sqlalchemy import select

from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.main import ensure_profiles
from app.models import Role, User

ap = argparse.ArgumentParser()
ap.add_argument("--email", required=True)
ap.add_argument("--name", required=True)
a = ap.parse_args()
pw = getpass.getpass("Password (min 8, letters + numbers): ")
if len(pw) < 8 or pw.isdigit() or pw.isalpha():
    raise SystemExit("Password too weak")
Base.metadata.create_all(engine)
ensure_profiles()
db = SessionLocal()
if db.scalar(select(User).where(User.email == a.email.lower())):
    raise SystemExit("User exists")
db.add(User(email=a.email.lower(), full_name=a.name, role=Role.SUPER_ADMIN, password_hash=hash_password(pw)))
db.commit()
print("Super administrator created.")
