from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select

from book_adalat.domain.clock import Clock
from book_adalat.services.ledger import CreditLedger
from book_adalat.storage.database import Database
from book_adalat.storage.models import (
    AssetRow,
    BlobRow,
    CaseRow,
    GenerationCacheRow,
    RequestRow,
    RevokedIdRow,
    SeriesRow,
    SessionRow,
)
from book_adalat.storage.private_files import PrivateFileStore


def sweep_expired(
    *,
    db: Database,
    files: PrivateFileStore,
    ledger: CreditLedger,
    clock: Clock,
) -> dict[str, int]:
    """Purge expired sessions, expired blobs/media, stale idempotency keys, and orphan files."""
    now = clock.now()
    paths_to_delete: list[str] = []
    counts = {"sessions": 0, "blobs": 0, "cache": 0, "requests": 0, "orphans": 0, "revoked": 0}

    with db.write_transaction() as sess:
        # 1. Expired sessions -> detach attempts, revoke IDs, cascade delete.
        expired_sessions = sess.scalars(
            select(SessionRow).where(SessionRow.expires_at <= now)
        ).all()
        for session_row in expired_sessions:
            ledger.detach_scope_for_deletion(sess, owner_id=session_row.id, now=now)
            series_ids = sess.scalars(
                select(SeriesRow.id).where(SeriesRow.owner_id == session_row.id)
            ).all()
            for sid in series_ids:
                scope = f"private:{sid}"
                cache_rows = sess.scalars(
                    select(GenerationCacheRow).where(GenerationCacheRow.scope == scope)
                ).all()
                for crow in cache_rows:
                    sess.delete(crow)
                    counts["cache"] += 1
                blob_rows = sess.scalars(select(BlobRow).where(BlobRow.scope == scope)).all()
                for brow in blob_rows:
                    paths_to_delete.append(brow.private_path)
                    sess.delete(brow)
                    counts["blobs"] += 1
            sess.delete(session_row)
            counts["sessions"] += 1

        # 2. Expired generation cache entries (public/private).
        expired_cache = sess.scalars(
            select(GenerationCacheRow).where(GenerationCacheRow.expires_at <= now)
        ).all()
        for crow in expired_cache:
            sess.delete(crow)
            counts["cache"] += 1

        # 3. Expired blobs (uploads >1h, audio >24h). Mark linked assets expired first.
        expired_blobs = sess.scalars(select(BlobRow).where(BlobRow.expires_at <= now)).all()
        expired_blob_ids = {b.id for b in expired_blobs}
        if expired_blob_ids:
            linked_assets = sess.scalars(
                select(AssetRow).where(AssetRow.blob_id.in_(expired_blob_ids))
            ).all()
            for asset in linked_assets:
                asset.blob_id = None
                if asset.status == "ready":
                    asset.status = "expired"
            linked_cases = sess.scalars(
                select(CaseRow).where(CaseRow.upload_blob_id.in_(expired_blob_ids))
            ).all()
            for case_row in linked_cases:
                case_row.upload_blob_id = None
        for brow in expired_blobs:
            paths_to_delete.append(brow.private_path)
            sess.delete(brow)
            counts["blobs"] += 1

        # 4. Expired idempotency keys.
        res_req = sess.execute(delete(RequestRow).where(RequestRow.expires_at <= now))
        counts["requests"] = int(res_req.rowcount or 0)  # type: ignore[attr-defined]

        # 5. Expired revoked-ID records.
        res_rev = sess.execute(delete(RevokedIdRow).where(RevokedIdRow.expires_at <= now))
        counts["revoked"] = int(res_rev.rowcount or 0)  # type: ignore[attr-defined]

        # Compute live paths for orphan sweep while we hold the consistent view.
        live_paths = set(sess.scalars(select(BlobRow.private_path)).all())

    for rel in paths_to_delete:
        files.delete(rel)

    for disk_name in files.list_filenames():
        if disk_name not in live_paths:
            files.delete(disk_name)
            counts["orphans"] += 1

    return counts


def replay_revoked_erasures(*, db: Database, files: PrivateFileStore, now: datetime) -> int:
    """After restoring a backup, replay revoked_ids so deleted sessions/series stay inaccessible."""
    paths_to_delete: list[str] = []
    removed = 0
    with db.write_transaction() as sess:
        revoked = sess.scalars(select(RevokedIdRow)).all()
        for entry in revoked:
            if entry.kind == "session":
                row = sess.get(SessionRow, entry.id)
                if row is not None:
                    sess.delete(row)
                    removed += 1
            elif entry.kind == "series":
                srow = sess.get(SeriesRow, entry.id)
                if srow is not None:
                    scope = f"private:{entry.id}"
                    for brow in sess.scalars(select(BlobRow).where(BlobRow.scope == scope)).all():
                        paths_to_delete.append(brow.private_path)
                        sess.delete(brow)
                    for crow in sess.scalars(
                        select(GenerationCacheRow).where(GenerationCacheRow.scope == scope)
                    ).all():
                        sess.delete(crow)
                    sess.delete(srow)
                    removed += 1
        sess.flush()
    for path in paths_to_delete:
        files.delete(path)
    return removed
