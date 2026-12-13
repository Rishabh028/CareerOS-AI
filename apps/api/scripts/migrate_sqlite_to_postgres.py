from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Dict

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from core.config import get_settings
from db.models import (
    AgentRun,
    Application,
    Base,
    EmailEvent,
    IntegrationState,
    Job,
    ProfileChunk,
    ProfileDocument,
    User,
    UserJobScore,
    UserProfile,
)
from db.session import _normalize_sync_db_url


def _row_dict(row, model_cls, **overrides) -> dict:
    data = {col.name: getattr(row, col.name) for col in model_cls.__table__.columns}
    data.update(overrides)
    return data


def migrate(sqlite_path: Path, target_pg_url: str) -> Dict[str, int]:
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite DB not found: {sqlite_path}")

    src_engine = create_engine(f"sqlite:///{sqlite_path.as_posix()}", future=True)
    dst_url = _normalize_sync_db_url(target_pg_url)
    dst_engine = create_engine(dst_url, future=True)

    with dst_engine.begin() as conn:
        if dst_engine.dialect.name == "postgresql":
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.create_all(bind=conn)
        if dst_engine.dialect.name == "postgresql":
            for stmt in [
                "ALTER TABLE jobs ALTER COLUMN apply_url TYPE TEXT",
                "ALTER TABLE jobs ALTER COLUMN official_pdf_url TYPE TEXT",
                "ALTER TABLE email_events ALTER COLUMN action_url TYPE TEXT",
            ]:
                conn.execute(text(stmt))

    counts: Dict[str, int] = {
        "users": 0,
        "user_profile": 0,
        "profile_documents": 0,
        "profile_chunks": 0,
        "jobs": 0,
        "user_job_scores": 0,
        "applications": 0,
        "email_events": 0,
        "agent_runs": 0,
        "integration_state": 0,
    }

    user_id_map: Dict[str, str] = {}
    profile_id_map: Dict[str, str] = {}
    job_id_map: Dict[str, str] = {}
    app_id_map: Dict[str, str] = {}

    with Session(src_engine) as src, Session(dst_engine) as dst:
        # 1. Users (dedup by id or email)
        for u in src.execute(select(User)).scalars().all():
            existing = dst.get(User, u.id) or dst.execute(
                select(User).where(User.email == u.email)
            ).scalar_one_or_none()
            if existing is not None:
                user_id_map[u.id] = existing.id
                continue
            dst.add(User(**_row_dict(u, User)))
            user_id_map[u.id] = u.id
            counts["users"] += 1
        dst.commit()

        # 2. UserProfile (dedup/merge by id or mapped user_id)
        for p in src.execute(select(UserProfile)).scalars().all():
            mapped_uid = user_id_map.get(p.user_id, p.user_id) if p.user_id else None
            existing = dst.get(UserProfile, p.id)
            if existing is None and mapped_uid:
                existing = dst.execute(
                    select(UserProfile).where(UserProfile.user_id == mapped_uid)
                ).scalar_one_or_none()

            if existing is not None:
                profile_id_map[p.id] = existing.id
                # Upgrade empty/unverified starter profile with verified or richer SQLite profile
                if p.verification_status == "verified" or (
                    len(p.skills or []) > len(existing.skills or [])
                ):
                    for col in UserProfile.__table__.columns:
                        if col.name in {"id", "user_id", "created_at"}:
                            continue
                        setattr(existing, col.name, getattr(p, col.name))
                    counts["user_profile"] += 1
            else:
                dst.add(UserProfile(**_row_dict(p, UserProfile, user_id=mapped_uid)))
                profile_id_map[p.id] = p.id
                counts["user_profile"] += 1
        dst.commit()

        # 3. ProfileDocuments
        for d in src.execute(select(ProfileDocument)).scalars().all():
            mapped_pid = profile_id_map.get(d.profile_id, d.profile_id)
            existing = dst.get(ProfileDocument, d.id) or dst.execute(
                select(ProfileDocument).where(
                    ProfileDocument.profile_id == mapped_pid,
                    ProfileDocument.content_hash == d.content_hash,
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            dst.add(ProfileDocument(**_row_dict(d, ProfileDocument, profile_id=mapped_pid)))
            counts["profile_documents"] += 1
        dst.commit()

        # 4. ProfileChunks
        for c in src.execute(select(ProfileChunk)).scalars().all():
            mapped_pid = profile_id_map.get(c.profile_id, c.profile_id)
            existing = dst.get(ProfileChunk, c.id) or dst.execute(
                select(ProfileChunk).where(
                    ProfileChunk.profile_id == mapped_pid,
                    ProfileChunk.title == c.title,
                    ProfileChunk.source_doc == c.source_doc,
                    ProfileChunk.page_number == c.page_number,
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            dst.add(ProfileChunk(**_row_dict(c, ProfileChunk, profile_id=mapped_pid)))
            counts["profile_chunks"] += 1
        dst.commit()

        # 5. Jobs (dedup by id or external_hash)
        for j in src.execute(select(Job)).scalars().all():
            existing = dst.get(Job, j.id) or dst.execute(
                select(Job).where(Job.external_hash == j.external_hash)
            ).scalar_one_or_none()
            if existing is not None:
                job_id_map[j.id] = existing.id
                continue
            dst.add(Job(**_row_dict(j, Job)))
            job_id_map[j.id] = j.id
            counts["jobs"] += 1
        dst.commit()

        # 6. UserJobScores
        for s in src.execute(select(UserJobScore)).scalars().all():
            mapped_uid = user_id_map.get(s.user_id, s.user_id)
            mapped_jid = job_id_map.get(s.job_id, s.job_id)
            existing = dst.get(UserJobScore, s.id) or dst.execute(
                select(UserJobScore).where(
                    UserJobScore.user_id == mapped_uid,
                    UserJobScore.job_id == mapped_jid,
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            dst.add(
                UserJobScore(
                    **_row_dict(s, UserJobScore, user_id=mapped_uid, job_id=mapped_jid)
                )
            )
            counts["user_job_scores"] += 1
        dst.commit()

        # 7. Applications
        for a in src.execute(select(Application)).scalars().all():
            mapped_uid = user_id_map.get(a.user_id, a.user_id) if a.user_id else None
            mapped_jid = job_id_map.get(a.job_id, a.job_id)
            existing = dst.get(Application, a.id) or dst.execute(
                select(Application).where(
                    Application.user_id == mapped_uid,
                    Application.job_id == mapped_jid,
                )
            ).scalar_one_or_none()
            if existing is not None:
                app_id_map[a.id] = existing.id
                continue
            dst.add(
                Application(
                    **_row_dict(a, Application, user_id=mapped_uid, job_id=mapped_jid)
                )
            )
            app_id_map[a.id] = a.id
            counts["applications"] += 1
        dst.commit()

        # 8. EmailEvents
        for e in src.execute(select(EmailEvent)).scalars().all():
            mapped_uid = user_id_map.get(e.user_id, e.user_id) if e.user_id else None
            mapped_aid = app_id_map.get(e.application_id, e.application_id) if e.application_id else None
            existing = dst.get(EmailEvent, e.id) or dst.execute(
                select(EmailEvent).where(
                    EmailEvent.user_id == mapped_uid,
                    EmailEvent.gmail_message_id == e.gmail_message_id,
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            dst.add(
                EmailEvent(
                    **_row_dict(
                        e,
                        EmailEvent,
                        user_id=mapped_uid,
                        application_id=mapped_aid,
                    )
                )
            )
            counts["email_events"] += 1
        dst.commit()

        # 9. AgentRuns
        for r in src.execute(select(AgentRun)).scalars().all():
            if dst.get(AgentRun, r.id) is not None:
                continue
            dst.add(AgentRun(**_row_dict(r, AgentRun)))
            counts["agent_runs"] += 1
        dst.commit()

        # 10. IntegrationState (remap user suffix & preserve CONNECTED tokens)
        for st in src.execute(select(IntegrationState)).scalars().all():
            target_key = st.key
            if ":" in st.key:
                prefix, old_uid = st.key.split(":", 1)
                target_key = f"{prefix}:{user_id_map.get(old_uid, old_uid)}"
            existing = dst.get(IntegrationState, target_key)
            if existing is not None:
                if st.status == "CONNECTED" and existing.status != "CONNECTED":
                    existing.status = st.status
                    existing.metadata_json = st.metadata_json
                    counts["integration_state"] += 1
                continue
            dst.add(IntegrationState(**_row_dict(st, IntegrationState, key=target_key)))
            counts["integration_state"] += 1
        dst.commit()

    return counts


if __name__ == "__main__":
    settings = get_settings()
    sqlite_file = Path(os.environ.get("SOURCE_SQLITE_PATH", API_ROOT / "careeros_local.db"))
    pg_url = os.environ.get("TARGET_DATABASE_URL", settings.DATABASE_SYNC_URL)
    if pg_url.startswith("sqlite"):
        raise SystemExit(
            "Set TARGET_DATABASE_URL (or DATABASE_SYNC_URL in .env) to your PostgreSQL URL before migrating."
        )
    summary = migrate(sqlite_file, pg_url)
    print("Migration complete:", summary)
