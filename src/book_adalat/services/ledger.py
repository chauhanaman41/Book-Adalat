from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from book_adalat.config import Settings
from book_adalat.domain.entities import DispatchState, UsageUnits
from book_adalat.domain.errors import DomainError, QuotaExceededError
from book_adalat.domain.pricing import RateCard, compute_cost_nano_inr, default_rate_card
from book_adalat.storage.models import AttemptRow, BudgetRow, UsageRow

GLOBAL_DAILY_SCOPE = "global:daily"
MAX_ATTEMPTS_PER_OPERATION = 2


def utc_day_str(now: datetime) -> str:
    return now.astimezone(UTC).strftime("%Y-%m-%d")


def next_utc_midnight(now: datetime) -> datetime:
    cur = now.astimezone(UTC)
    tomorrow = cur.date() + timedelta(days=1)
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, 0, 0, 0, tzinfo=UTC)


def session_scope(owner_id: str) -> str:
    return f"session:{owner_id}"


def build_rate_card(settings: Settings) -> RateCard:
    return default_rate_card(
        version=settings.RATE_CARD_VERSION,
        expires_at=settings.RATE_CARD_EXPIRES_AT,
    )


def _get_or_create_budget(sess: Session, scope: str, window: str) -> BudgetRow:
    row = sess.get(BudgetRow, (scope, window))
    if row is None:
        row = BudgetRow(
            scope=scope,
            window=window,
            reserved_nano_inr=0,
            spent_nano_inr=0,
            calls=0,
        )
        sess.add(row)
        sess.flush()
    return row


def _get_or_create_usage(
    sess: Session,
    *,
    utc_day: str,
    provider: str,
    feature: str,
    model: str,
    rate_version: str,
) -> UsageRow:
    row = sess.get(UsageRow, (utc_day, provider, feature, model, rate_version))
    if row is None:
        row = UsageRow(
            utc_day=utc_day,
            provider=provider,
            feature=feature,
            model=model,
            rate_version=rate_version,
        )
        sess.add(row)
        sess.flush()
    return row


class CreditLedger:
    """Enforces atomic reservations, daily/session caps, attempt accounting, and settlement."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.rate_card = build_rate_card(settings)

    def has_paid_capacity(self, sess: Session, *, owner_id: str, now: datetime) -> bool:
        if self.rate_card.is_expired(now):
            return False
        daily_budget = self.settings.daily_budget_nano_inr
        session_budget = self.settings.session_budget_nano_inr
        if daily_budget <= 0 or session_budget <= 0:
            return False
        day = utc_day_str(now)
        daily = sess.get(BudgetRow, (GLOBAL_DAILY_SCOPE, day))
        if daily is not None and (
            daily.calls >= self.settings.DAILY_PROVIDER_CALL_LIMIT
            or daily.spent_nano_inr + daily.reserved_nano_inr >= daily_budget
        ):
            return False
        session_row = sess.get(BudgetRow, (session_scope(owner_id), "lifetime"))
        return not (
            session_row is not None
            and (
                session_row.calls >= self.settings.SESSION_PAID_CALL_LIMIT
                or session_row.spent_nano_inr + session_row.reserved_nano_inr >= session_budget
            )
        )

    def reserve_attempt(
        self,
        sess: Session,
        *,
        operation_id: str,
        job_id: str | None,
        owner_id: str,
        series_id: str | None,
        feature: str,
        provider: str,
        model: str,
        estimated_upper_nano_inr: int,
        now: datetime,
        is_paid_call: bool = True,
        allow_third_poll: bool = False,
    ) -> AttemptRow:
        """Reserve budget and create a PREPARED attempt row inside the caller's write transaction."""
        simulation = (
            self.settings.APP_ENV == "local"
            and self.settings.PROVIDER_MODE == "fake"
            and provider == "fake"
        )
        if not simulation:
            self.rate_card.ensure_valid(now)

        day = utc_day_str(now)
        reset_at = next_utc_midnight(now)
        daily_row = _get_or_create_budget(sess, GLOBAL_DAILY_SCOPE, day)

        if daily_row.calls + 1 > self.settings.DAILY_PROVIDER_CALL_LIMIT:
            raise QuotaExceededError(
                "daily_limit",
                "Daily provider request limit reached.",
                reset_at=reset_at,
            )

        if not is_paid_call or simulation:
            # Read-only polls count against DAILY_PROVIDER_CALL_LIMIT, not monetary spend or paid-write cap.
            existing_count = len(
                sess.scalars(
                    select(AttemptRow.id).where(AttemptRow.operation_id == operation_id)
                ).all()
            )
            daily_row.calls += 1
            attempt = AttemptRow(
                id=str(uuid.uuid4()),
                operation_id=operation_id,
                attempt_number=existing_count + 1,
                job_id=job_id,
                owner_id=owner_id,
                series_id=series_id,
                utc_day=day,
                feature=feature,
                provider=provider,
                model=model,
                dispatch_state=DispatchState.PREPARED.value,
                rate_version=self.rate_card.version,
                reserved_nano_inr=0,
                settled_nano_inr=0,
            )
            sess.add(attempt)
            sess.flush()
            return attempt

        daily_budget = self.settings.daily_budget_nano_inr
        session_budget = self.settings.session_budget_nano_inr
        if daily_budget <= 0 or session_budget <= 0:
            raise QuotaExceededError(
                "budget_exhausted",
                "Paid operations are disabled until positive budgets are authorized.",
                reset_at=reset_at,
            )

        existing_attempts = sess.scalars(
            select(AttemptRow)
            .where(AttemptRow.operation_id == operation_id)
            .order_by(AttemptRow.attempt_number.asc())
        ).all()
        if not allow_third_poll and len(existing_attempts) >= MAX_ATTEMPTS_PER_OPERATION:
            raise DomainError(
                "attempts_exhausted",
                "Maximum retry allowance reached for this operation.",
                status_code=409,
                retryable=False,
            )
        if any(a.dispatch_state == DispatchState.UNCERTAIN.value for a in existing_attempts):
            raise DomainError(
                "reconciliation_pending",
                "Previous attempt outcome is uncertain; reconciliation is required before retrying.",
                status_code=409,
                retryable=False,
            )

        sess_row = _get_or_create_budget(sess, session_scope(owner_id), "lifetime")
        if sess_row.calls + 1 > self.settings.SESSION_PAID_CALL_LIMIT:
            raise QuotaExceededError(
                "session_limit",
                "Session paid call limit reached.",
            )

        reserve = max(0, estimated_upper_nano_inr)
        if daily_row.spent_nano_inr + daily_row.reserved_nano_inr + reserve > daily_budget:
            raise QuotaExceededError(
                "budget_exhausted",
                "Daily budget allowance cannot cover this operation.",
                reset_at=reset_at,
            )
        if sess_row.spent_nano_inr + sess_row.reserved_nano_inr + reserve > session_budget:
            raise QuotaExceededError(
                "budget_exhausted",
                "Session budget allowance cannot cover this operation.",
            )

        daily_row.calls += 1
        daily_row.reserved_nano_inr += reserve
        sess_row.calls += 1
        sess_row.reserved_nano_inr += reserve

        usage = _get_or_create_usage(
            sess,
            utc_day=day,
            provider=provider,
            feature=feature,
            model=model,
            rate_version=self.rate_card.version,
        )
        usage.reserved_nano_inr += reserve

        attempt = AttemptRow(
            id=str(uuid.uuid4()),
            operation_id=operation_id,
            attempt_number=len(existing_attempts) + 1,
            job_id=job_id,
            owner_id=owner_id,
            series_id=series_id,
            utc_day=day,
            feature=feature,
            provider=provider,
            model=model,
            dispatch_state=DispatchState.PREPARED.value,
            rate_version=self.rate_card.version,
            reserved_nano_inr=reserve,
            settled_nano_inr=0,
        )
        sess.add(attempt)
        sess.flush()
        return attempt

    def rollover_and_mark_dispatching(
        self,
        sess: Session,
        *,
        attempt_id: str,
        now: datetime,
    ) -> AttemptRow:
        """Recheck limits at actual dispatch, rolling unsent reservation across UTC midnight if needed."""
        attempt = sess.get(AttemptRow, attempt_id)
        if attempt is None:
            raise DomainError("attempt_missing", "Attempt record not found.", status_code=404)
        if self.settings.APP_ENV == "local" and (attempt.provider == "fake") != (
            self.settings.PROVIDER_MODE == "fake"
        ):
            raise DomainError(
                "provider_changed",
                "This request belongs to another provider mode.",
                status_code=409,
            )
        if not (self.settings.APP_ENV == "local" and attempt.provider == "fake"):
            self.rate_card.ensure_valid(now)
        if attempt.dispatch_state != DispatchState.PREPARED.value:
            return attempt

        current_day = utc_day_str(now)
        if attempt.utc_day != current_day:
            old_daily = _get_or_create_budget(sess, GLOBAL_DAILY_SCOPE, attempt.utc_day)
            new_daily = _get_or_create_budget(sess, GLOBAL_DAILY_SCOPE, current_day)
            daily_budget = self.settings.daily_budget_nano_inr

            if (
                new_daily.calls + 1 > self.settings.DAILY_PROVIDER_CALL_LIMIT
                or new_daily.spent_nano_inr
                + new_daily.reserved_nano_inr
                + attempt.reserved_nano_inr
                > daily_budget
            ):
                # Cancel reservation on old day and decline admission on new day.
                self.release_attempt(
                    sess, attempt_id=attempt_id, error_code="budget_exhausted", now=now
                )
                raise QuotaExceededError(
                    "budget_exhausted",
                    "New UTC day budget cannot admit rolled-over operation.",
                    reset_at=next_utc_midnight(now),
                )

            old_daily.calls = max(0, old_daily.calls - 1)
            old_daily.reserved_nano_inr = max(
                0, old_daily.reserved_nano_inr - attempt.reserved_nano_inr
            )
            new_daily.calls += 1
            new_daily.reserved_nano_inr += attempt.reserved_nano_inr
            attempt.utc_day = current_day

        attempt.dispatch_state = DispatchState.DISPATCHING.value
        sess.flush()
        return attempt

    def settle_attempt(
        self,
        sess: Session,
        *,
        attempt_id: str,
        units: UsageUnits,
        latency_ms: int,
        now: datetime,
        external_id: str | None = None,
        charged_failure: bool = False,
        error_code: str | None = None,
        confirmed_cost_nano_inr: int | None = None,
    ) -> int:
        """Settle an attempt exactly once against its original UTC day."""
        attempt = sess.get(AttemptRow, attempt_id)
        if attempt is None:
            return 0
        if attempt.dispatch_state in {
            DispatchState.SETTLED.value,
            DispatchState.RELEASED.value,
            DispatchState.FAILED_CHARGED.value,
        }:
            return attempt.settled_nano_inr

        cost = (
            confirmed_cost_nano_inr
            if confirmed_cost_nano_inr is not None
            else (
                compute_cost_nano_inr(attempt.feature, units, self.rate_card)
                if attempt.reserved_nano_inr > 0
                else 0
            )
        )
        reserved = attempt.reserved_nano_inr

        daily_row = _get_or_create_budget(sess, GLOBAL_DAILY_SCOPE, attempt.utc_day)
        daily_row.reserved_nano_inr = max(0, daily_row.reserved_nano_inr - reserved)
        daily_row.spent_nano_inr += cost

        if attempt.owner_id:
            sess_row = _get_or_create_budget(sess, session_scope(attempt.owner_id), "lifetime")
            sess_row.reserved_nano_inr = max(0, sess_row.reserved_nano_inr - reserved)
            sess_row.spent_nano_inr += cost

        usage = _get_or_create_usage(
            sess,
            utc_day=attempt.utc_day,
            provider=attempt.provider,
            feature=attempt.feature,
            model=attempt.model,
            rate_version=attempt.rate_version,
        )
        usage.calls += 1
        if charged_failure:
            usage.charged_failures += 1
        usage.input_tokens += units.input_tokens
        usage.cached_input_tokens += min(units.cached_input_tokens, units.input_tokens)
        usage.output_tokens += units.output_tokens
        usage.reasoning_tokens += min(units.reasoning_tokens, units.output_tokens)
        usage.characters += units.characters
        usage.audio_seconds_billed += units.audio_seconds_billed
        usage.pages += units.pages
        usage.estimated_nano_inr += cost
        if confirmed_cost_nano_inr is not None:
            usage.confirmed_nano_inr += confirmed_cost_nano_inr
        usage.latency_ms_sum += max(0, latency_ms)

        attempt.settled_nano_inr = cost
        attempt.units_json = json.dumps(units.to_dict())
        attempt.latency_ms = max(0, latency_ms)
        attempt.external_id = external_id or attempt.external_id
        attempt.error_code = error_code
        attempt.settled_at = now
        attempt.dispatch_state = (
            DispatchState.FAILED_CHARGED.value if charged_failure else DispatchState.SETTLED.value
        )
        sess.flush()
        return cost

    def release_attempt(
        self,
        sess: Session,
        *,
        attempt_id: str,
        error_code: str,
        now: datetime,
    ) -> None:
        """Release unused reservation on confirmed nonacceptance or cancellation before dispatch."""
        attempt = sess.get(AttemptRow, attempt_id)
        if attempt is None:
            return
        if attempt.dispatch_state in {
            DispatchState.SETTLED.value,
            DispatchState.RELEASED.value,
            DispatchState.FAILED_CHARGED.value,
            DispatchState.UNCERTAIN.value,
        }:
            return

        reserved = attempt.reserved_nano_inr
        daily_row = _get_or_create_budget(sess, GLOBAL_DAILY_SCOPE, attempt.utc_day)
        daily_row.reserved_nano_inr = max(0, daily_row.reserved_nano_inr - reserved)
        if attempt.owner_id:
            sess_row = _get_or_create_budget(sess, session_scope(attempt.owner_id), "lifetime")
            sess_row.reserved_nano_inr = max(0, sess_row.reserved_nano_inr - reserved)

        attempt.dispatch_state = DispatchState.RELEASED.value
        attempt.error_code = error_code
        attempt.settled_nano_inr = 0
        attempt.settled_at = now
        sess.flush()

    def mark_uncertain(
        self,
        sess: Session,
        *,
        attempt_id: str,
        error_code: str,
        latency_ms: int = 0,
    ) -> None:
        """Keep reservation locked and block automatic replay when outcome is ambiguous."""
        attempt = sess.get(AttemptRow, attempt_id)
        if attempt is None:
            return
        if attempt.dispatch_state in {
            DispatchState.SETTLED.value,
            DispatchState.RELEASED.value,
            DispatchState.FAILED_CHARGED.value,
        }:
            return
        attempt.dispatch_state = DispatchState.UNCERTAIN.value
        attempt.error_code = error_code
        attempt.latency_ms = max(0, latency_ms)
        sess.flush()

    def record_cache_hit(
        self,
        sess: Session,
        *,
        provider: str,
        feature: str,
        model: str,
        now: datetime,
    ) -> None:
        usage = _get_or_create_usage(
            sess,
            utc_day=utc_day_str(now),
            provider=provider,
            feature=feature,
            model=model,
            rate_version=self.rate_card.version,
        )
        usage.hits += 1
        sess.flush()

    def detach_scope_for_deletion(
        self,
        sess: Session,
        *,
        owner_id: str | None = None,
        series_id: str | None = None,
        now: datetime,
    ) -> None:
        """Detach personal IDs from attempts on erasure. Never release disputed/uncertain reservations."""
        stmt = select(AttemptRow)
        if series_id is not None:
            stmt = stmt.where(AttemptRow.series_id == series_id)
        elif owner_id is not None:
            stmt = stmt.where(AttemptRow.owner_id == owner_id)
        else:
            return

        rows = sess.scalars(stmt).all()
        for row in rows:
            if row.dispatch_state == DispatchState.PREPARED.value:
                self.release_attempt(sess, attempt_id=row.id, error_code="deleted", now=now)
            # Detach personal associations while keeping UTC daily accounting/unresolved reservation intact.
            row.job_id = None
            row.owner_id = None
            row.series_id = None
        sess.flush()

    def stop_daily_dispatch_for_402(self, sess: Session, *, now: datetime) -> None:
        """On provider 402, saturate daily budget reservation floor so new paid dispatch halts."""
        day = utc_day_str(now)
        daily = _get_or_create_budget(sess, GLOBAL_DAILY_SCOPE, day)
        cap = self.settings.daily_budget_nano_inr
        if daily.spent_nano_inr + daily.reserved_nano_inr < cap:
            daily.calls = max(daily.calls, self.settings.DAILY_PROVIDER_CALL_LIMIT)
        sess.flush()
