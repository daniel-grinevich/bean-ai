"""What a database's schema looks like, for comparing two of them in tests."""

from sqlalchemy import Connection, text

from bean_ai_backend.core.constants import ALEMBIC_VERSION_TABLE

Snapshot = dict[str, str]

_SNAPSHOT_QUERIES = {
    "column": """
        select c.relname || '.' || a.attname,
               format_type(a.atttypid, a.atttypmod)
               || case when a.attnotnull then ' not null' else '' end
               || coalesce(' default ' || pg_get_expr(d.adbin, d.adrelid), '')
        from pg_attribute a
        join pg_class c on c.oid = a.attrelid
        left join pg_attrdef d on d.adrelid = a.attrelid and d.adnum = a.attnum
        where c.relnamespace = :ns and c.relkind = 'r' and a.attnum > 0
          and not a.attisdropped and c.relname <> all(:skip)
    """,
    "constraint": """
        select c.relname || '.' || con.conname, pg_get_constraintdef(con.oid)
        from pg_constraint con
        join pg_class c on c.oid = con.conrelid
        where c.relnamespace = :ns and c.relname <> all(:skip)
    """,
    "index": """
        select c.relname || '.' || i.relname, pg_get_indexdef(i.oid)
        from pg_index x
        join pg_class i on i.oid = x.indexrelid
        join pg_class c on c.oid = x.indrelid
        where c.relnamespace = :ns and c.relname <> all(:skip)
    """,
}


def schema_snapshot(conn: Connection, namespace_oid: int) -> Snapshot:
    """Every column, constraint and index of bean's tables in one schema, as Postgres prints them."""
    nspname = conn.execute(
        text("select nspname from pg_namespace where oid = :ns"), {"ns": namespace_oid}
    ).scalar_one()
    skip = [ALEMBIC_VERSION_TABLE]
    snapshot: Snapshot = {}
    for kind, query in _SNAPSHOT_QUERIES.items():
        rows = conn.execute(text(query), {"ns": namespace_oid, "skip": skip})
        for name, definition in rows:
            snapshot[f"{kind} {name}"] = definition.replace(f"{nspname}.", "")
    return snapshot


def describe_differences(actual: Snapshot, expected: Snapshot) -> list[str]:
    lines = []
    for key in sorted(actual.keys() | expected.keys()):
        if key not in actual:
            lines.append(f"missing {key}: {expected[key]}")
        elif key not in expected:
            lines.append(f"unexpected {key}: {actual[key]}")
        elif actual[key] != expected[key]:
            lines.append(f"different {key}: {actual[key]} (expected: {expected[key]})")
    return lines


def current_schema_oid(conn: Connection) -> int:
    return conn.execute(
        text("select oid from pg_namespace where nspname = current_schema()")
    ).scalar_one()
