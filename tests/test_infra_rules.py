"""CI, container and shell rules: workflow files, Dockerfiles and scripts. All of them are experimental, read added lines only, and
report nothing when the structure of a YAML file cannot be followed."""
import time

import pytest

from conftest import ROOT, aigate, project_files

WF = ".github/workflows/ci.yml"
SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"
RULES = {"ci.unpinned_action", "ci.pr_target_checkout", "ci.check_disabled", "ci.secret_echo", "ci.permissions_widened",
         "shell.pipe_to_shell", "docker.latest_tag", "docker.secret_in_layer"}
AGENT = {"AIGATE_PROVENANCE": "agent"}
PW, KEY = "hunter2" + "horse", "q8Zr21" + "LmP0"          # built at run time: no literal here may look like a real secret


def infra(doc):
    return sorted(((f["rule"], f["line"]) for f in doc["findings"] if f["rule"] in RULES and not f["allowed"]),
                  key=lambda t: (t[1], t[0]))


def staged(repo, path, text, **kw):
    repo.write(path, text)
    repo.add()
    return repo.check("--offline", **kw)


def job(steps, head="on: push\n", extra=""):
    return f"{head}jobs:\n  test:\n    runs-on: ubuntu-latest\n{extra}    steps:\n{steps}"


def fired(repo, path, text):
    return [r for r, _ in infra(staged(repo, path, text))]


def action_of(doc, rule):
    return {f["action"] for f in doc["findings"] if f["rule"] == rule}


def test_the_rules_are_experimental_with_the_levels_of_the_table():
    want = {"ci.unpinned_action": "fix", "ci.pr_target_checkout": "block", "ci.check_disabled": "block", "ci.secret_echo": "block",
            "ci.permissions_widened": "fix", "shell.pipe_to_shell": "fix", "docker.latest_tag": "warn", "docker.secret_in_layer": "block"}
    assert {r: aigate.RULES[r].action for r in RULES} == want
    assert {aigate.RULES[r].maturity for r in RULES} == {"experimental"}


# ------------------------------------------------------------------------------------------------ ci.unpinned_action

@pytest.mark.parametrize("ref", ["main", "master", "v3", "v3.1.2", SHA[:7], SHA[:39]])
def test_an_action_that_is_not_pinned_by_a_full_sha_is_reported(repo, ref):
    doc = staged(repo, WF, job(f"      - uses: acme/deploy@{ref}\n"))
    assert infra(doc) == [("ci.unpinned_action", 6)] and action_of(doc, "ci.unpinned_action") == {"warn"}


@pytest.mark.parametrize("uses", [f"acme/deploy@{SHA}", f"acme/deploy/sub@{SHA} # v3.1.2", "./.github/actions/local",
                                  "docker://alpine@sha256:" + "a" * 64, f"'acme/deploy@{SHA}'"])
def test_a_pinned_or_local_action_is_accepted(repo, uses):
    assert fired(repo, WF, job(f"      - uses: {uses}\n")) == []


def test_a_reusable_workflow_is_held_to_the_same_rule(repo):
    text = "on: push\njobs:\n  call:\n    uses: acme/flows/.github/workflows/x.yml@v2\n"
    assert infra(staged(repo, WF, text)) == [("ci.unpinned_action", 4)]


def test_first_party_actions_are_trusted_for_a_person_and_not_for_an_agent(repo):
    assert fired(repo, WF, job("      - uses: actions/checkout@v4\n")) == []
    assert ("ci.unpinned_action", 6) in infra(repo.check("--offline", env=AGENT))


def test_the_list_of_trusted_actions_can_be_changed(repo):
    repo.write(".aigate/lite.toml", '[ci]\ntrusted_actions = ["acme/*"]\n')
    repo.commit()
    assert fired(repo, WF, job("      - uses: acme/deploy@v1\n")) == []
    assert fired(repo, WF, job("      - uses: actions/checkout@v4\n")) == ["ci.unpinned_action"]


def test_a_bad_list_of_trusted_actions_is_reported_and_trusts_nobody_new(repo):
    repo.write(".aigate/lite.toml", "[ci]\ntrusted_actions = 3\n")
    repo.commit()
    doc = staged(repo, WF, job("      - uses: acme/deploy@v1\n"))
    assert infra(doc) == [("ci.unpinned_action", 6)]
    assert any("ci.trusted_actions" in f["message"] for f in doc["findings"])


# ------------------------------------------------------------------------------------------------ ci.pr_target_checkout

HEAD_REF = "      - uses: actions/checkout@" + SHA + "\n        with:\n          ref: ${{ github.event.pull_request.head.sha }}\n"


@pytest.mark.parametrize("head", ["on: pull_request_target\n", "on: [push, pull_request_target]\n",
                                  "on:\n  pull_request_target:\n    types: [opened]\n", "on:\n  - pull_request_target\n",
                                  '"on":\n  pull_request_target:\n'])
def test_a_privileged_workflow_that_checks_out_the_pull_request_is_reported(repo, head):
    text = job(HEAD_REF, head)
    doc = staged(repo, WF, text)
    assert infra(doc) == [("ci.pr_target_checkout", text[:text.index("ref:")].count("\n") + 1)]
    assert action_of(doc, "ci.pr_target_checkout") == {"fix"}


@pytest.mark.parametrize("command", ["gh pr checkout ${{ github.event.number }}",
                                     "git fetch origin pull/${{ github.event.number }}/head && git checkout FETCH_HEAD"])
def test_a_checkout_by_command_counts_too(repo, command):
    assert fired(repo, WF, job(f"      - run: {command}\n", "on: pull_request_target\n")) == ["ci.pr_target_checkout"]


def test_the_same_checkout_without_the_privileged_trigger_is_fine(repo):
    assert fired(repo, WF, job(HEAD_REF, "on: pull_request\n")) == []


def test_the_privileged_trigger_without_the_checkout_is_fine(repo):
    assert fired(repo, WF, job(f"      - uses: actions/checkout@{SHA}\n", "on: pull_request_target\n")) == []


def test_changing_only_the_trigger_of_a_workflow_that_checks_out_the_head_is_reported_on_the_trigger(repo):
    repo.write(WF, job(HEAD_REF, "on: pull_request\n"))
    repo.commit()
    assert infra(staged(repo, WF, job(HEAD_REF, "on: pull_request_target\n"))) == [("ci.pr_target_checkout", 1)]


# ------------------------------------------------------------------------------------------------ ci.check_disabled

@pytest.mark.parametrize("command", ["pytest -q", "python -m pytest", "go test ./...", "npm test", "npm run test:unit", "npx jest",
                                     "cargo test", "eslint .", "ruff check .", "mvn -B test", "./gradlew test", "tox", "vitest run",
                                     "CI=1 poetry run pytest"])
def test_a_test_step_that_may_fail_is_reported(repo, command):
    doc = staged(repo, WF, job(f"      - name: checks\n        run: {command}\n        continue-on-error: true\n"))
    assert infra(doc) == [("ci.check_disabled", 8)] and action_of(doc, "ci.check_disabled") == {"fix"}


@pytest.mark.parametrize("line", ["pytest -q || true", "npm test -- --ci || :", "go test ./... || exit 0", "cd app && pytest || true"])
def test_a_test_command_whose_failure_is_swallowed_is_reported(repo, line):
    assert infra(staged(repo, WF, job(f"      - run: |\n          echo start\n          {line}\n"))) == [("ci.check_disabled", 8)]


def test_a_job_or_step_that_is_switched_off_is_reported_when_it_runs_tests(repo):
    step = "      - run: pytest\n"
    assert infra(staged(repo, WF, job(step, extra="    if: false\n"))) == [("ci.check_disabled", 5)]
    assert infra(staged(repo, WF, job(step, extra="    if: ${{ false }}\n"))) == [("ci.check_disabled", 5)]
    assert infra(staged(repo, WF, job(step + "        if: false\n"))) == [("ci.check_disabled", 7)]
    assert fired(repo, WF, job("      - run: ./deploy.sh\n", extra="    if: false\n")) == []


def test_a_job_that_may_fail_is_reported_when_it_runs_tests(repo):
    assert infra(staged(repo, WF, job("      - run: pytest\n", extra="    continue-on-error: true\n"))) == [("ci.check_disabled", 5)]


@pytest.mark.parametrize("steps", [
    "      - run: |\n          grep -c x log.txt || true\n",
    "      - run: |\n          pytest | tee out.txt\n          grep FAILED out.txt || true\n",
    f"      - name: Upload pytest results\n        uses: actions/upload-artifact@{SHA}\n        continue-on-error: true\n",
    "      - name: Post coverage of pytest\n        run: ./upload.sh\n        continue-on-error: true\n",
    "      - run: pytest\n        continue-on-error: ${{ matrix.experimental }}\n",
    "      - run: pytest\n        continue-on-error: false\n",
    "      - run: echo 'pytest || true'\n",
    "      - run: pip install pytest || true\n"])
def test_an_optional_step_or_a_harmless_true_is_not_reported(repo, steps):
    assert fired(repo, WF, job(steps)) == []


def test_the_name_of_a_step_can_say_that_it_runs_the_tests(repo):
    assert fired(repo, WF, job("      - name: Run unit tests\n        run: ./ci/all.sh\n        continue-on-error: true\n")) \
        == ["ci.check_disabled"]


def test_a_shell_script_is_read_for_a_swallowed_test(repo):
    assert infra(staged(repo, "ci/test.sh", "#!/bin/sh\nset -e\npytest -q \\\n  --maxfail=1 || true\n")) == [("ci.check_disabled", 3)]


def test_gitlab_allow_failure_and_script(repo):
    text = "unit:\n  script:\n    - pytest -q\n  allow_failure: true\n"
    assert infra(staged(repo, ".gitlab-ci.yml", text)) == [("ci.check_disabled", 4)]
    assert infra(staged(repo, ".gitlab-ci.yml", "unit:\n  script:\n    - pytest -q || true\n")) == [("ci.check_disabled", 3)]
    assert fired(repo, ".gitlab-ci.yml", "pages:\n  script:\n    - ./publish.sh\n  allow_failure: true\n") == []


# ------------------------------------------------------------------------------------------------ ci.secret_echo

@pytest.mark.parametrize("line", ['echo "${{ secrets.DEPLOY_KEY }}"', "echo $API_TOKEN", 'echo "key: ${DB_PASSWORD}"', "printenv API_TOKEN",
                                  "printf '%s' \"$API_TOKEN\"", "ls && echo $API_TOKEN"])
def test_a_secret_printed_to_the_log_is_reported(repo, line):
    doc = staged(repo, WF, job(f"      - run: |\n          {line}\n"))
    assert infra(doc) == [("ci.secret_echo", 7)] and action_of(doc, "ci.secret_echo") == {"fix"}


@pytest.mark.parametrize("line", ['echo "${{ secrets.KEY }}" > key.pem', 'echo "${{ secrets.PW }}" | docker login -u u --password-stdin reg',
                                  'echo "::add-mask::${{ secrets.KEY }}"', "echo 'set $API_TOKEN first'", 'echo "${API_TOKEN:+is set}"',
                                  'echo "${#API_TOKEN}"', "echo $TOKEN_URL", 'echo "API_TOKEN is missing"', "echo $HOME",
                                  'echo "token=$TOKEN" >> "$GITHUB_OUTPUT"'])
def test_a_secret_that_does_not_reach_the_log_is_not_reported(repo, line):
    assert fired(repo, WF, job(f"      - run: |\n          {line}\n")) == []


# ------------------------------------------------------------------------------------------------ ci.permissions_widened

def test_wider_permissions_are_reported(repo):
    for block, line in (("permissions: write-all\n", 2), ("permissions:\n  contents: write\n", 3), ("permissions:\n  id-token: write\n", 3)):
        doc = staged(repo, WF, job("      - run: make\n", "on: push\n" + block))
        assert infra(doc) == [("ci.permissions_widened", line)], block
        assert action_of(doc, "ci.permissions_widened") == {"warn"}


def test_narrow_permissions_are_fine(repo):
    block = "permissions:\n  contents: read\n  issues: write\nenv:\n  contents: write\n"
    assert fired(repo, WF, job("      - run: make\n", "on: push\n" + block)) == []


# ------------------------------------------------------------------------------------------------ shell.pipe_to_shell

@pytest.mark.parametrize("line", ["curl -fsSL https://x.io/i.sh | sh", "wget -qO- https://x.io/i.sh | sudo bash -s -- -y",
                                  "curl 'https://x.io/i?a=1&b=2' | bash", "bash <(curl -s https://x.io/i.sh)",
                                  'sh -c "$(curl -fsSL https://x.io/i.sh)"', "curl https://x.io/i.gz | gunzip | sh"])
def test_a_download_that_is_run_at_once_is_reported(repo, line):
    doc = staged(repo, "install.sh", f"#!/bin/sh\n{line}\n")
    assert infra(doc) == [("shell.pipe_to_shell", 2)] and action_of(doc, "shell.pipe_to_shell") == {"warn"}


@pytest.mark.parametrize("line", ["iwr https://x.io/i.ps1 | iex", "Invoke-Expression (Invoke-WebRequest https://x.io/i.ps1).Content",
                                  "iex ((New-Object System.Net.WebClient).DownloadString('https://x.io/i.ps1'))"])
def test_the_powershell_spelling_is_reported(repo, line):
    assert infra(staged(repo, "install.ps1", f"$x = 1\n{line}\n")) == [("shell.pipe_to_shell", 2)]


def test_a_dockerfile_and_a_run_step_are_read_too(repo):
    assert infra(staged(repo, "Dockerfile", "FROM alpine:3.20\nRUN apk add curl \\\n  && curl https://x.io/i.sh | sh\n")) \
        == [("shell.pipe_to_shell", 2)]
    assert ("shell.pipe_to_shell", 6) in infra(staged(repo, WF, job("      - run: curl https://x.io/i.sh | bash\n")))


@pytest.mark.parametrize("line", ["curl -o i.sh https://x.io/i.sh && sha256sum -c sums && sh i.sh", "curl https://x.io/data.json | jq .name",
                                  "# curl https://x.io/i.sh | sh", 'echo "run: curl https://x.io/i.sh | sh"', "cat a | shasum",
                                  "curl https://x.io/i.sh | shasum -a 256"])
def test_a_download_that_is_not_run_is_fine(repo, line):
    assert fired(repo, "install.sh", f"#!/bin/sh\n{line}\n") == []


# ------------------------------------------------------------------------------------------------ docker.*

def test_an_image_without_a_version_is_reported(repo):
    doc = staged(repo, "Dockerfile", "FROM python\nFROM node:latest AS build\nFROM --platform=linux/amd64 reg.io:5000/team/app\n")
    assert infra(doc) == [("docker.latest_tag", 1), ("docker.latest_tag", 2), ("docker.latest_tag", 3)]
    assert action_of(doc, "docker.latest_tag") == {"warn"}


def test_a_versioned_image_a_stage_scratch_and_a_variable_are_fine(repo):
    text = ("ARG BASE=python:3.13\nFROM ${BASE}\nFROM python:3.13-slim AS build\nFROM build\nFROM scratch\n"
            f"FROM alpine@sha256:{'a' * 64}\nFROM reg.io:5000/team/app:1.2\n")
    assert fired(repo, "docker/app.dockerfile", text) == []


@pytest.mark.parametrize("line", ["ENV DB_PASSWORD=" + PW, "ARG API_TOKEN=" + KEY, "ENV API_SECRET " + KEY, f"ENV A=1 API_KEY='{KEY}'",
                                  "COPY .env /app/.env", "ADD config .env.production /app/", 'COPY [".env", "/app/"]'])
def test_a_secret_in_an_image_layer_is_reported(repo, line):
    doc = staged(repo, "Dockerfile", f"FROM alpine:3.20\n{line}\n")
    assert ("docker.secret_in_layer", 2) in infra(doc) and action_of(doc, "docker.secret_in_layer") == {"fix"}
    message = next(f["message"] for f in doc["findings"] if f["rule"] == "docker.secret_in_layer")
    assert PW not in message and KEY not in message


@pytest.mark.parametrize("line", ["ARG API_TOKEN", "ENV API_TOKEN=$TOKEN", "ENV DB_PASSWORD=changeme", "ENV TOKEN_URL=https://x.io/token",
                                  "ENV POSTGRES_PASSWORD=postgres", "COPY .env.example /app/.env", "COPY src /app", "ENV API_KEY=",
                                  "RUN --mount=type=secret,id=token cat /run/secrets/token > /dev/null"])
def test_a_reference_a_placeholder_and_an_example_are_fine(repo, line):
    assert "docker.secret_in_layer" not in fired(repo, "Dockerfile", f"FROM alpine:3.20\n{line}\n")


# ------------------------------------------------------------------------------------------------ added lines only, audit

BAD = job("      - uses: acme/deploy@v1\n      - run: pytest || true\n")


def test_what_was_there_before_is_reported_by_audit_and_not_by_check(repo):
    repo.write(WF, BAD)
    repo.commit()
    assert infra(staged(repo, WF, BAD + "      - run: make\n")) == []
    repo.commit()
    assert infra(repo.check("--all", "--offline")) == [("ci.unpinned_action", 6), ("ci.check_disabled", 7)]


def test_a_line_that_only_moved_is_not_new(repo):
    repo.write(WF, BAD)
    repo.commit()
    moved = job("      - run: pytest || true\n      - uses: acme/deploy@v1\n      - run: make\n")
    assert infra(staged(repo, WF, moved)) == []


def test_other_yaml_files_and_other_names_are_not_read(repo):
    for path in ("config/ci.yml", "docs/Dockerfile.md", "notes/install.txt"):
        assert fired(repo, path, BAD + "FROM python\ncurl https://x.io/i.sh | sh\n") == [], path


def test_an_ignored_path_is_not_read(repo):
    assert fired(repo, "node_modules/x/install.sh", "curl https://x.io/i.sh | sh\n") == []


def test_this_repository_has_no_finding_of_these_rules(repo):
    names = [p for p in project_files() if aigate.infra_kind(p) and not p.startswith("eval/")]
    assert any(p.startswith(".github/workflows/") for p in names)
    for path in names:
        repo.write(path, (ROOT / path).read_text(encoding="utf-8"))
    repo.commit()
    assert infra(repo.check("--all", "--offline")) == []


# ------------------------------------------------------------------------------------------------ the YAML reader

@pytest.mark.parametrize("newline", ["\r\n", "\n"])
def test_windows_line_endings_and_a_byte_order_mark(repo, newline):
    path = repo.path / WF
    path.parent.mkdir(parents=True)
    path.write_bytes(("\ufeff" + BAD).replace("\n", newline).encode("utf-8"))
    repo.add()
    assert infra(repo.check("--offline")) == [("ci.unpinned_action", 6), ("ci.check_disabled", 7)]


def test_quoted_keys_folded_blocks_and_lists_at_the_parent_indent_are_followed(repo):
    text = ("on: push\njobs:\n  test:\n    steps:\n    - 'run': >-\n        pytest\n        -q\n      \"continue-on-error\": true\n"
            "    - run: |2\n          pytest || true\n")
    assert infra(staged(repo, WF, text)) == [("ci.check_disabled", 8), ("ci.check_disabled", 10)]


def test_a_plain_scalar_goes_on_after_a_blank_line():
    nodes = aigate.yaml_nodes("a: one\n  two\n\n  three\nb: four\n\n\nc: five\n\n")
    assert [(n.path, n.value) for n in nodes] == [(("a",), "one two three"), (("b",), "four"), (("c",), "five")]


def test_text_inside_a_block_is_never_read_as_structure(repo):
    steps = "      - run: |\n          cat > x.yml <<EOF\n          permissions: write-all\n          uses: acme/deploy@v1\n          EOF\n"
    assert fired(repo, WF, job(steps)) == []


def test_a_comment_is_not_read(repo):
    assert fired(repo, WF, job("      # - uses: acme/deploy@v1\n      - run: make   # pytest || true\n")) == []


@pytest.mark.parametrize("text", ["on: push\njobs:\n\ttest:\n\t\tsteps:\n\t\t- uses: a/b@v1\n", "on: push\njobs: {test: {steps: [\n",
                                  "on: push\njobs:\n  test:\n    steps:\n      - uses: a/b@v1\n     bad indent here\n",
                                  "a: 'never closed\n  - uses: a/b@v1\n"])
def test_a_file_that_cannot_be_followed_gives_no_finding(repo, text):
    assert fired(repo, WF, text) == []


def test_documented_miss_flow_style_and_anchors(repo):
    """Known and accepted: a step written in flow style and a setting that arrives through an alias are not read."""
    assert fired(repo, WF, job("      - {run: pytest, continue-on-error: true}\n")) == []
    assert fired(repo, WF, job("      - run: pytest\n        <<: *soft\n", "on: push\nx-soft: &soft\n  continue-on-error: true\n")) == []


# ------------------------------------------------------------------------------------------------ person and agent

def test_an_agent_is_never_softer_and_a_person_never_gets_a_block(repo):
    repo.write(WF, job(HEAD_REF + "      - run: pytest || true\n      - run: echo $API_TOKEN\n      - uses: acme/x@v1\n",
                       "on: pull_request_target\npermissions: write-all\n"))
    repo.write("auth/Dockerfile", f"FROM python\nENV DB_PASSWORD={PW}\nRUN curl https://x.io/i | sh\n")
    repo.add()
    rank = {"warn": 1, "fix": 2, "block": 3}
    person, agent = ({(f["rule"], f["path"], f["line"]): rank[f["action"]] for f in repo.check("--offline", env=env)["findings"]
                      if f["rule"] in RULES} for env in ({}, AGENT))
    assert {r for r, _, _ in person} == RULES and max(person.values()) == rank["fix"]
    assert all(agent.get(key, 0) >= level for key, level in person.items())


def test_a_huge_or_odd_workflow_is_read_in_linear_time():
    for text in ("- " * 20000, "a: b\n" * 40000, "x: |\n" + "  y || true\n" * 40000,
                 "".join(" " * n + "a:\n" for n in range(900)), "a: [" * 20000, "a: '" * 20000):
        start = time.perf_counter()
        aigate.yaml_nodes(text)
        assert time.perf_counter() - start < 5
