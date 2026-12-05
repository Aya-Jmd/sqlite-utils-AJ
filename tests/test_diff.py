import json

import pytest
import sqlite_utils
from click.testing import CliRunner

from sqlite_utils import cli

LEFT_ROWS = [
    {"id": 1, "name": "Cleo", "age": 5},
    {"id": 2, "name": "Pancakes", "age": 4},
    {"id": 3, "name": "Pepper", "age": 2},
]


@pytest.fixture
def paths(tmp_path):
    return tmp_path / "left.db", tmp_path / "right.db"


def make_db(path, rows, table="dogs", pk="id"):
    sqlite_utils.Database(path)[table].insert_all(rows, pk=pk)
    return path


def run_diff(left, right, *options):
    result = CliRunner().invoke(
        cli.cli, ["diff", str(left), "dogs", str(right), "dogs", *options]
    )
    assert result.exit_code == 0, result.output
    return result.output


def section(output, title):
    "Lines printed after the given section title, up to the next separator"
    lines = output.splitlines()
    start = lines.index(title) + 1
    end = start
    while end < len(lines) and lines[end] != "=======":
        end += 1
    return [line for line in lines[start:end] if line]


def test_identical_tables_have_no_changes(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(right, LEFT_ROWS)
    output = run_diff(left, right)
    assert section(output, "+ ADDED (only in right)") == ["(none)"]
    assert section(output, "- REMOVED (only in left)") == ["(none)"]
    assert section(
        output, "~ UPDATED (in both tables, values differ; new values shown)"
    ) == ["(none)"]


def test_added_row_shows_only_non_null_columns(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(right, LEFT_ROWS + [{"id": 4, "name": "Biscuit", "age": None}])
    output = run_diff(left, right)
    assert section(output, "+ ADDED (only in right)") == ["id | name", "4, Biscuit"]


def test_added_row_all_columns_shows_nulls(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(right, LEFT_ROWS + [{"id": 4, "name": "Biscuit", "age": None}])
    output = run_diff(left, right, "--all-columns")
    assert section(output, "+ ADDED (only in right)") == [
        "id | name | age",
        "4, Biscuit, NULL",
    ]


def test_removed_row_is_listed_in_its_own_section(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(right, LEFT_ROWS[:2])
    output = run_diff(left, right)
    assert section(output, "- REMOVED (only in left)") == [
        "id | name | age",
        "3, Pepper, 2",
    ]
    assert section(output, "+ ADDED (only in right)") == ["(none)"]


def test_updated_row_shows_key_and_changed_columns_only(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    changed = [dict(row) for row in LEFT_ROWS]
    changed[0]["age"] = 6
    make_db(right, changed)
    output = run_diff(left, right)
    assert section(
        output, "~ UPDATED (in both tables, values differ; new values shown)"
    ) == ["id | age", "1, 6"]


def test_updated_row_all_columns(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    changed = [dict(row) for row in LEFT_ROWS]
    changed[0]["age"] = 6
    make_db(right, changed)
    output = run_diff(left, right, "--all-columns")
    assert section(
        output, "~ UPDATED (in both tables, values differ; new values shown)"
    ) == ["id | name | age", "1, Cleo, 6"]


def test_mixed_changes_are_separated(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(
        right,
        [
            {"id": 1, "name": "Cleo", "age": 6},  # updated
            {"id": 3, "name": "Pepper", "age": 2},  # unchanged
            {"id": 4, "name": "Biscuit", "age": 1},  # added
            # id 2 removed
        ],
    )
    output = run_diff(left, right)
    assert section(output, "+ ADDED (only in right)") == [
        "id | name | age",
        "4, Biscuit, 1",
    ]
    assert section(output, "- REMOVED (only in left)") == [
        "id | name | age",
        "2, Pancakes, 4",
    ]
    assert section(
        output, "~ UPDATED (in both tables, values differ; new values shown)"
    ) == ["id | age", "1, 6"]


def test_schema_option_prints_schemas_at_start(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(right, [{"id": 1, "name": "Cleo", "colour": "brown"}])
    output = run_diff(left, right, "--schema")
    assert output.splitlines()[:6] == [
        "SCHEMAS :",
        "table left name : dogs",
        "id (INTEGER), name (TEXT), age (INTEGER)",
        "",
        "table right name : dogs",
        "id (INTEGER), name (TEXT), colour (TEXT)",
    ]


def test_schema_not_printed_without_option(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(right, LEFT_ROWS)
    assert "SCHEMAS" not in run_diff(left, right)


def test_different_schemas_compare_only_common_columns(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(
        right,
        [
            {"id": 1, "name": "Cleo", "colour": "brown"},
            {"id": 4, "name": "Biscuit", "colour": "tan"},
        ],
    )
    output = run_diff(left, right)
    assert section(output, "+ ADDED (only in right)") == [
        "id | name | colour",
        "4, Biscuit, tan",
    ]
    assert section(output, "- REMOVED (only in left)") == [
        "id | name | age",
        "2, Pancakes, 4",
        "id | name | age",
        "3, Pepper, 2",
    ]
    assert section(
        output, "~ UPDATED (in both tables, values differ; new values shown)"
    ) == ["(none)"]


def test_different_schemas_without_matching_primary_key_errors(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(right, [{"uid": 1, "title": "Cleo"}], pk="uid")
    result = CliRunner().invoke(
        cli.cli, ["diff", str(left), "dogs", str(right), "dogs"]
    )
    assert result.exit_code != 0
    assert (
        'Primary key column(s) id of "dogs" are not in "dogs" with the same type'
        in result.output
    )


def test_requires_primary_key(paths):
    left, _ = paths
    sqlite_utils.Database(left)["t"].insert({"a": 1})
    result = CliRunner().invoke(cli.cli, ["diff", str(left), "t", str(left), "t"])
    assert result.exit_code != 0
    assert "no primary key" in result.output


def test_missing_table(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(right, LEFT_ROWS)
    result = CliRunner().invoke(
        cli.cli, ["diff", str(left), "nope", str(right), "dogs"]
    )
    assert result.exit_code != 0
    assert 'Table "nope" does not exist' in result.output


def test_nl_option_outputs_one_json_object_per_change(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(
        right,
        [{"id": 1, "name": "Cleo", "age": 6}, {"id": 3, "name": "Pepper", "age": 2}],
    )
    output = run_diff(left, right, "--nl")
    # An empty section prints "[]", as query --nl does when there are no rows
    lines = [json.loads(line) for line in output.splitlines()]
    assert lines == [
        [],
        {"change": "removed", "id": 2, "name": "Pancakes", "age": 4},
        {"change": "updated", "id": 1, "age": 6},
    ]


def test_csv_option_outputs_one_header_per_change(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(
        right,
        [{"id": 1, "name": "Cleo", "age": 6}, {"id": 3, "name": "Pepper", "age": 2}],
    )
    output = run_diff(left, right, "--csv")
    # Each change type has its own header; an empty section prints only its header
    assert output.splitlines() == [
        "change,id,name,age",
        "change,id,name,age",
        "removed,2,Pancakes,4",
        "change,id,age",
        "updated,1,6",
    ]


def test_csv_no_headers_option(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(
        right,
        [{"id": 1, "name": "Cleo", "age": 6}, {"id": 3, "name": "Pepper", "age": 2}],
    )
    output = run_diff(left, right, "--csv", "--no-headers")
    assert output.splitlines() == ["removed,2,Pancakes,4", "updated,1,6"]


def test_table_option_formats_each_change(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(
        right,
        [{"id": 1, "name": "Cleo", "age": 6}, {"id": 3, "name": "Pepper", "age": 2}],
    )
    output = run_diff(left, right, "-t")
    assert "removed      2  Pancakes      4" in output
    assert "updated      1      6" in output


def test_arrays_option(paths):
    left, right = paths
    make_db(left, LEFT_ROWS)
    make_db(
        right,
        [{"id": 1, "name": "Cleo", "age": 6}, {"id": 3, "name": "Pepper", "age": 2}],
    )
    output = run_diff(left, right, "--arrays")
    assert output.splitlines() == [
        "[]",
        '[["removed", 2, "Pancakes", 4]]',
        '[["updated", 1, 6]]',
    ]
