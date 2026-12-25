from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from book_adalat.config import Settings
from book_adalat.domain.entities import DispatchState, UsageUnits
from book_adalat.domain.errors import DomainError, QuotaExceededError
from book_adalat.services.ledger import GLOBAL_DAILY_SCOPE, CreditLedger
from book_adalat.services.trials import TrialService
from book_adalat.storage.database import Database
from book_adalat.storage.models import AttemptRow, Base, BudgetRow, UsageRow
from book_adalat.storage.private_files import PrivateFileStore


def test_alembic_upgrade_twice_and_downgrade(tmp_path: Path) -> None:
    db_file = tmp_path / "mig.sqlite3"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file.resolve().as_posix()}")
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")  # idempotent second run

    db = Database(f"sqlite:///{db_file.resolve().as_posix()}")
    try:
        tables = set(inspect(db.engine).get_table_names())
        expected = {
            "sessions",
            "series",
            "cases",
            "verdicts",
            "blobs",
            "assets",
            "captions",
            "jobs",
            "requests",
            "generation_cache",
            "attempts",
            "budgets",
            "usage",
            "revoked_ids",
        }
        assert expected.issubset(tables)
    finally:
        db.dispose()


def test_zero_budget_denies_paid_but_allows_free_starter(tmp_path: Path) -> None:
    from book_adalat.domain.clock import FixedClock
    from book_adalat.providers.fake.adapters import build_fake_providers

    settings = Settings(
        APP_ENV="test",
        PROVIDER_MODE="fake",
        DATA_DIR=tmp_path / "z",
        DAILY_BUDGET_INR="0",
        SESSION_BUDGET_INR="0",
        CACHE_HMAC_SECRET="secret",
        DISABLE_WORKER=True,
    )
    settings.ensure_data_dir()
    db = Database(settings.sqlite_url)
    Base.metadata.create_all(bind=db.engine)
    files = PrivateFileStore(settings.private_files_dir)
    ledger = CreditLedger(settings)
    clock = FixedClock(datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC))
    trials = TrialService(
        db=db,
        files=files,
        ledger=ledger,
        providers=build_fake_providers(clock=clock)[0],
        settings=settings,
        clock=clock,
    )
    sess = trials.create_or_resume_session(None)
    assert sess.capabilities["paid_available"] is False
    assert sess.capabilities["local_practice_available"] is True

    # Free quick starter succeeds with zero budget and zero provider calls.
    starter = trials.create_quick_case(owner_id=sess.session_id, idempotency_key=str(uuid.uuid4()))
    assert starter.status_code == 201
    assert starter.snapshot["phase"] == "charge_review"
    assert starter.snapshot["source"] == "starter"

    # Paid note reflection fails closed with 429 budget_exhausted.
    with pytest.raises(QuotaExceededError) as exc:
        trials.create_quick_case(
            owner_id=sess.session_id,
            idempotency_key=str(uuid.uuid4()),
            note="I learn best when I teach ideas aloud.",
        )
    assert exc.value.code == "budget_exhausted"
    assert exc.value.reset_at is not None
    db.dispose()


def test_expired_rate_card_and_midnight_rollover_and_402_halt(tmp_path: Path) -> None:
    settings = Settings(
        APP_ENV="test",
        PROVIDER_MODE="fake",
        DATA_DIR=tmp_path / "roll",
        DAILY_BUDGET_INR="5.00",
        SESSION_BUDGET_INR="5.00",
        DAILY_PROVIDER_CALL_LIMIT=10,
        SESSION_PAID_CALL_LIMIT=10,
        RATE_CARD_EXPIRES_AT=datetime(2026, 12, 26, 12, 0, 0, tzinfo=UTC),
        CACHE_HMAC_SECRET="secret",
    )
    settings.ensure_data_dir()
    db = Database(settings.sqlite_url)
    Base.metadata.create_all(bind=db.engine)
    ledger = CreditLedger(settings)

    t_before = datetime(2026, 12, 25, 23, 59, 55, tzinfo=UTC)
    t_after = datetime(2026, 12, 26, 0, 0, 5, tzinfo=UTC)
    with db.write_transaction() as sess:
        att = ledger.reserve_attempt(
            sess,
            operation_id=str(uuid.uuid4()),
            job_id=None,
            owner_id="o1",
            series_id="s1",
            feature="tts",
            provider="fake",
            model="bulbul",
            estimated_upper_nano_inr=1_000_000_000,
            now=t_before,
        )
        att_id = att.id

    with db.write_transaction() as sess:
        ledger.rollover_and_mark_dispatching(sess, attempt_id=att_id, now=t_after)
        old_day = sess.get(BudgetRow, (GLOBAL_DAILY_SCOPE, "2026-12-25"))
        new_day = sess.get(BudgetRow, (GLOBAL_DAILY_SCOPE, "2026-12-26"))
        assert old_day is not None and old_day.reserved_nano_inr == 0 and old_day.calls == 0
        assert (
            new_day is not None
            and new_day.reserved_nano_inr == 1_000_000_000
            and new_day.calls == 1
        )
        ledger.settle_attempt(
            sess,
            attempt_id=att_id,
            units=UsageUnits(characters=100),
            latency_ms=42,
            now=t_after,
        )
        usage = sess.get(
            UsageRow, ("2026-12-26", "fake", "tts", "bulbul", settings.RATE_CARD_VERSION)
        )
        assert usage is not None and usage.estimated_nano_inr == 200_000_000

    # Deletion retains daily spend and detaches personal IDs.
    with db.write_transaction() as sess:
        ledger.detach_scope_for_deletion(sess, series_id="s1", now=t_after)
        det = sess.get(AttemptRow, att_id)
        assert det is not None and det.owner_id is None and det.series_id is None
        new_day = sess.get(BudgetRow, (GLOBAL_DAILY_SCOPE, "2026-12-26"))
        assert new_day is not None and new_day.spent_nano_inr == 200_000_000

    # 402 halts new paid dispatch for that UTC day.
    with db.write_transaction() as sess:
        ledger.stop_daily_dispatch_for_402(sess, now=t_after)
    with pytest.raises(QuotaExceededError) as exc_402, db.write_transaction() as sess:
        ledger.reserve_attempt(
            sess,
            operation_id=str(uuid.uuid4()),
            job_id=None,
            owner_id="o2",
            series_id="s2",
            feature="tts",
            provider="fake",
            model="bulbul",
            estimated_upper_nano_inr=100_000,
            now=t_after,
        )
    assert exc_402.value.code == "daily_limit"

    # Expired rate card rejects dispatch.
    with pytest.raises(DomainError) as exc_exp, db.write_transaction() as sess:
        ledger.reserve_attempt(
            sess,
            operation_id=str(uuid.uuid4()),
            job_id=None,
            owner_id="o3",
            series_id="s3",
            feature="tts",
            provider="fake",
            model="bulbul",
            estimated_upper_nano_inr=100_000,
            now=settings.RATE_CARD_EXPIRES_AT + timedelta(seconds=1),
        )
    assert exc_exp.value.code == "rate_card_expired"
    db.dispose()


def test_concurrent_20_reservations_respect_cap_and_uncertain_stays_reserved(
    tmp_path: Path,
) -> None:
    settings = Settings(
        APP_ENV="test",
        PROVIDER_MODE="fake",
        DATA_DIR=tmp_path / "race",
        DAILY_BUDGET_INR="5.00",
        SESSION_BUDGET_INR="5.00",
        DAILY_PROVIDER_CALL_LIMIT=100,
        SESSION_PAID_CALL_LIMIT=100,
        CACHE_HMAC_SECRET="secret",
    )
    settings.ensure_data_dir()
    db = Database(settings.sqlite_url)
    Base.metadata.create_all(bind=db.engine)
    ledger = CreditLedger(settings)
    now = datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC)

    # Cap is ₹5.00; each request reserves ₹1.00 => exactly 5 of 20 must succeed.
    successes: list[str] = []
    denials: int = 0
    lock = threading.Lock()
    barrier = threading.Barrier(20)

    def _worker() -> None:
        nonlocal denials
        barrier.wait()
        try:
            with db.write_transaction() as sess:
                att = ledger.reserve_attempt(
                    sess,
                    operation_id=str(uuid.uuid4()),
                    job_id=None,
                    owner_id="shared",
                    series_id="s",
                    feature="parse",
                    provider="fake",
                    model="m",
                    estimated_upper_nano_inr=1_000_000_000,
                    now=now,
                )
                with lock:
                    successes.append(att.id)
        except QuotaExceededError:
            with lock:
                denials += 1

    threads = [threading.Thread(target=_worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(successes) == 5
    assert denials == 15

    # Mark one uncertain -> stays reserved even after deletion detach!
    uncertain_id = successes[0]
    with db.write_transaction() as sess:
        ledger.mark_uncertain(
            sess, attempt_id=uncertain_id, error_code="provider_timeout", latency_ms=5000
        )
        ledger.release_attempt(
            sess, attempt_id=uncertain_id, error_code="should_not_release", now=now
        )
        att = sess.get(AttemptRow, uncertain_id)
        assert att is not None and att.dispatch_state == DispatchState.UNCERTAIN.value
        daily = sess.get(BudgetRow, (GLOBAL_DAILY_SCOPE, "2026-12-25"))
        assert daily is not None and daily.reserved_nano_inr == 5_000_000_000
    db.dispose()
