"""initial schema

Revision ID: 88d415765aee
Revises:
Create Date: 2026-07-05 13:57:29.357372

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "88d415765aee"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    # create_type=False: each ENUM is created explicitly once below (via `.create()`)
    # rather than implicitly by the first table that references it, so the type
    # exists independent of any single table's lifecycle (needed since source_type
    # etc. aren't tied 1:1 to one table going forward).
    source_type = postgresql.ENUM(
        "local", "google_drive", "google_photos", name="source_type", create_type=False
    )
    tag_kind = postgresql.ENUM(
        "subject", "technique", "mood", "custom", name="tag_kind", create_type=False
    )
    added_by = postgresql.ENUM("agent", "user", name="added_by", create_type=False)
    post_status = postgresql.ENUM("draft", "published", name="post_status", create_type=False)
    bind = op.get_bind()
    source_type.create(bind)
    tag_kind.create(bind)
    added_by.create(bind)
    post_status.create(bind)

    op.create_table(
        "photos",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("source_type", source_type, nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=True),
        sa.Column("checksum_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("mime_type", sa.String(127), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("taken_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("camera_make", sa.String(255), nullable=True),
        sa.Column("camera_model", sa.String(255), nullable=True),
        sa.Column("lens", sa.String(255), nullable=True),
        sa.Column("focal_length_mm", sa.Float(), nullable=True),
        sa.Column("aperture", sa.Float(), nullable=True),
        sa.Column("shutter_speed", sa.String(31), nullable=True),
        sa.Column("iso", sa.Integer(), nullable=True),
        sa.Column("gps_lat", sa.Float(), nullable=True),
        sa.Column("gps_lng", sa.Float(), nullable=True),
        sa.Column("short_code", sa.String(16), nullable=False, unique=True),
        sa.Column("thumb_path", sa.Text(), nullable=True),
        sa.Column("medium_path", sa.Text(), nullable=True),
        sa.Column("lqip_base64", sa.Text(), nullable=True),
        sa.Column(
            "imported_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )

    op.create_table(
        "tags",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", postgresql.CITEXT(), nullable=False, unique=True),
        sa.Column("kind", tag_kind, nullable=False),
    )
    op.execute("CREATE INDEX ix_tags_name_trgm ON tags USING GIN (name gin_trgm_ops)")

    op.create_table(
        "photo_tags",
        sa.Column(
            "photo_id",
            sa.Uuid(),
            sa.ForeignKey("photos.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "tag_id", sa.Uuid(), sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("added_by", added_by, nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
    )

    op.create_table(
        "posts",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("title", sa.String(511), nullable=False),
        sa.Column("slug", sa.String(511), nullable=False, unique=True),
        sa.Column("post_date", sa.Date(), nullable=False),
        sa.Column("status", post_status, nullable=False, server_default="draft"),
        sa.Column("search_vector", postgresql.TSVECTOR(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_posts_post_date", "posts", ["post_date"])
    op.execute("CREATE INDEX ix_posts_search_vector ON posts USING GIN (search_vector)")
    op.execute("CREATE INDEX ix_posts_title_trgm ON posts USING GIN (title gin_trgm_ops)")

    op.create_table(
        "post_photos",
        sa.Column(
            "post_id", sa.Uuid(), sa.ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "photo_id",
            sa.Uuid(),
            sa.ForeignKey("photos.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "post_tags",
        sa.Column(
            "post_id", sa.Uuid(), sa.ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "tag_id", sa.Uuid(), sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
        ),
    )

    op.create_table(
        "section_templates",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("key", sa.String(127), nullable=False, unique=True),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default="false"),
    )

    op.create_table(
        "post_sections",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "post_id", sa.Uuid(), sa.ForeignKey("posts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "section_template_id",
            sa.Uuid(),
            sa.ForeignKey("section_templates.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("content_markdown", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("post_id", "section_template_id", name="uq_post_section_template"),
    )

    op.create_table(
        "oauth_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("provider", sa.String(63), nullable=False, unique=True),
        sa.Column("encrypted_refresh_token", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )

    # --- search_vector maintenance (§7) ---
    # posts.search_vector spans posts, post_sections, and tags (via post_tags), so it
    # cannot be a same-row GENERATED ALWAYS AS column. A trigger keeps it correct
    # regardless of what writes these tables (app layer, future scripts, psql).
    op.execute(
        """
        CREATE FUNCTION refresh_post_search_vector(p_post_id uuid) RETURNS void AS $$
        BEGIN
            UPDATE posts
            SET search_vector =
                setweight(to_tsvector('english', coalesce(posts.title, '')), 'A')
                || setweight(
                    to_tsvector(
                        'english',
                        coalesce((
                            SELECT string_agg(ps.content_markdown, ' ')
                            FROM post_sections ps
                            WHERE ps.post_id = posts.id
                        ), '')
                    ),
                    'B'
                )
                || setweight(
                    to_tsvector(
                        'english',
                        coalesce((
                            SELECT string_agg(t.name::text, ' ')
                            FROM post_tags pt
                            JOIN tags t ON t.id = pt.tag_id
                            WHERE pt.post_id = posts.id
                        ), '')
                    ),
                    'C'
                )
            WHERE posts.id = p_post_id;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute(
        """
        CREATE FUNCTION trg_refresh_search_vector_from_post() RETURNS trigger AS $$
        BEGIN
            PERFORM refresh_post_search_vector(NEW.id);
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER posts_search_vector_trigger
        AFTER INSERT OR UPDATE OF title ON posts
        FOR EACH ROW EXECUTE FUNCTION trg_refresh_search_vector_from_post();
        """
    )

    op.execute(
        """
        CREATE FUNCTION trg_refresh_search_vector_from_section() RETURNS trigger AS $$
        BEGIN
            PERFORM refresh_post_search_vector(COALESCE(NEW.post_id, OLD.post_id));
            RETURN NULL;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER post_sections_search_vector_trigger
        AFTER INSERT OR UPDATE OR DELETE ON post_sections
        FOR EACH ROW EXECUTE FUNCTION trg_refresh_search_vector_from_section();
        """
    )

    op.execute(
        """
        CREATE FUNCTION trg_refresh_search_vector_from_post_tag() RETURNS trigger AS $$
        BEGIN
            PERFORM refresh_post_search_vector(COALESCE(NEW.post_id, OLD.post_id));
            RETURN NULL;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER post_tags_search_vector_trigger
        AFTER INSERT OR DELETE ON post_tags
        FOR EACH ROW EXECUTE FUNCTION trg_refresh_search_vector_from_post_tag();
        """
    )

    # Documented, unbuilt extension point (§7/§12): a nullable pgvector `embedding`
    # column on posts for future semantic search. Do not add the pgvector extension
    # or this column until that feature is actually built.

    # Seed the two default section templates (§3).
    section_templates_table = sa.table(
        "section_templates",
        sa.column("key", sa.String),
        sa.column("label", sa.String),
        sa.column("position", sa.Integer),
        sa.column("is_default", sa.Boolean),
    )
    op.bulk_insert(
        section_templates_table,
        [
            {"key": "my_notes", "label": "My Notes", "position": 0, "is_default": True},
            {
                "key": "tips_to_improve",
                "label": "Tips to Improve",
                "position": 1,
                "is_default": True,
            },
        ],
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS post_tags_search_vector_trigger ON post_tags")
    op.execute("DROP FUNCTION IF EXISTS trg_refresh_search_vector_from_post_tag()")
    op.execute("DROP TRIGGER IF EXISTS post_sections_search_vector_trigger ON post_sections")
    op.execute("DROP FUNCTION IF EXISTS trg_refresh_search_vector_from_section()")
    op.execute("DROP TRIGGER IF EXISTS posts_search_vector_trigger ON posts")
    op.execute("DROP FUNCTION IF EXISTS trg_refresh_search_vector_from_post()")
    op.execute("DROP FUNCTION IF EXISTS refresh_post_search_vector(uuid)")

    op.drop_table("oauth_tokens")
    op.drop_table("post_sections")
    op.drop_table("section_templates")
    op.drop_table("post_tags")
    op.drop_table("post_photos")
    op.drop_table("posts")
    op.drop_table("photo_tags")
    op.drop_table("tags")
    op.drop_table("photos")

    bind = op.get_bind()
    postgresql.ENUM(name="post_status").drop(bind)
    postgresql.ENUM(name="added_by").drop(bind)
    postgresql.ENUM(name="tag_kind").drop(bind)
    postgresql.ENUM(name="source_type").drop(bind)

    op.execute("DROP EXTENSION IF EXISTS pg_trgm")
    op.execute("DROP EXTENSION IF EXISTS citext")
