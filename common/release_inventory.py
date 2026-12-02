"""Read-only copy-rehearsal fingerprints. Reports are private preservation data.

Use a quiescent restored copy: this does not promise a cross-table snapshot
on a live database. A previous report fixes columns across additive migrations.
"""
import base64
import hashlib
import json
from django.core.serializers.json import DjangoJSONEncoder


VERSION = "skholar-release-inventory-v1"


def _value(value):
    if isinstance(value, (bytes, memoryview)):
        return {"binary": base64.b64encode(bytes(value)).decode("ascii")}
    return value


def inventory(connection, manifest=None):
    if manifest is not None and (not isinstance(manifest, dict) or manifest.get("version") != VERSION or not isinstance(manifest.get("tables"), dict) or any(not isinstance(v, dict) for v in manifest["tables"].values())):
        raise ValueError("Unsupported inventory manifest.")
    result = {"version": VERSION, "vendor": connection.vendor, "tables": {}}
    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        tables = sorted(t.name for t in connection.introspection.get_table_list(cursor) if t.type == "t")
        wanted = sorted(set(tables) | set((manifest or {}).get("tables", {})))
        for table in wanted:
            if table not in tables:
                result["tables"][table] = {"state": "missing_table"}
                continue
            available = [c.name for c in connection.introspection.get_table_description(cursor, table)]
            baseline = (manifest or {}).get("tables", {}).get(table)
            columns = baseline.get("columns") if baseline else sorted(available)
            if not isinstance(columns, list) or not columns or any(not isinstance(c, str) or c not in available for c in columns) or len(set(columns)) != len(columns):
                result["tables"][table] = {"state": "missing_or_invalid_columns"}
                continue
            constraints = connection.introspection.get_constraints(cursor, table)
            primary = next((c["columns"] for c in constraints.values() if c["primary_key"]), [])
            if not primary or any(c not in columns for c in primary):
                result["tables"][table] = {"state": "unsupported_primary_key", "columns": columns}
                continue
            cursor.execute("SELECT %s FROM %s ORDER BY %s" % (
                ", ".join(map(quote, columns)), quote(table), ", ".join(map(quote, primary)),
            ))
            count, digest = 0, hashlib.sha256()
            while True:
                rows = cursor.fetchmany(1000)
                if not rows:
                    break
                for row in rows:
                    encoded = json.dumps([_value(v) for v in row], cls=DjangoJSONEncoder, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
                    digest.update(len(encoded).to_bytes(8, "big"))
                    digest.update(encoded)
                    count += 1
            result["tables"][table] = {"state": "ok", "columns": columns, "count": count, "sha256": digest.hexdigest()}
    return result


def compare(before, after):
    if before.get("version") != VERSION or after.get("version") != VERSION or before.get("vendor") != after.get("vendor"):
        raise ValueError("Inventory versions/database vendors must match.")
    changes, pending = {}, []
    for table, old in before["tables"].items():
        new = after["tables"].get(table)
        if old.get("state") != "ok" or not new or new.get("state") != "ok":
            changes[table] = "missing_or_unverified"
            pending.append(table)
        elif table == "django_migrations":
            changes[table] = "migration_history_requires_plan_review"
        elif any(old.get(k) != new.get(k) for k in ("columns", "count", "sha256")):
            changes[table] = "changed"
            pending.append(table)
        else:
            changes[table] = "unchanged"
    added = sorted(set(after["tables"]) - set(before["tables"]))
    return {"preserved_baseline": not pending, "unverified_or_changed": pending, "tables": changes, "added_tables_require_review": added, "release_approved": False}
