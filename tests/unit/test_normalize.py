import hashlib

import pytest

from opit.fingerprint import fingerprint
from opit.normalize import NormalizationError, normalize


def sql(text):
    return normalize(text).sql


@pytest.mark.parametrize(
    ("one", "two"),
    [
        ("SELECT id  FROM t\n WHERE a=1", "select id from t where a = 2"),
        ("SELECT * FROM t WHERE e = 'a@x.com'", "SELECT * FROM t WHERE e = 'it''s'"),
        ("SELECT * FROM t WHERE d > '2026-01-01'", "SELECT * FROM t WHERE d > '2027-12-31'"),
        ("SELECT * FROM t WHERE a = %s", "SELECT * FROM t WHERE a = %(name)s"),
        ("SELECT * FROM t WHERE a = $1", "SELECT * FROM t WHERE a = 1.5e3"),
        ("SELECT 1 FROM t WHERE a IN (1, 2, 3)", "SELECT 1 FROM t WHERE a IN %s"),
        ("SELECT ARRAY[1,2]", "SELECT ARRAY[3,4,5]"),
        ("INSERT INTO t (a, b) VALUES %s", "INSERT INTO t (a, b) VALUES %s, %s, %s"),
        ("INSERT INTO t (a, b) VALUES (1, 'x')", "INSERT INTO t (a, b) VALUES (2, NULL), (3, 'y')"),
        ("SELECT 1 /* a /* nested */ b */ -- end", "SELECT 2"),
        ('SAVEPOINT "sp_1"', 'SAVEPOINT "sp_2"'),
        ("ROLLBACK TO SAVEPOINT abc", "ROLLBACK TO SAVEPOINT xyz"),
        ("SELECT E'a\\'b'", "SELECT $tag$ any ' text $tag$"),
        ("SELECT 1;", "SELECT 2"),
        ("b'INSERT INTO t VALUES (1),(2)'", "INSERT INTO t VALUES (3)"),
    ],
)
def test_same_structure_matches(one, two):
    assert fingerprint(one).id == fingerprint(two).id


@pytest.mark.parametrize(
    ("one", "two"),
    [
        ("SELECT a FROM t", "SELECT b FROM t"),
        ("SELECT a FROM t", "DELETE FROM t"),
        ("SELECT a FROM t WHERE x = %s", "SELECT a FROM t WHERE x != %s"),
        ("SELECT a FROM t WHERE x = %s", "SELECT a FROM t WHERE x = %s AND y = %s"),
        ('SELECT "Name" FROM t', 'SELECT "name" FROM t'),
        ('SELECT "col 1" FROM t', 'SELECT "col 2" FROM t'),
        ("SELECT a FROM t ORDER BY 1", "SELECT a FROM t ORDER BY 2"),
        ("SELECT a, b FROM t GROUP BY a, 1", "SELECT a, b FROM t GROUP BY a, 2"),
        ("SELECT d->>'name' FROM t", "SELECT d->>'code' FROM t"),
        ("SELECT a FROM t WHERE b IN (SELECT 1)", "SELECT a FROM t WHERE b IN (1)"),
        ("SELECT coalesce(a, 1)", "SELECT coalesce(a, 1, 2)"),
        ("INSERT INTO t (a) VALUES (1)", "INSERT INTO t (b) VALUES (1)"),
        ("INSERT INTO t VALUES (now())", "INSERT INTO t VALUES (1)"),
        ("SELECT a::text", "SELECT a::int4"),
        ("SELECT a FROM t WHERE b IS TRUE", "SELECT a FROM t WHERE b IS NULL"),
    ],
)
def test_different_structure_does_not_match(one, two):
    assert fingerprint(one).id != fingerprint(two).id


def test_readable_output():
    text = 'SELECT "t"."id" FROM "t" WHERE "t"."a" IN %s AND x %% 2 = 0 LIMIT 80'
    assert sql(text) == 'select "t"."id" from "t" where "t"."a" in (?+) and x % ? = ? limit ?'


def test_order_by_ends_at_limit():
    assert sql("SELECT a FROM t ORDER BY a, 2 LIMIT 5") == "select a from t order by a, 2 limit ?"
    assert sql("SELECT (SELECT 1 ORDER BY 1), 7") == "select (select ? order by 1), ?"


def test_text_inside_quotes_is_not_treated_as_sql():
    assert sql("SELECT '-- not a comment', \"a--b\" FROM t") == 'select ?, "a--b" from t'


def test_literal_flag():
    assert normalize("SELECT a FROM t WHERE b = %s").had_literals is False
    assert normalize("SELECT a FROM t WHERE b = 'x'").had_literals is True


def test_bit_string_is_not_read_as_python_bytes():
    assert sql("b'01' || x") == "? || x"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "-- only",
        "SELECT 'open",
        'SELECT "open',
        "SELECT /* open",
        "SELECT $a$ open",
        "Composed([SQL('x')])",
    ],
)
def test_unreadable_input_is_an_error(text):
    with pytest.raises(NormalizationError):
        normalize(text)


def test_fingerprint_is_stable_across_processes():
    # fixed value: a change here means RULES_VERSION must be raised
    assert fingerprint("SELECT 1").id.startswith(hashlib.sha256(b"1\nselect ?").hexdigest())


def test_savepoint_keyword_is_kept():
    assert sql('ROLLBACK TO SAVEPOINT "abc"') == "rollback to savepoint ?"
    assert sql("RELEASE SAVEPOINT abc") == "release savepoint ?"
