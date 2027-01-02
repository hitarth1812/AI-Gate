"""Readers that decide about a catch block, a certificate check or a helper call must not take minutes on one large or odd file."""
import re
import time

import pytest

from conftest import aigate

LIMIT = 3.0  # seconds; each takes well under half a second


def timed(work) -> float:
    start = time.perf_counter()
    work()
    return time.perf_counter() - start


CATCHES = {
    "many-in-one-block": "function f() {\n" + "  try { a(); } catch {}\n" * 8000 + "}\n",
    "deeply-nested": "{" * 3000 + "try { a(); } catch {}\n" * 3000 + "}" * 3000,
    "never-closed": "a(" * 3000 + "try { b.close(" + "} catch {}\n" * 3000,
}


@pytest.mark.serial  # asserts a wall-clock limit
@pytest.mark.parametrize("name", sorted(CATCHES))
def test_empty_catch_blocks_are_read_in_linear_time(name):
    lx = aigate.lex_text(CATCHES[name], aigate.language_for("a.ts").lex)
    at = [m.start() for m in re.finditer(r"catch \{\}", lx.text)]
    assert timed(lambda: [aigate._js_meant(lx, i, False) for i in at]) < LIMIT


@pytest.mark.serial  # asserts a wall-clock limit
def test_a_minified_line_before_a_certificate_check_is_read_in_linear_time():
    rows = ("if (a) {\n  " + "x?y:z;" * 60_000 + "{\n    f({rejectUnauthorized: false});\n  }\n}\n").split("\n")
    assert timed(lambda: aigate._asked_for(rows, 3)) < LIMIT


@pytest.mark.serial  # asserts a wall-clock limit
def test_a_long_chain_of_names_in_a_go_test_is_read_in_linear_time():
    assert timed(lambda: aigate.GO_CHECKS.findall("\t" + "a." * 60_000)) < LIMIT


@pytest.mark.serial  # asserts a wall-clock limit
@pytest.mark.parametrize("quote", ["\"", "'", "`"])
def test_a_long_text_full_of_sql_words_is_read_in_linear_time(quote):
    text = f"db.query({quote}" + "select " * 20_000
    assert timed(lambda: [rx.search(text) for _rule, rx, _what in aigate.JS_RULES]) < LIMIT


@pytest.mark.parametrize("text, count", [("requireStop(t, 1)", 1), ("h.check(t)", 1), ("make().check(t, x)", 1), ("a.b.c(tb)", 1), ("t.Fatal(1)", 1),
                                         ("print(x)", 0), ("a.b.c(x, t)", 0)])
def test_which_go_calls_are_checks(text, count):
    assert len(aigate.GO_CHECKS.findall("\t" + text)) == count


SQL = [rx for rule, rx, _what in aigate.JS_RULES if rule == "security.sql_injection"][0]


@pytest.mark.parametrize("text, hit", [
    ("db.query(\"select a from t where n = '\" + n + \"'\")", True), ("db.query('delete from t where n = \"' + n)", True),
    ("db.query('it\\'s select ' + n)", True), ("db.query(`select ${a}`)", True), ("db.query(`${a} select`)", False),
    ("db.query('select 1')", False), ("db.query('hello ' + n)", False), ("db.query('hello', \"select \" + n)", False)])
def test_which_query_texts_are_put_together(text, hit):
    assert (SQL.search(text) is not None) is hit


@pytest.mark.parametrize("line, asked", [("if not verify:", True), ("elif insecure:", True), ("x = a if b else c", False), ("verify = 1", False), ("if (skipTls) {", True)])
def test_which_conditions_ask_for_it(line, asked):
    assert aigate._asked_for([line, "    c.check_hostname = False"], 2) is asked
