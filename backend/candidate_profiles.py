from fastapi import HTTPException
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from .contracts import Candidate
from .records import new_id, store
from .schema import candidate_options, candidates, notifications


def candidate_profile(db, user_id, *, lock=False):
    statement = select(candidates).where(candidates.c.userId == user_id)
    if lock:
        statement = statement.with_for_update()
    row = db.execute(statement).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Candidate profile not found")
    return row


def notification_enabled(db, user_id, path, *, in_app=False):
    if path.startswith("/candidate/applications/") and not path.endswith("/exam"):
        category = "applicationUpdates"
    elif path.startswith("/candidate/interviews"):
        category = "interviewUpdates"
    else:
        return True
    preferences = db.scalar(select(candidate_options.c.preferences).where(candidate_options.c.userId == user_id)) or {}
    return preferences.get(category, True) and (not in_app or preferences.get("inAppUpdates", True))


def candidate_notice(db, user_id, message, path):
    if user_id and notification_enabled(db, user_id, path, in_app=True):
        db.execute(insert(notifications).values(id=new_id(), recipientId=user_id, message=message[:300], path=path, read=False))


def claim_verified_profile(db, account):
    email = account["email"]
    match = select(candidates.c.id, candidates.c.userId).where(candidates.c.emailKey == email).with_for_update()
    existing = db.execute(match).one_or_none()
    if not existing:
        values = Candidate(name=account["name"], email=email).model_dump(mode="json")
        try:
            with db.begin_nested():
                store(db, candidates, {**values, "userId": account["id"]})
        except IntegrityError:
            existing = db.execute(match).one_or_none()
            if not existing:
                raise
    if existing:
        if existing.userId and existing.userId != account["id"]:
            raise HTTPException(409, "This candidate profile is already linked. Contact the recruiting team.")
        db.execute(update(candidates).where(candidates.c.id == existing.id).values(userId=account["id"]))
    candidate_notice(db, account["id"], "Your email is verified. Welcome to HireFlow.", "/candidate/profile")
