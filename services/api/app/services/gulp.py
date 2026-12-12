"""Gulp session orchestration (S4 design §4, §6). Thin-router callable."""

import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal, cast

from gulp_shared.domain import mastery
from gulp_shared.domain import session as compose
from gulp_shared.domain.scheduling import Scheduling, apply_review
from gulp_shared.models import (
    Card,
    CardStatus,
    GulpSession,
    MasteryLadder,
    ReviewEvent,
    ReviewGrade,
    SessionScope,
    SessionStatus,
    Source,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.schemas.gulp import SessionCardOut, SessionOut

_WIRED_SCOPES = {SessionScope.daily, SessionScope.at_risk, SessionScope.free_explore}

_Reason = Literal["new", "due", "retest", "at_risk"]
_Daily = Literal["new", "learning", "known"]


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime | None) -> datetime | None:
    """Normalize to an aware (UTC) datetime.

    SQLite (dev/test) doesn't persist tzinfo on `DateTime(timezone=True)`
    columns, so a `Card` re-materialized from a fresh SELECT (e.g. after its
    prior in-memory instance was garbage-collected) comes back naive even
    though it was written as UTC. Postgres (prod) always round-trips aware
    values, so this is a no-op there.
    """
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def init_scheduling_on_accept(card: Card) -> None:
    if card.ladder is not None:
        return
    now = _now()
    card.ladder = MasteryLadder.read
    card.interval_days = 0.0
    card.ease = 2.3
    card.reps = 0
    card.lapses = 0
    card.next_review_at = now
    card.mastery_updated_at = now


def _accepted_cards(db: Session, owner_id: uuid.UUID) -> list[Card]:
    stmt = (
        select(Card)
        .join(Source, Card.source_id == Source.id)
        .where(
            Source.owner_id == owner_id,
            Source.deleted_at.is_(None),
            Card.deleted_at.is_(None),
            Card.status == CardStatus.accepted,
        )
    )
    return list(db.scalars(stmt))


def compose_session(
    db: Session, owner_id: uuid.UUID, *,
    target_minutes: int | None, scope_type: SessionScope,
) -> GulpSession:
    if scope_type not in _WIRED_SCOPES:
        raise ValueError("scope_unavailable")
    minutes = target_minutes or 5
    now = _now()
    # One active session per owner: abandon any prior active session so a
    # re-Start doesn't orphan it (composition is frozen per session; the fresh
    # one supersedes). `current_session` then returns this new session.
    for prev in db.scalars(
        select(GulpSession).where(
            GulpSession.owner_id == owner_id,
            GulpSession.status == SessionStatus.active,
        )
    ):
        prev.status = SessionStatus.abandoned
    cards = _accepted_cards(db, owner_id)

    due_ar, due, new = [], [], []
    for c in cards:
        ref = compose.CardRef(card_id=str(c.id), source_id=str(c.source_id))
        next_review_at = _aware(c.next_review_at)
        if c.reps == 0 and not c.lapses:
            if next_review_at is None or next_review_at <= now:
                new.append(ref)
        elif mastery.is_due(next_review_at, now):
            if mastery.is_at_risk(next_review_at, c.interval_days, now):
                due_ar.append(ref)
            else:
                due.append(ref)

    planned = compose.prioritize(due_ar, due, new, [], compose.cap_for(minutes))

    sess = GulpSession(
        owner_id=owner_id, scope_type=scope_type, target_minutes=minutes,
        planned_card_ids=[r.card_id for r in planned],
        status=SessionStatus.active, started_at=now,
    )
    db.add(sess)
    db.commit()
    return sess


def current_session(db: Session, owner_id: uuid.UUID) -> GulpSession | None:
    # Only a live `active` session is resumable. `abandoned` means superseded by
    # a newer Start (compose_session), so it must not resurface as "current"; a
    # `complete` session is done. There is at most one active session per owner.
    stmt = (
        select(GulpSession)
        .where(
            GulpSession.owner_id == owner_id,
            GulpSession.status == SessionStatus.active,
        )
        .order_by(GulpSession.created_at.desc())
        .limit(1)
    )
    return db.scalars(stmt).first()


def _recent_lapse(db: Session, card_id: uuid.UUID) -> bool:
    stmt = (
        select(ReviewEvent.grade)
        .where(ReviewEvent.card_id == card_id)
        .order_by(ReviewEvent.at.desc())
        .limit(2)
    )
    grades = [g for (g,) in db.execute(stmt)]
    return any(g == ReviewGrade.missed for g in grades)


def advance_from_current(
    db: Session, card: Card, sched: Scheduling, grade: str, is_mcq: bool,
) -> str:
    current = card.ladder.value if card.ladder else mastery.INITIAL_LADDER
    return mastery.advance_ladder(
        current, sched, grade, is_mcq=is_mcq,
        recent_lapse=_recent_lapse(db, card.id),
    )


def record_review(
    db: Session, session_id: uuid.UUID, owner_id: uuid.UUID, card_id: uuid.UUID,
    grade: str, response: str | None,
) -> Card:
    card = db.get(Card, card_id)
    if card is None:
        raise ValueError("card_not_found")
    sess = db.get(GulpSession, session_id)
    if sess is None or sess.owner_id != owner_id:
        raise ValueError("session_not_found")
    now = _now()
    retest = db.scalar(select(ReviewEvent.id).where(
        ReviewEvent.session_id == session_id, ReviewEvent.card_id == card_id,
        ReviewEvent.grade == ReviewGrade.missed,
    ).limit(1)) is not None
    db.add(ReviewEvent(
        owner_id=owner_id, session_id=session_id, card_id=card_id,
        grade=ReviewGrade(grade), response=response, at=now,
    ))
    is_mcq = card.card_type.value == "mcq"
    sched = apply_review(
        Scheduling(card.interval_days, card.ease, card.reps, card.lapses),
        grade, is_mcq=is_mcq,
    )
    card.interval_days = sched.interval_days
    card.ease = sched.ease
    card.reps = sched.reps
    card.lapses = sched.lapses
    # ±1-day de-sync to spread the daily load (C7), floored at 1 day: a passing
    # review always yields interval_days >= 1, and jitter must never collapse
    # that first interval to ~0 (which would resurface a just-learned card the
    # same day, defeating the minimum spacing).
    jitter = random.uniform(-1.0, 1.0)
    card.next_review_at = now + timedelta(days=max(1.0, sched.interval_days + jitter))
    card.last_reviewed_at = now
    # A same-session correction is practice. Require a spaced success before
    # promoting, and do not penalize the same lapse twice on the ladder.
    if retest or grade == "missed":
        card.next_review_at = now + timedelta(days=1)
    if not retest:
        card.ladder = MasteryLadder(advance_from_current(db, card, sched, grade, is_mcq))
    card.mastery_updated_at = now
    db.commit()
    return card


def _pending(db: Session, sess: GulpSession) -> list[tuple[Card, bool]]:
    """Project the same queue for resume and next-card. Retest each miss once."""
    planned = sess.planned_card_ids
    cards = {str(c.id): c for c in db.scalars(
        select(Card).join(Source, Card.source_id == Source.id).where(
            Card.id.in_([uuid.UUID(cid) for cid in planned]),
            Card.status == CardStatus.accepted,
            Card.deleted_at.is_(None), Source.deleted_at.is_(None),
            Source.owner_id == sess.owner_id,
        )
    )}
    grades: dict[str, list[ReviewGrade]] = {}
    for cid, grade in db.execute(
        select(ReviewEvent.card_id, ReviewEvent.grade)
        .where(ReviewEvent.session_id == sess.id)
        .order_by(ReviewEvent.at, ReviewEvent.id)
    ):
        grades.setdefault(str(cid), []).append(grade)
    unseen = [(cards[cid], False) for cid in planned if cid in cards and cid not in grades]
    retests = [(cards[cid], True) for cid, history in grades.items()
               if cid in cards and history == [ReviewGrade.missed]]
    return unseen + retests


def next_card_id(db: Session, session_id: uuid.UUID, owner_id: uuid.UUID) -> str | None:
    sess = db.get(GulpSession, session_id)
    if sess is None or sess.owner_id != owner_id:
        return None
    pending = _pending(db, sess)
    return str(pending[0][0].id) if pending else None


def snooze(db: Session, owner_id: uuid.UUID, card_id: uuid.UUID) -> None:
    card = db.get(Card, card_id)
    if card is None:
        raise ValueError("card_not_found")
    sess = current_session(db, owner_id)
    if sess and str(card_id) in sess.planned_card_ids:
        sess.planned_card_ids = [cid for cid in sess.planned_card_ids if cid != str(card_id)]
    card.next_review_at = _now() + timedelta(days=1)
    db.commit()


def complete_session(db: Session, session_id: uuid.UUID, owner_id: uuid.UUID) -> None:
    sess = db.get(GulpSession, session_id)
    if sess is None or sess.owner_id != owner_id:
        raise ValueError("session_not_found")
    sess.status = SessionStatus.complete
    sess.completed_at = _now()
    db.commit()


def _streak_days(db: Session, owner_id: uuid.UUID) -> int:
    stmt = select(GulpSession.completed_at).where(
        GulpSession.owner_id == owner_id,
        GulpSession.status == SessionStatus.complete,
        GulpSession.completed_at.is_not(None),
    ).order_by(GulpSession.completed_at.desc())
    days = sorted({c.date() for (c,) in db.execute(stmt)}, reverse=True)
    if not days:
        return 0
    streak, cursor = 0, _now().date()
    for d in days:
        if d == cursor or (cursor - d).days == 1:
            streak += 1
            cursor = d
        else:
            break
    return streak


def summarize(db: Session, session_id: uuid.UUID, owner_id: uuid.UUID) -> dict[str, int]:
    sess = db.get(GulpSession, session_id)
    if sess is None or sess.owner_id != owner_id:
        raise ValueError("session_not_found")
    stmt = select(ReviewEvent.card_id, ReviewEvent.grade).where(
        ReviewEvent.session_id == session_id,
        ReviewEvent.owner_id == owner_id,
    ).order_by(ReviewEvent.at)
    last: dict[str, str] = {}
    for cid, g in db.execute(stmt):
        last[str(cid)] = g.value
    reviewed = len(last)
    still_fuzzy = sum(1 for g in last.values() if g in ("fuzzy", "missed"))
    mastered = 0
    for cid in last:
        c = db.get(Card, uuid.UUID(cid))
        if c and c.ladder and c.ladder.value == "mastered":
            mastered += 1
    now = _now()
    due_count = sum(
        1 for c in _accepted_cards(db, owner_id)
        if (c.reps > 0 or c.lapses) and mastery.is_due(_aware(c.next_review_at), now)
    )
    from app.services.inbox import list_inbox
    return {
        "reviewed_count": reviewed,
        "newly_mastered": mastered,
        "still_fuzzy": still_fuzzy,
        "streak_days": _streak_days(db, owner_id),
        "due_count": due_count,
        "inbox_count": len(list_inbox(db, owner_id)),
    }


def _reason_for(card: Card, now: datetime) -> _Reason:
    if card.reps == 0 and not card.lapses:
        return "new"
    if mastery.is_at_risk(_aware(card.next_review_at), card.interval_days, now):
        return "at_risk"
    return "due"


def to_session_card_out(
    db: Session, card: Card, *, reason: _Reason | None = None
) -> SessionCardOut:
    ladder = card.ladder.value if card.ladder else mastery.INITIAL_LADDER
    src = db.get(Source, card.source_id) if card.source_id else None
    return SessionCardOut(
        id=card.id, card_type=card.card_type.value, prompt=card.prompt,
        options=card.options, answer=card.answer, explanation=card.explanation,
        source_title=src.title if src else None,
        reason=reason or _reason_for(card, _now()),
        daily=cast(_Daily, mastery.daily_state(ladder)),
    )


def to_session_out(db: Session, sess: GulpSession) -> SessionOut:
    cards = [
        to_session_card_out(db, card, reason="retest" if retest else None)
        for card, retest in _pending(db, sess)
    ]
    return SessionOut(
        id=sess.id, scope_type=sess.scope_type.value, target_minutes=sess.target_minutes,
        status=sess.status.value, started_at=sess.started_at, cards=cards,
    )
