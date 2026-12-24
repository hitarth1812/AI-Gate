#!/usr/bin/env python3
"""The CLEAN family: which public repositories are in it, and at which commit.

    py eval/tools/pin_clean.py --select    # network: apply the rule in eval/clean_set.json and add what is missing to that file
    py eval/tools/pin_clean.py             # write eval/corpus|holdout/clean-*/case.toml for every entry that has none yet

`eval/clean_set.json` holds the selection rule, its source, the date, every repository with its pinned commit, and every candidate
the rule passed over with the reason. The rule is applied by this script, not by hand, so nobody can pick friendly projects. An entry
is never removed, whatever the tool says about it: a wrong finding is fixed or stays published. A case file that exists is never
rewritten (it can hold label decisions). Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import urllib.request
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
CLEAN_SET = HERE / "clean_set.json"
RANKING = "https://packages.ecosyste.ms/api/v1/registries/{registry}/packages?sort=dependent_repos_count&order=desc&per_page=100"


def group_of(language: str, groups: dict) -> str | None:
    return next((g for g, spec in groups.items() if language.lower() in spec["languages"]), None)


def owner_of(repo: str) -> str:
    return repo.split("/")[0].lower()


def refusal(pkg: dict, group: dict, rule: dict, repos: set, owners: set) -> str | None:
    """Why the rule passes over this package's repository, or None when it takes it. `repos` and `owners` are what is already in."""
    m = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?/?", pkg.get("repository_url") or "")
    meta = pkg.get("repo_metadata") or {}
    if not m:
        return "not hosted on github.com"
    if m[1].lower() in repos:
        return "already in the set"
    if owner_of(m[1]) in owners:
        return "its owner already has a repository in this language"
    if meta.get("archived"):
        return "archived"
    if (meta.get("language") or "").lower() not in group["languages"]:
        return f"its main language is {meta.get('language') or 'unknown'}"
    if not isinstance(meta.get("size"), int) or meta["size"] > rule["max_size_kb"]:
        return f"larger than {rule['max_size_kb']} KB" if isinstance(meta.get("size"), int) else "size unknown"
    return None


def release_tag(refs: dict, version: str) -> str | None:
    """The tag of a release: the shortest tag that is the version, or ends with it after a non-version character."""
    pat = re.compile(r"(?:|.*[^0-9.])" + re.escape(version))
    return min((t for t in refs if pat.fullmatch(t)), key=lambda t: (len(t), t), default=None)


def tags_of(repo: str) -> dict:
    """{tag: commit}; an annotated tag is peeled to its commit."""
    out = subprocess.run(["git", "ls-remote", "--tags", f"https://github.com/{repo}"], capture_output=True, text=True, check=True).stdout
    refs: dict = {}
    for line in out.splitlines():
        sha, ref = line.split("\t")
        name = ref.removeprefix("refs/tags/")
        if name.endswith("^{}"):
            refs[name[:-3]] = sha
        else:
            refs.setdefault(name, sha)
    return refs


def ranking(registry: str) -> list:
    req = urllib.request.Request(RANKING.format(registry=registry), headers={"User-Agent": "clean-set-selection/1.0"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)


def select(data: dict, fetch=ranking, tags=tags_of) -> list:
    """Extend data["repositories"] until every group holds the rule's minimum. Returns the new entries."""
    rule, added = data["rule"], []
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    for name, group in rule["groups"].items():
        have = [r for r in data["repositories"] if group_of(r["language"], rule["groups"]) == name]
        if len(have) >= rule["per_group"]:
            continue
        repos, owners = {r["repo"].lower() for r in data["repositories"]}, {owner_of(r["repo"]) for r in have}
        for rank, pkg in enumerate(fetch(group["registry"]), 1):
            if len(have) >= rule["per_group"]:
                break
            why = refusal(pkg, group, rule, repos, owners)
            repo = re.sub(r"^https://github\.com/|(?:\.git)?/?$", "", pkg.get("repository_url") or "")
            version = pkg.get("latest_release_number") or ""
            refs = {} if why else tags(repo)
            tag = release_tag(refs, version) if version and not why else None
            if why is None and tag is None:
                why = f"no tag for its latest release {version or '(none)'}"
            if why:
                if why != "already in the set":
                    data["passed_over"].append({"group": name, "rank": rank, "package": pkg.get("name"), "reason": why})
                continue
            language = pkg["repo_metadata"]["language"].lower()
            entry = {"id": f"clean-{group['short'][language]}-{repo.split('/')[1].lower().replace('.', '-')}", "repo": repo, "tag": tag,
                     "sha": refs[tag], "language": language, "chosen": f"rule, {today}, rank {rank} ({pkg['name']})"}
            for bucket in (data["repositories"], have, added):
                bucket.append(entry)
            repos.add(repo.lower())
            owners.add(owner_of(repo))
        if len(have) < rule["per_group"]:
            raise SystemExit(f"{name}: the ranking gave {len(have)} of {rule['per_group']} repositories")
    return added


def case_text(e: dict) -> str:
    url = f"https://github.com/{e['repo']}"
    return "\n".join([
        f"id = {json.dumps(e['id'])}", 'source = "clean"', f"language = {json.dumps(e['language'])}",
        f"origin = {json.dumps(url + ' @ ' + e['tag'] + ' (ls-remote, peeled)')}", 'who = "person"', 'mode = "clean"',
        'label_status = "frozen"', f"repo = {json.dumps(url)}", f"sha = {json.dumps(e['sha'])}",
        'note = "a popular, well-maintained project: a person must see 0 BLOCK"']) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--select", action="store_true", help="apply the selection rule (network) and extend eval/clean_set.json")
    args = ap.parse_args(argv)
    data = json.loads(CLEAN_SET.read_text(encoding="utf-8"))
    if args.select:
        for e in select(data):
            print(f"{e['id']:28} {e['tag']:24} {e['sha']}  {e['chosen']}")
        CLEAN_SET.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        return 0
    for e in data["repositories"]:
        path = HERE / ("holdout" if zlib.crc32(e["id"].encode()) % 5 == 0 else "corpus") / e["id"] / "case.toml"
        if path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(case_text(e), encoding="utf-8", newline="\n")
        print(f"{e['id']:28} {e['sha']}  -> {path.parent.parent.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
