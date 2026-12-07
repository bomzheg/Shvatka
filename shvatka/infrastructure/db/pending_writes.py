from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction, UOWTransaction

PENDING_WRITES = "pending_writes"


class TrackedSession(Session):
    pass


@event.listens_for(TrackedSession, "after_flush")
def _remember_flush(session: Session, _: UOWTransaction) -> None:
    session.info[PENDING_WRITES] = True


@event.listens_for(TrackedSession, "after_transaction_end")
def _forget_on_end(session: Session, transaction: SessionTransaction) -> None:
    # a savepoint ending doesn't make its writes durable, only the root one does
    if transaction.parent is None:
        session.info.pop(PENDING_WRITES, None)


def has_pending_writes(session: Session) -> bool:
    # flushed rows aren't in new/dirty any more, and in_transaction() is true after a read
    if session.info.get(PENDING_WRITES):
        return True
    if session.new or session.deleted:
        return True
    return any(session.is_modified(obj) for obj in session.dirty)
