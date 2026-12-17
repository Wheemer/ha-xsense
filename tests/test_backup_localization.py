"""Keep backend migration failures covered by the backup panel catalogs."""

import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_backup_catalog_covers_all_migration_error_templates():
    source = (ROOT / "custom_components/xsense/frontend/migration-localize.js").read_text()
    english = json.loads(source[source.index("{"):source.rindex(";")])["en"]
    for filename in ("migration.py", "migration_http.py"):
        tree = ast.parse((ROOT / "custom_components/xsense" / filename).read_text())
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "MigrationError" and node.args):
                continue
            value = node.args[0]
            if isinstance(value, ast.Constant):
                template = value.value
            elif isinstance(value, ast.JoinedStr):
                parts = []
                count = 0
                for part in value.values:
                    if isinstance(part, ast.Constant):
                        parts.append(part.value)
                    else:
                        parts.append(f"{{value{count}}}")
                        count += 1
                template = "".join(parts)
            else:
                continue
            assert template in english, (filename, node.lineno, template)
