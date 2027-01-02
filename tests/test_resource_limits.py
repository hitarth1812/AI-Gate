"""Resource limits that are never silent: a per-file time limit, one accounting of everything that was not fully scanned
(binary, oversize, long line, undecodable, timed out), and a provider-key scan that always completes.

A timeout depends on the speed of the machine, so no test here depends on real slowness. The test-only variable
AIGATE_TEST_SLOW_RULE=<rule id>[@<path glob>] makes the check that would report that rule wait for the file's deadline; the
file then times out in a time the test chooses (`file_time_limit = 0.2`). AIGATE_TEST_KEY_SCAN_CAP lowers the 30 s cap of the
provider-key scan the same way. Neither variable can make a result softer."""
import json
import re
import tomllib

import pytest

from cache_helpers import AWS, clean_env, normalise, run_tool
from conftest import ROOT, aigate, find

SLOW = "AIGATE_TEST_SLOW_RULE"
CAP = "AIGATE_TEST_KEY_SCAN_CAP"
AGENT = {"CLAUDECODE": "1"}
LIMIT = "[gate]\nfile_time_limit = 0.2\n"           # for the tests that make one small file time out
MID = "[gate]\nfile_time_limit = 3\n"              # for the tests that also hold bigger files: they must not time out by themselves
NOLIMIT = "[gate]\nfile_time_limit = 0\n"          # no timer, so a big file is judged by its size and not by the speed of the machine
TODO = "x = 1  # TODO: finish this\n"
WORDS = ("lorem ipsum " * 84)[:1000] + "\n"
PNG = b"PNG\x00\x01\x02" * 50
REASONS = {"binary", "oversize", "long_line", "undecodable", "timed_out"}
RANK = {"pass": 1, "warn": 2, "fix": 3, "block": 4}


def base(repo, config=LIMIT):
    """Commit a config (an AI agent reads its config from HEAD); None commits nothing."""
    if config is not None:
        repo.write(".aigate/lite.toml", config)
        repo.commit("config")


def put(repo, rel, data):
    """Write bytes (a binary or a non-UTF-8 file) without any line-ending translation."""
    path = repo.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def check(repo, *args, env=None, who=None):
    """The JSON of `check --format json` as a person (default) or as an AI agent (who="agent")."""
    full = {**clean_env(repo), **(AGENT if who == "agent" else {}), **(env or {})}
    return repo.check(*args, env=full)


def one(res, rule, path):
    got = [f for f in find(res, rule) if f["path"] == path]
    assert len(got) == 1, (rule, path, res["findings"])
    return got[0]


def reasons(res):
    return {e["path"]: e["reason"] for e in res["not_scanned"]}


def oversize(repo, path="big/data.json"):
    """A file over 2 MB made of 2,100 lines of words, none over the line limit. (A run of one letter is not cheap to scan: the
    value patterns take about 40 ms for 1,000 characters of it, so it is words.)"""
    repo.write(path, WORDS * 2100)


def mixed_files(repo):
    """One file for each reason: binary, oversize (over 2 MB), a long line, not UTF-8, and one that the test variable slows."""
    put(repo, "assets/logo.bin", PNG)
    oversize(repo)
    repo.write("src/long.py", "# " + "y" * 5000 + "\nx = 1\n")
    put(repo, "notes/latin.txt", b"caf\xe9 au lait\n")
    repo.write("slow/a.py", TODO)
    repo.write("ok/b.py", "x = 1\n")
    repo.add()


# ---------------------------------------------------------------------------------------------- spec 1: a slow rule

def test_a_slow_rule_gives_the_file_one_finding_and_the_other_files_stay_complete(repo):
    base(repo)
    repo.write("slow/a.py", TODO)
    repo.write("ok/b.py", TODO)
    repo.add()
    res = check(repo, env={SLOW: "code.todo@slow/*"})
    f = one(res, "gate.not_scanned", "slow/a.py")
    assert re.fullmatch(r"time limit \(0\.2s\) reached; the secrets checks completed, \d+ other rules? did not", f["message"])
    assert not [x for x in find(res, "gate.not_scanned") if x["path"] != "slow/a.py"]
    assert one(res, "code.todo", "ok/b.py")["action"] == "warn"                 # the other file is judged completely
    assert not [x for x in find(res, "code.todo") if x["path"] == "slow/a.py"]  # the stage that timed out reported nothing
    assert reasons(res) == {"slow/a.py": "timed_out"}


def test_the_count_names_the_rules_that_did_not_run(repo):
    base(repo)
    repo.write("slow/a.py", TODO)
    repo.add()
    late = check(repo, env={SLOW: "code.todo@slow/*"})
    early = check(repo, env={SLOW: "suppress.lint@slow/*"})                      # an earlier stage: more rules did not run

    def n(res):
        return int(re.search(r"completed, (\d+) other", one(res, "gate.not_scanned", "slow/a.py")["message"]).group(1))
    stages = dict(aigate.FILE_STAGES)
    assert n(early) == len(set().union(*(stages[s] for s in ("suppressions", "code_lines", "python"))))
    assert n(late) == len(set().union(*(stages[s] for s in ("code_lines", "python"))))
    assert 1 <= n(late) < n(early)


def test_the_stage_table_names_every_per_file_rule():
    named = set().union(*(set(rules) for _name, rules in aigate.FILE_STAGES))
    per_file = {r for r, kind in aigate.RULE_CACHE_CLASS.items() if kind == "file"} - {"secrets.hardcoded"}
    assert per_file <= named and named <= set(aigate.RULES), (per_file - named, named - set(aigate.RULES))


# ---------------------------------------------------------------------------------------------- spec 2: person and agent

def test_person_gets_a_warning_and_an_agent_a_fix_for_the_same_file(repo):
    base(repo)
    repo.write("slow/a.py", TODO)
    repo.add()
    person = check(repo, env={SLOW: "code.todo@slow/*"})
    agent = check(repo, env={SLOW: "code.todo@slow/*"}, who="agent")
    assert one(person, "gate.not_scanned", "slow/a.py")["action"] == "warn" and person["verdict"] == "warn" and person["code"] == 0
    assert one(agent, "gate.not_scanned", "slow/a.py")["action"] == "fix" and agent["verdict"] == "fix" and agent["code"] == 1
    assert reasons(person) == reasons(agent) == {"slow/a.py": "timed_out"}


def test_an_agent_adding_a_huge_or_slow_file_does_not_get_its_change_past_the_scan(repo):
    base(repo, MID)
    oversize(repo)                                                              # over 2 MB: not parsed
    repo.write("slow/a.py", TODO)
    repo.add()
    agent = check(repo, env={SLOW: "code.todo@slow/*"}, who="agent")
    assert one(agent, "gate.not_scanned", "big/data.json")["action"] == "fix"
    assert one(agent, "gate.not_scanned", "slow/a.py")["action"] == "fix"
    assert agent["verdict"] == "fix" and agent["code"] == 1


def test_an_agent_is_never_softer_than_a_person_for_any_reason(repo):
    base(repo, MID)
    mixed_files(repo)
    env = {SLOW: "code.todo@slow/*"}
    person, agent = check(repo, env=env), check(repo, env=env, who="agent")
    for res in (person, agent):
        assert set(reasons(res).values()) == REASONS
    for path in reasons(person):
        p = [f for f in find(person, "gate.not_scanned") if f["path"] == path]
        a = [f for f in find(agent, "gate.not_scanned") if f["path"] == path]
        assert len(p) == len(a) and all(RANK[x["action"]] >= RANK[y["action"]] for x, y in zip(a, p)), path
    assert RANK[agent["verdict"]] >= RANK[person["verdict"]]


# ---------------------------------------------------------------------------------------------- spec 3: the key scan

@pytest.mark.parametrize("slow_rule", ["secrets.generic", "suppress.lint", "code.todo", "no.such.rule"])
@pytest.mark.parametrize("who", [None, "agent"])
def test_a_provider_key_in_a_file_that_times_out_is_still_a_block(repo, slow_rule, who):
    base(repo)
    repo.write("slow/k.py", f'KEY = "{AWS}"\n{TODO}')
    repo.add()
    res = check(repo, env={SLOW: f"{slow_rule}@slow/*", CAP: "0.2"}, who=who)
    assert one(res, "secrets.hardcoded", "slow/k.py")["action"] == "block" and res["verdict"] == "block" and res["code"] == 1
    if slow_rule != "no.such.rule":                                             # a name no stage has: nothing is slowed
        assert one(res, "gate.not_scanned", "slow/k.py")


def test_the_key_scan_has_its_own_cap_fix_for_a_person_and_block_for_an_agent(repo):
    base(repo, None)
    repo.write("keys/big.py", "value = 1\n")                                     # no key in it: the cap alone decides the level
    repo.write("ok/b.py", TODO)
    repo.add()
    env = {SLOW: "secrets.hardcoded@keys/*", CAP: "0.2"}
    person, agent = check(repo, env=env), check(repo, env=env, who="agent")
    p, a = one(person, "gate.not_scanned", "keys/big.py"), one(agent, "gate.not_scanned", "keys/big.py")
    assert (p["action"], a["action"]) == ("fix", "block")
    assert "provider-key scan" in p["message"] and "0.2s" in p["message"]
    assert (person["verdict"], person["code"], agent["verdict"], agent["code"]) == ("fix", 1, "block", 1)
    assert one(person, "code.todo", "ok/b.py")                                  # the audit continued with the other files
    assert reasons(person) == {"keys/big.py": "timed_out"}


def test_the_cap_knob_can_only_lower_the_cap():
    assert aigate.KEY_SCAN_CAP == 30.0
    assert aigate.key_scan_cap({}) == 30.0
    assert aigate.key_scan_cap({CAP: "0.5"}) == 0.5
    for bad in ("1000", "31", "x", "", "-1", "nan", "inf", "0"):
        assert aigate.key_scan_cap({CAP: bad}) == 30.0, bad


def test_the_cap_of_the_key_scan_is_not_removed_by_a_zero_time_limit(repo):
    base(repo, "[gate]\nfile_time_limit = 0\n")
    repo.write("keys/big.py", f'KEY = "{AWS}"\n')
    repo.add()
    res = check(repo, env={SLOW: "secrets.hardcoded@keys/*", CAP: "0.2"})
    assert one(res, "gate.not_scanned", "keys/big.py")["action"] == "fix"


# ---------------------------------------------------------------------------------------------- spec 4: the output

def test_json_has_the_list_text_has_the_count_and_v_lists_the_paths(repo):
    base(repo)
    put(repo, "assets/logo.bin", PNG)
    repo.write("slow/a.py", TODO)
    repo.write("ok/b.py", "x = 1\n")
    repo.add()
    env = {**clean_env(repo), SLOW: "code.todo@slow/*"}
    res = check(repo, env={SLOW: "code.todo@slow/*"})
    assert res["not_scanned"] == [{"path": "assets/logo.bin", "reason": "binary"},
                                  {"path": "slow/a.py", "reason": "timed_out"}]
    text = repo.run("check", "--color", "never", env=env).stdout
    assert "2 files not fully scanned (use -v)" in text and "assets/logo.bin" not in text
    verbose = repo.run("check", "--color", "never", "-v", env=env).stdout
    assert re.search(r"not scanned: assets/logo\.bin .*binary", verbose) and re.search(r"not scanned: slow/a\.py .*time limit", verbose)
    assert "(use -v)" not in verbose


def test_a_clean_change_has_an_empty_list_and_no_count(repo):
    base(repo)
    repo.write("ok/b.py", "x = 1\n")
    repo.add()
    res = check(repo)
    assert res["not_scanned"] == [] and "not fully scanned" not in repo.run("check", "--color", "never", env=clean_env(repo)).stdout


def test_one_file_reads_naturally(repo):
    base(repo)
    repo.write("slow/a.py", TODO)
    repo.add()
    text = repo.run("check", "--color", "never", env={**clean_env(repo), SLOW: "code.todo@slow/*"}).stdout
    assert "1 file not fully scanned (use -v)" in text


def test_the_other_formats_carry_the_finding_and_the_list(repo):
    base(repo)
    repo.write("slow/a.py", TODO)
    put(repo, "assets/logo.bin", PNG)
    repo.add()
    env = {**clean_env(repo), SLOW: "code.todo@slow/*"}
    agent = repo.run("check", "--format", "agent", env={**env, **AGENT}).stdout
    line = [ln for ln in agent.splitlines() if " gate.not_scanned " in ln]
    assert len(line) == 1 and line[0].startswith("FIX gate.not_scanned slow/a.py time limit (0.2s) reached;") and "| fix:" in line[0]
    assert "assets/logo.bin" not in agent                                       # the agent format lists findings only
    sarif = json.loads(repo.run("check", "--format", "sarif", env=env).stdout)["runs"][0]
    assert [r["ruleId"] for r in sarif["results"]] == ["gate.not_scanned"]
    assert sarif["properties"]["notScanned"] == [{"path": "assets/logo.bin", "reason": "binary"},
                                                  {"path": "slow/a.py", "reason": "timed_out"}]
    github = repo.run("check", "--format", "github", env=env).stdout.splitlines()
    assert any(ln.startswith("::warning file=slow/a.py,title=gate.not_scanned::time limit") for ln in github)
    assert "2 files not fully scanned" in github[-1]


def test_an_agents_hint_does_not_offer_what_it_cannot_do(repo):
    base(repo)
    repo.write("slow/a.py", TODO)
    repo.add()
    env = {SLOW: "code.todo@slow/*"}
    agent = one(check(repo, env=env, who="agent"), "gate.not_scanned", "slow/a.py")["hint"]
    person = one(check(repo, env=env), "gate.not_scanned", "slow/a.py")["hint"]
    assert "ask the human" in agent and "[paths] ignore" in person and "file_time_limit" in person


# ---------------------------------------------------------------------------------------------- spec 5: one list, distinct reasons

def test_binary_oversize_long_line_undecodable_and_timed_out_files_are_in_one_list(repo):
    base(repo, MID)
    mixed_files(repo)
    res = check(repo, env={SLOW: "code.todo@slow/*"})
    assert reasons(res) == {"assets/logo.bin": "binary", "big/data.json": "oversize", "src/long.py": "long_line",
                            "notes/latin.txt": "undecodable", "slow/a.py": "timed_out"}
    assert res["not_scanned"] == sorted(res["not_scanned"], key=lambda e: (e["path"], e["reason"]))
    paths = {f["path"] for f in find(res, "gate.not_scanned")}
    assert paths == {"big/data.json", "src/long.py", "notes/latin.txt", "slow/a.py"}      # a binary file has no text to judge: listed only


def test_a_valid_utf8_replacement_character_is_not_undecodable(repo):
    base(repo)
    repo.write("notes/text.txt", "the replacement character � is valid UTF-8\n")
    repo.add()
    assert "notes/text.txt" not in reasons(check(repo))


def test_an_ignored_file_and_a_lockfile_are_not_listed(repo):
    base(repo, '[paths]\nignore = ["gen/**"]\n')
    repo.write("gen/bundle.py", "# " + "y" * 5000 + "\n")
    repo.write("package-lock.json", '{"a": "' + "y" * 5000 + '"}\n')
    repo.add()
    assert check(repo)["not_scanned"] == []


def test_a_key_on_a_two_megabyte_line_is_still_found_and_the_file_is_listed(repo):
    base(repo, NOLIMIT)
    repo.write("big.py", f'KEY = "{AWS}"  # ' + "x" * 2_000_000 + "\n")
    repo.add()
    for who in (None, "agent"):
        res = check(repo, who=who)
        assert one(res, "secrets.hardcoded", "big.py")["action"] == "block"
        assert one(res, "gate.not_scanned", "big.py")["action"] == ("fix" if who else "warn")
        assert reasons(res) == {"big.py": "oversize"}


def shell_call(size):
    """`size` bytes of ordinary Python that starts with one shell injection."""
    head, line = "import os\n\n\ndef show(name):\n    os.system('ls ' + name)\n\n\n", "print('padding line')\n"
    text = head + line * ((size - len(head)) // len(line))
    return text + "#" * (size - len(text) - 1) + "\n"


def test_a_file_between_one_and_two_megabytes_is_read_by_every_rule(repo):
    base(repo, NOLIMIT)
    repo.write("big.py", shell_call(1_500_000))
    repo.add()
    for who in (None, "agent"):
        res = check(repo, who=who)
        assert one(res, "security.shell", "big.py")["line"] == 5
        assert res["not_scanned"] == [] and not find(res, "gate.not_scanned")


def test_the_size_limit_is_two_million_bytes_exactly(repo):
    base(repo, NOLIMIT)
    repo.write("at.py", shell_call(2_000_000))
    repo.write("over.py", shell_call(2_000_001))
    repo.add()
    assert [(repo.path / n).stat().st_size for n in ("at.py", "over.py")] == [2_000_000, 2_000_001]
    for who in (None, "agent"):
        res = check(repo, who=who)
        assert {f["path"] for f in find(res, "security.shell")} == {"at.py"}
        assert reasons(res) == {"over.py": "oversize"}
        assert one(res, "gate.not_scanned", "over.py")["action"] == ("fix" if who else "warn")


def test_the_tool_can_check_its_own_file():
    assert (ROOT / "aigate_lite.py").stat().st_size <= aigate.MAX_BYTES * 3 // 4       # time to notice before it is skipped


def test_the_reasons_are_the_documented_five():
    assert set(aigate.NOT_SCANNED_REASONS) == REASONS


# ---------------------------------------------------------------------------------------------- spec 6: the limit and its config

def test_a_limit_of_zero_turns_the_timer_off(repo):
    base(repo, "[gate]\nfile_time_limit = 0\n")
    repo.write("slow/a.py", TODO)
    repo.add()
    res = check(repo, env={SLOW: "code.todo@slow/*"})                            # the test variable never waits without a deadline
    assert not find(res, "gate.not_scanned") and res["not_scanned"] == []
    assert one(res, "code.todo", "slow/a.py")


@pytest.mark.parametrize("who", [None, "agent"])
def test_a_tiny_limit_hides_nothing_the_count_and_the_findings_stay(repo, who):
    base(repo, "[gate]\nfile_time_limit = 0.000001\n")
    repo.write("a.py", f'KEY = "{AWS}"\n{TODO}')
    repo.write("b.py", TODO)
    repo.add()
    res = check(repo, who=who)
    assert {f["path"] for f in find(res, "gate.not_scanned")} == {"a.py", "b.py"}
    assert all(f["action"] == ("fix" if who else "warn") for f in find(res, "gate.not_scanned"))
    assert one(res, "secrets.hardcoded", "a.py")["action"] == "block"            # the key scan is not under the limit
    assert reasons(res) == {"a.py": "timed_out", "b.py": "timed_out"}
    text = repo.run("check", "--color", "never", env={**clean_env(repo), **(AGENT if who else {})}).stdout
    assert "2 files not fully scanned (use -v)" in text


def gate_section(text):
    problems = []
    cfg = aigate.merge_config(aigate.apply_preset(tomllib.loads(text), problems), problems)
    aigate.validate_config(cfg, problems)
    return cfg["gate"], problems


def test_fractional_limits_are_allowed_and_bad_values_fall_back_with_a_config_warning():
    for text, want in (("", 0.0), ("[gate]\nfile_time_limit = 7\n", 7.0), ("[gate]\nfile_time_limit = 0.25\n", 0.25),
                       ("[gate]\nfile_time_limit = 0\n", 0.0)):
        g, problems = gate_section(text)
        assert aigate.file_time_limit(g, hook=False) == want and not problems, text
    for bad in ('"fast"', "-1", "true", "nan", "inf", "[5]", "100000"):
        g, problems = gate_section(f"[gate]\nfile_time_limit = {bad}\n")
        assert aigate.file_time_limit(g, hook=False) == 0.0 and aigate.file_time_limit(g, hook=True) == 0.0, bad
        assert any(p.startswith("gate.file_time_limit must be") for p in problems), (bad, problems)


def test_the_time_limit_is_off_by_default_in_every_run_and_a_set_value_wins_in_both():
    assert (aigate.file_time_limit({}, hook=False), aigate.file_time_limit({}, hook=True)) == (0.0, 0.0)
    assert (aigate.FILE_TIME_LIMIT, aigate.HOOK_FILE_TIME_LIMIT) == (0.0, 0.0)
    assert aigate.DEFAULT_CONFIG["gate"]["file_time_limit"] is None                  # not set: the built-in default (off) applies
    for hook in (False, True):
        assert aigate.file_time_limit({"file_time_limit": 9}, hook=hook) == 9.0
        assert aigate.file_time_limit({"file_time_limit": 0}, hook=hook) == 0.0


def test_a_hook_run_uses_the_limit_that_is_set(repo):
    base(repo, "[gate]\nfile_time_limit = 10\n")
    repo.write("slow/a.py", TODO)
    repo.add()
    proc = repo.run("check", "--staged", "--format", "json", env={**clean_env(repo), SLOW: "code.todo@slow/*"})
    res = json.loads(proc.stdout)
    assert "time limit (10s) reached" in one(res, "gate.not_scanned", "slow/a.py")["message"]


def test_a_bad_value_in_the_file_is_reported_as_a_config_problem(repo):
    base(repo, '[gate]\nfile_time_limit = "fast"\n')
    repo.write("ok/b.py", "x = 1\n")
    repo.add()
    res = check(repo)
    assert any("gate.file_time_limit must be" in f["message"] for f in find(res, "gate.config_invalid"))


# ---------------------------------------------------------------------------------------------- an agent cannot raise the limit

def test_an_agents_staged_config_change_does_not_raise_the_limit(repo):
    base(repo)                                                                  # HEAD: 0.2 seconds
    repo.write(".aigate/lite.toml", "[gate]\nfile_time_limit = 0\n")           # staged: the limit switched off
    repo.write("slow/a.py", TODO)
    repo.add()
    env = {SLOW: "code.todo@slow/*"}
    agent = check(repo, env=env, who="agent")
    assert one(agent, "gate.not_scanned", "slow/a.py")["action"] == "fix"
    assert "0.2s" in one(agent, "gate.not_scanned", "slow/a.py")["message"]
    person = check(repo, env=env)                                               # a person's own config is their choice
    assert not find(person, "gate.not_scanned")


def test_an_agent_cannot_raise_the_limit_in_the_unstaged_worktree_either(repo):
    base(repo)
    repo.write("slow/a.py", TODO)
    repo.add()
    repo.write(".aigate/lite.toml", "[gate]\nfile_time_limit = 600\n")         # not even staged
    agent = check(repo, env={SLOW: "code.todo@slow/*"}, who="agent")
    assert "0.2s" in one(agent, "gate.not_scanned", "slow/a.py")["message"]


# ---------------------------------------------------------------------------------------------- the test variables

def test_the_test_variable_does_nothing_unless_it_names_a_rule_and_a_file(repo):
    base(repo)
    repo.write("a.py", TODO)
    repo.add()
    plain = normalise(check(repo))
    for value in ("", "code.todo@nomatch/*", "no.such.rule", "@a.py", "code.todo@", "../../etc/passwd"):
        assert normalise(check(repo, env={SLOW: value})) == plain, value


def test_the_test_variable_never_removes_a_stricter_finding(repo):
    base(repo)
    repo.write("slow/k.py", f'KEY = "{AWS}"\n{TODO}')
    repo.write("ok/b.py", TODO)
    repo.add()
    for who in (None, "agent"):
        plain = check(repo, who=who)
        slowed = check(repo, env={SLOW: "code.todo@slow/*"}, who=who)
        blocks = lambda res: {(f["rule"], f["path"]) for f in res["findings"] if f["action"] == "block"}
        assert blocks(plain) <= blocks(slowed)
        assert RANK[slowed["verdict"]] >= RANK[plain["verdict"]]


# ---------------------------------------------------------------------------------------------- the result cache

def test_a_timed_out_file_is_never_stored_and_the_output_is_the_same_with_the_cache_on_and_off(repo):
    base(repo)
    repo.write("slow/a.py", TODO)
    repo.write("ok/b.py", "import json\n\n\ndef dump(x):\n    return json.dumps(x)\n")
    repo.commit("files")
    env = {SLOW: "code.todo@slow/*"}
    off, _ = run_tool(repo, "check", "--all", "--offline", "--format", "json", "--no-cache", env=env)
    cold, p1 = run_tool(repo, "check", "--all", "--offline", "--format", "json", "--cache", env=env)
    warm, p2 = run_tool(repo, "check", "--all", "--offline", "--format", "json", "--cache", env=env)
    assert p1.get("cache_hits", 0) == 0 and p2.get("cache_hits", 0) > 0            # the cache really was used
    docs = [json.loads(p.stdout) for p in (off, cold, warm)]
    assert normalise(docs[0]) == normalise(docs[1]) == normalise(docs[2])
    assert one(docs[2], "gate.not_scanned", "slow/a.py")                            # a second run still sees the timeout
    assert docs[2]["not_scanned"] == [{"path": "slow/a.py", "reason": "timed_out"}]


def test_an_oversize_file_is_not_hidden_by_a_warm_cache(repo):
    base(repo, NOLIMIT)
    oversize(repo)
    repo.commit("big")
    outs = [json.loads(run_tool(repo, "check", "--all", "--offline", "--format", "json", flag)[0].stdout)
            for flag in ("--no-cache", "--cache", "--cache")]
    assert normalise(outs[0]) == normalise(outs[1]) == normalise(outs[2])
    assert outs[2]["not_scanned"] == [{"path": "big/data.json", "reason": "oversize"}]
    assert one(outs[2], "gate.not_scanned", "big/data.json")


# ---------------------------------------------------------------------------------------------- nothing is softer than before

def test_existing_skips_keep_every_finding_they_had(repo):
    base(repo, NOLIMIT)
    repo.write("a/long.py", f'KEY = "{AWS}"  # ' + "x" * 6000 + "\n")              # a key on a long line
    repo.write("b/big.js", f'var KEY = "{AWS}";\n' + ("// " + WORDS) * 2100)       # a key in an oversize file
    put(repo, "c/latin.py", f'KEY = "{AWS}"  # caf\xe9\n'.encode("latin-1"))       # a key, not UTF-8
    put(repo, "d/blob.dat", f"{AWS}\n".encode() + b"\x00" * 40)                    # a key-shaped run in a binary file
    repo.add()
    for who in (None, "agent"):
        res = check(repo, who=who)
        keyed = {f["path"] for f in find(res, "secrets.hardcoded")}
        assert keyed == {"a/long.py", "b/big.js", "c/latin.py"}, (who, keyed)
        assert all(f["action"] == "block" for f in find(res, "secrets.hardcoded"))
        assert reasons(res) == {"a/long.py": "long_line", "b/big.js": "oversize", "c/latin.py": "undecodable",
                                "d/blob.dat": "binary"}
        assert not [f for f in find(res, "gate.not_scanned") if f["path"] == "d/blob.dat"]


# ---------------------------------------------------------------------------------------------- the rule and its documents

def test_the_rule_is_in_the_table_with_the_levels_of_the_spec():
    rule = aigate.RULES["gate.not_scanned"]
    assert (rule.action, rule.severity) == ("fix", "medium")                        # the agent's level; a person's change gets warn
    assert aigate.RULE_CACHE_CLASS["gate.not_scanned"] == "file-uncached"
    assert len(aigate.RULES) == 90


def test_contract_and_docs_name_the_key_the_rule_and_the_limits():
    contract = (ROOT / "docs" / "CONTRACT.md").read_text(encoding="utf-8")
    assert "not_scanned" in contract and "gate.not_scanned" in contract
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "file_time_limit" in readme and "2 MB" in readme
    assert "file_time_limit" in (ROOT / "docs" / "CONFIGURATION.md").read_text(encoding="utf-8")
    assert "file_time_limit" in (ROOT / "examples" / "lite.toml").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------------------- the nightly report

def test_the_slowest_checks_are_printed_only_when_asked(repo):
    base(repo)
    for i in range(14):
        repo.write(f"app/m{i:02d}.py", "import json\n\n\ndef dump(x):\n    return json.dumps(x)\n")
    repo.add()
    quiet = repo.run("check", "--format", "json", env=clean_env(repo))
    assert "aigate-slowest" not in quiet.stderr
    loud = repo.run("check", "--format", "json", env={**clean_env(repo), "AIGATE_PROFILE_CHECKS": "1"})
    lines = [ln for ln in loud.stderr.splitlines() if ln.startswith("aigate-slowest: ")]
    assert len(lines) == 1
    rows = json.loads(lines[0][len("aigate-slowest: "):])
    assert 1 <= len(rows) <= 10 and rows == sorted(rows, reverse=True)
    assert all(len(r) == 3 and r[1] in dict(aigate.FILE_STAGES) and r[2].startswith("app/") for r in rows)
    assert normalise(json.loads(loud.stdout)) == normalise(json.loads(quiet.stdout))


def test_the_evaluation_runner_prints_the_ten_slowest_training_checks_and_never_a_held_out_case():
    import importlib.util
    spec = importlib.util.spec_from_file_location("eval_run_slowest", ROOT / "eval" / "run.py")
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    train, held = ev.Case.__new__(ev.Case), ev.Case.__new__(ev.Case)
    train.id, train.holdout, held.id, held.holdout = "train-case", False, "held-case", True
    rows = [[0.1 * i, "python", f"f{i}.py"] for i in range(1, 15)]
    results = {("train-case", "person"): {"slowest": rows}, ("held-case", "person"): {"slowest": [[99.0, "python", "h.py"]]}}
    lines = ev.slowest_lines([train, held], results, 10)
    assert len(lines) == 10 and "held-case" not in "\n".join(lines) and "h.py" not in "\n".join(lines)
    assert lines[0].split()[0] == "1.4s" and "f14.py" in lines[0] and "train-case" in lines[0]


# ---------------------------------------------------------------------------------------------- the whole secrets stage is outside the limit

def split_key():
    """A provider key written as two adjacent literals: found only by the folding pass of the secrets stage (not by the plain
    provider pass). Built at run time, like every key in a test."""
    return 'k = "ghp_" "' + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8" + '"\n'


def folded_forms():
    """The key as a split literal, a `+` chain and a joined list."""
    tail = "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    return {"split.py": 'k = "ghp_" "' + tail + '"\n', "plus.py": 'k = "ghp_" + "' + tail + '"\n',
            "join.py": 'k = "".join(["ghp_", "' + tail + '"])\n'}


@pytest.mark.parametrize("who", [None, "agent"])
def test_a_folded_or_split_key_is_a_block_when_the_per_file_limit_is_tiny(repo, who):
    base(repo, "[gate]\nfile_time_limit = 0.000001\n")
    for name, text in folded_forms().items():
        repo.write(name, text)
    repo.add()
    res = check(repo, who=who)
    for name in folded_forms():
        assert one(res, "secrets.hardcoded", name)["action"] == "block", name
        assert reasons(res)[name] == "timed_out"                                    # the other stages did time out
    assert res["verdict"] == "block" and res["code"] == 1


@pytest.mark.parametrize("who", [None, "agent"])
@pytest.mark.parametrize("slow_rule", ["secrets.generic", "secrets.hardcoded", "secrets.env_file"])
def test_the_test_variable_on_a_secrets_rule_cannot_drop_a_secrets_finding(repo, slow_rule, who):
    base(repo)
    for name, text in folded_forms().items():
        repo.write(name, text)
    repo.write("conf.py", 'password = "Sup3rS3cretValue!"\n')
    repo.add()
    plain = check(repo, who=who)
    res = check(repo, env={SLOW: f"{slow_rule}@*", CAP: "0.2"}, who=who)
    for name in folded_forms():
        assert one(res, "secrets.hardcoded", name)["action"] == "block", name
    assert res["verdict"] == "block" and res["code"] == 1
    for f in find(plain, "secrets.generic"):                                        # a generic finding keeps its level
        assert one(res, "secrets.generic", f["path"])["action"] == f["action"]
    assert find(plain, "secrets.generic")                                           # the fixture does produce one


def test_a_person_keeps_the_level_of_a_generic_secret_in_a_file_that_times_out(repo):
    base(repo, "[gate]\nfile_time_limit = 0.000001\n")
    repo.write("conf.py", 'password = "Sup3rS3cretValue!"\n')
    repo.add()
    timed = check(repo)
    base_repo_level = [f["action"] for f in find(timed, "secrets.generic")]
    assert base_repo_level and reasons(timed) == {"conf.py": "timed_out"}
    repo.write(".aigate/lite.toml", "[gate]\nfile_time_limit = 0\n")
    repo.add()
    assert [f["action"] for f in find(check(repo), "secrets.generic")] == base_repo_level


def test_the_secrets_stage_is_under_the_key_scan_cap_and_not_the_per_file_limit(repo):
    base(repo, "[gate]\nfile_time_limit = 0.000001\n")
    repo.write("split.py", split_key())
    repo.add()
    plain = check(repo, env={SLOW: "no.such.rule"})
    assert one(plain, "secrets.hardcoded", "split.py")                              # found although the limit is spent at once
    capped = check(repo, env={SLOW: "secrets.generic@split.py", CAP: "0.2"})
    person_cap = one(capped, "gate.not_scanned", "split.py")
    assert person_cap["action"] == "fix" and "0.2s" in person_cap["message"]       # the cap, and not the per-file limit
    agent_cap = one(check(repo, env={SLOW: "secrets.generic@split.py", CAP: "0.2"}, who="agent"), "gate.not_scanned", "split.py")
    assert agent_cap["action"] == "block"


def test_a_real_cap_hit_inside_the_secrets_stage_keeps_what_was_found_and_lists_the_file(repo):
    base(repo, NOLIMIT)
    body = "".join(f'token_{i} = "some string literal {i} here" + name\n' for i in range(3000))
    repo.write("big.py", f'KEY = "{AWS}"\n' + body + split_key())
    repo.add()
    res = check(repo, env={CAP: "0.05"})
    assert one(res, "secrets.hardcoded", "big.py")["action"] == "block"             # the provider pass ran first
    assert reasons(res) == {"big.py": "timed_out"} and one(res, "gate.not_scanned", "big.py")["action"] == "fix"
    agent = check(repo, env={CAP: "0.05"}, who="agent")
    assert one(agent, "gate.not_scanned", "big.py")["action"] == "block" and agent["code"] == 1


# ---------------------------------------------------------------------------------------------- a binary file stays list-only

@pytest.mark.parametrize("who", [None, "agent"])
def test_a_lone_binary_file_is_listed_and_has_no_finding_as_before(repo, who):
    base(repo, None)
    put(repo, "assets/logo.bin", PNG)
    repo.add()
    res = check(repo, who=who)
    assert res["findings"] == [] and reasons(res) == {"assets/logo.bin": "binary"}
    assert res["verdict"] == "pass" and res["code"] == 0                            # what origin/main gave, for an agent too


def test_changelog_and_contract_say_that_a_binary_file_is_listed_without_a_finding():
    for name in ("CHANGELOG.md", "docs/CONTRACT.md"):
        text = (ROOT / name).read_text(encoding="utf-8").lower()
        assert re.search(r"binary files? (is|are) (only )?listed[^.]*without a finding", text), name


# ---------------------------------------------------------------------------------------------- the cache and the limit

def test_a_file_whose_other_stages_timed_out_is_stored_only_as_far_as_it_was_scanned(repo):
    """No stage that timed out (or never ran) is stored as clean: a second run with the cache on still has to run it."""
    base(repo, "[gate]\nfile_time_limit = 0.000001\n")
    repo.write("ok/a.py", "import json\n\n\ndef dump(x):\n    return json.dumps(x)\n")
    repo.commit("files")
    args = ("check", "--all", "--offline", "--format", "json", "--cache")
    first, p1 = run_tool(repo, *args)
    second, p2 = run_tool(repo, *args)
    assert p1.get("cache_hits", 0) == 0
    assert {"path": "ok/a.py", "reason": "timed_out"} in json.loads(second.stdout)["not_scanned"]
    assert p2.get("cache_miss_paths", []) == ["ok/a.py"]                              # a stage that timed out was not stored as clean


def test_the_test_variable_switches_the_cache_off_for_the_files_it_names(repo):
    base(repo)
    repo.write("slow/a.py", TODO)
    repo.write("ok/b.py", "import json\n\n\ndef dump(x):\n    return json.dumps(x)\n")
    repo.commit("files")
    args = ("check", "--all", "--offline", "--format", "json", "--cache")
    env = {SLOW: "secrets.generic@slow/*", CAP: "0.2"}
    run_tool(repo, *args)                                                           # a clean run fills the cache
    again, prof = run_tool(repo, *args, env=env)
    res = json.loads(again.stdout)
    assert reasons(res) == {"slow/a.py": "timed_out"}                               # a cached clean stage cannot hide the slowdown
    assert prof.get("cache_hits", 0) > 0                                            # the other file still came from the cache


def test_the_cache_note_in_the_configuration_guide_names_the_order_effect():
    text = (ROOT / "docs" / "CONFIGURATION.md").read_text(encoding="utf-8").lower()
    assert "not re-timed" in text and "file_time_limit" in text


def test_the_documentation_says_the_time_limit_is_off_by_default_and_how_to_turn_it_on():
    for name in ("README.md", "docs/CONFIGURATION.md", "CHANGELOG.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "off by default" in text and "file_time_limit = 20" in text, name
    assert "off by default" in (ROOT / "examples" / "lite.toml").read_text(encoding="utf-8")
    assert "the rules of a timed-out stage are not reported" in (ROOT / "docs" / "CONFIGURATION.md").read_text(encoding="utf-8")
    assert "5 seconds a file" not in (ROOT / "aigate_lite.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------------------- the limit is off unless it is set

def slow_eval_file():
    """A person's BLOCK (eval of user input under a sensitive path) in a file with a long, slow tail of plain lines."""
    pad = "".join("v = " + " + ".join(f"a{k}" for k in range(300)) + "\n" for _ in range(220))
    return "eval(user)\n" + pad


def test_without_a_limit_a_slow_file_keeps_its_findings_in_a_hook_run_as_a_person(repo):
    base(repo, None)
    repo.write("auth/x.py", slow_eval_file())
    repo.add()
    proc = repo.run("check", "--staged", "--format", "json", env=clean_env(repo))
    res = json.loads(proc.stdout)
    assert one(res, "security.eval", "auth/x.py")["action"] == "block"
    assert res["verdict"] == "block" and proc.returncode == 1
    assert res["not_scanned"] == [] and not find(res, "gate.not_scanned")


def test_with_a_limit_in_the_config_a_slow_file_still_times_out_and_is_listed(repo):
    base(repo, "[gate]\nfile_time_limit = 20\n")
    repo.write("slow/a.py", TODO)
    repo.add()
    res = check(repo, env={SLOW: "code.todo@slow/*"})
    assert "time limit (20s) reached" in one(res, "gate.not_scanned", "slow/a.py")["message"]
    assert one(res, "gate.not_scanned", "slow/a.py")["action"] == "warn"
