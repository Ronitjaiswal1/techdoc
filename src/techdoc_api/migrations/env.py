from alembic import context

from techdoc_api.db import md

conn = context.config.attributes.get("connection")
context.configure(connection=conn, target_metadata=md, render_as_batch=True)
with context.begin_transaction():
    context.run_migrations()
