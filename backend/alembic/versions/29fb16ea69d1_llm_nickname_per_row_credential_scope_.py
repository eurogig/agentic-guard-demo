"""llm nickname, per-row credential scope, prompt provider prefs

Revision ID: 29fb16ea69d1
Revises: 6f074dc81339
Create Date: 2026-08-28 10:55:36.668472

Data migration note: LlmProviderConfig.credential_scope used to be keyed
only by provider type (e.g. "llm:openai"), so two rows of the same
provider shared one `credentials` row -- activating a second same-provider
config would silently use (or clobber) the first one's key. This revision
re-keys existing `credentials` rows to the new per-row scope
("llm:{id}:{provider}") by copying ciphertext byte-for-byte (never
decrypting/re-encrypting) so a row that was already undecryptable stays
exactly as broken, and a row that shared an old scope with N others ends
up with N independent, correctly-valued copies -- lossless duplication,
not a merge.

Downgrade is intentionally lossy: if two now-independent rows had their
keys rotated separately after this migration, only the first-encountered
row's ciphertext "wins" when re-collapsing them back onto one shared old
scope. There is no way to un-split two independently-rotated keys back
into a single slot without discarding one of them.
"""
from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '29fb16ea69d1'
down_revision: Union[str, None] = '6f074dc81339'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _old_scope(kind: str, provider: str) -> str:
    return f"llm:{provider}" if kind == "direct" else f"llm:gateway:{provider}"


def _new_scope(row_id: int, kind: str, provider: str) -> str:
    return f"llm:{row_id}:{provider}" if kind == "direct" else f"llm:gateway:{row_id}:{provider}"


def upgrade() -> None:
    with op.batch_alter_table("llm_provider_config") as batch_op:
        batch_op.add_column(sa.Column("nickname", sa.String(length=128), nullable=True))

    # --- re-key credentials to the new per-row scope (data migration) ---
    conn = op.get_bind()
    llm_rows = conn.execute(sa.text("SELECT id, kind, provider FROM llm_provider_config")).fetchall()
    now = datetime.now(timezone.utc)

    for row in llm_rows:
        old_scope = _old_scope(row.kind, row.provider)
        new_scope = _new_scope(row.id, row.kind, row.provider)
        cred_rows = conn.execute(
            sa.text("SELECT key_name, secret_encrypted, is_secret FROM credentials WHERE scope = :s"),
            {"s": old_scope},
        ).fetchall()
        for cred in cred_rows:
            existing = conn.execute(
                sa.text("SELECT id FROM credentials WHERE scope = :s AND key_name = :k"),
                {"s": new_scope, "k": cred.key_name},
            ).fetchone()
            if existing:
                conn.execute(
                    sa.text(
                        "UPDATE credentials SET secret_encrypted = :v, is_secret = :sec, updated_at = :now "
                        "WHERE id = :id"
                    ),
                    {"v": cred.secret_encrypted, "sec": cred.is_secret, "now": now, "id": existing.id},
                )
            else:
                conn.execute(
                    sa.text(
                        "INSERT INTO credentials (scope, key_name, secret_encrypted, is_secret, created_at, updated_at) "
                        "VALUES (:s, :k, :v, :sec, :now, :now)"
                    ),
                    {"s": new_scope, "k": cred.key_name, "v": cred.secret_encrypted, "sec": cred.is_secret, "now": now},
                )

    # Delete old shared-scope rows only after every referencing config row
    # has been copied above.
    old_scopes = {_old_scope(r.kind, r.provider) for r in llm_rows}
    for old_scope in old_scopes:
        conn.execute(sa.text("DELETE FROM credentials WHERE scope = :s"), {"s": old_scope})

    with op.batch_alter_table("demo_prompts") as batch_op:
        batch_op.add_column(sa.Column("preferred_llm_provider_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("preferred_model", sa.String(length=128), nullable=True))
        batch_op.create_foreign_key(
            "fk_demo_prompts_preferred_llm_provider_id",
            "llm_provider_config",
            ["preferred_llm_provider_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.drop_column("preferred_llm")


def downgrade() -> None:
    with op.batch_alter_table("demo_prompts") as batch_op:
        batch_op.add_column(sa.Column("preferred_llm", sa.String(length=128), nullable=True))
        batch_op.drop_constraint("fk_demo_prompts_preferred_llm_provider_id", type_="foreignkey")
        batch_op.drop_column("preferred_model")
        batch_op.drop_column("preferred_llm_provider_id")

    # Best-effort, lossy re-collapse onto the old shared scope -- see the
    # module docstring.
    conn = op.get_bind()
    llm_rows = conn.execute(sa.text("SELECT id, kind, provider FROM llm_provider_config")).fetchall()
    now = datetime.now(timezone.utc)
    seen_old_scopes = set()

    for row in llm_rows:
        old_scope = _old_scope(row.kind, row.provider)
        if old_scope in seen_old_scopes:
            continue
        seen_old_scopes.add(old_scope)
        new_scope = _new_scope(row.id, row.kind, row.provider)
        cred_rows = conn.execute(
            sa.text("SELECT key_name, secret_encrypted, is_secret FROM credentials WHERE scope = :s"),
            {"s": new_scope},
        ).fetchall()
        for cred in cred_rows:
            conn.execute(
                sa.text(
                    "INSERT INTO credentials (scope, key_name, secret_encrypted, is_secret, created_at, updated_at) "
                    "VALUES (:s, :k, :v, :sec, :now, :now)"
                ),
                {"s": old_scope, "k": cred.key_name, "v": cred.secret_encrypted, "sec": cred.is_secret, "now": now},
            )

    # Matches both "llm:{id}:{provider}" and "llm:gateway:{id}:{provider}" --
    # both start with "llm:" and contain a further ":", which the old
    # (pre-this-migration) scopes never did.
    conn.execute(sa.text("DELETE FROM credentials WHERE scope LIKE 'llm:%:%'"))

    with op.batch_alter_table("llm_provider_config") as batch_op:
        batch_op.drop_column("nickname")
