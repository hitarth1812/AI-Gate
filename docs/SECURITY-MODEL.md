# Security model

What aigate-lite protects, from whom, and what it does not do. Every claim below names the test that pins it (`file::test`, in `tests/`);
`tests/test_security_model_doc.py` fails when a named test does not exist. To report a problem, see [SECURITY.md](../SECURITY.md).

## What is protected, and from whom

The tool protects the history of a repository from the mistakes listed in [CHECKS.md](CHECKS.md): leaked keys, packages that do not exist,
weakened tests, unsafe code. It has four opponents in mind:

| Who | What they might do |
|---|---|
| An over-eager AI agent | commit a mistake, then loosen the gate, skip the hook or hide the finding to get the commit through |
| A careless person | commit a key or a broken test without noticing |
| A hostile pull request | change the configuration, the baseline or the commands so that its own check passes, or run code in CI |
| A hostile cloned repository | run code on your machine through its configuration, a file name or a build file |

## What it does not do

- It does not stop a malicious local user, or an agent with a full shell of your account. Either can remove the hooks, the record and the
  key. [ENFORCEMENT.md](ENFORCEMENT.md) lists what each layer can see.
- It does not prove who wrote a change. An agent is known by its environment, a commit trailer or the configuration; one that hides all
  three is treated as a person.
- It is not a sandbox. Commands you approve with `aigate-lite trust` run with your rights.
- It does not find every mistake. The known misses are in [CHECKS.md](CHECKS.md) and [FALSE_POSITIVES.md](FALSE_POSITIVES.md).
- The agent hook reads a command line; it is not a shell. It makes the easy ways round the gate fail, and guarantees nothing more.

## Trust boundaries

### The configuration

| Claim | Test |
|---|---|
| An AI agent is judged by the configuration at HEAD, so it cannot raise a limit in its own change | `test_resource_limits.py::test_an_agents_staged_config_change_does_not_raise_the_limit` |
| An agent cannot widen, set or clear its own task scope | `test_agent_self_loosening.py::test_an_agent_cannot_add_to_the_scope` |
| An agent cannot write a baseline, and reads it from HEAD | `test_baseline.py::test_an_agent_cannot_write_a_baseline_and_reads_it_from_head` |
| `aigate-lite ci` takes the configuration from the base branch, so a pull request cannot loosen its own check | `test_ci_command.py::test_a_pull_request_cannot_loosen_its_own_gate_through_the_config` |
| A baseline that a pull request adds accepts nothing in that pull request | `test_ci_command.py::test_a_baseline_added_by_the_pull_request_accepts_nothing` |

### Commands and file names of a repository

| Claim | Test |
|---|---|
| `[[commands]]` of a cloned repository do not run until a person approves them | `test_trust.py::test_repo_commands_do_not_run_until_trusted` |
| Any change to the commands needs a new approval | `test_trust.py::test_changed_commands_need_new_approval` |
| An agent cannot approve them, and hidden characters in them are shown | `test_trust.py::test_trust_shows_hidden_characters_and_refuses_agents` |
| A file name cannot inject shell syntax into a command | `test_trust.py::test_files_cannot_inject_shell_syntax` |
| `aigate-lite ci` never runs commands, neither the base's nor the pull request's | `test_ci_command.py::test_commands_of_the_base_and_of_the_pull_request_never_run_in_ci` |
| The GitHub action passes its `args` as data and never to a shell | `test_action.py::test_args_are_data_and_never_reach_a_shell` |

### The hooks and the tool's own code

| Claim | Test |
|---|---|
| A vendored gate that nobody approved stops the commit before it runs | `test_hook_integrity.py::test_a_changed_vendored_gate_stops_the_commit_before_the_script_runs` |
| A deleted hook record blocks an agent's commit | `test_hook_integrity.py::test_a_deleted_record_is_a_block_for_an_agent_and_a_note_for_a_person` |
| An agent cannot install, set up, unvendor or approve the gate | `test_agent_self_loosening.py::test_an_agent_cannot_install_set_up_unvendor_or_approve_the_gate_and_nothing_is_written` |
| An agent cannot uninstall the hooks | `test_agent_self_loosening.py::test_an_agent_cannot_uninstall_the_hooks` |
| Hook integrity findings cannot be baselined, overridden or allowed for an agent | `test_hook_integrity.py::test_the_findings_are_never_baselined_overridden_or_allowed_for_an_agent` |
| Python modules in the repository's root cannot shadow the standard library in a hook | `test_bytecode_cache.py::test_modules_in_the_repo_root_cannot_shadow_the_stdlib` |
| Bytecode planted next to the script is never run | `test_bytecode_cache.py::test_bytecode_planted_next_to_the_script_is_never_run` |

### The caches

| Claim | Test |
|---|---|
| An agent's run neither reads nor writes the result cache | `test_audit_cache.py::test_agent_run_reads_and_writes_nothing` |
| A forged cache entry cannot hide a provider key that is written out | `test_audit_cache.py::test_person_forged_entry_cannot_hide_provider_key` |
| An entry with a wrong signature is ignored | `test_audit_cache.py::test_wrong_mac_entry_ignored_one_v_note` |
| No line of your source is stored in the cache | `test_audit_cache.py::test_no_line_of_source_text_is_stored` |

### Registry lookups

| Claim | Test |
|---|---|
| A failed lookup is reported as unverified, never as "does not exist" (Rust) | `test_deps_crates.py::test_a_lookup_that_fails_is_unverified_and_never_does_not_exist` |
| The same for Java and Kotlin | `test_deps_maven.py::test_a_lookup_that_fails_is_unverified_and_never_does_not_exist` |
| A crate name that matches `[deps] private` is never looked up | `test_deps_crates.py::test_a_private_name_reaches_no_lookup_function` |
| The same for a Maven coordinate | `test_deps_maven.py::test_a_private_name_is_never_looked_up` |
| A name with characters no package can have is not sent | `test_deps_maven.py::test_a_coordinate_that_cannot_exist_is_never_sent` |
| TLS certificates are always verified | `test_network_local.py::test_no_urlopen_call_without_the_tls_context` |

### Hostile files

| Claim | Test |
|---|---|
| A `pom.xml` with a document type (external entities, entity expansion) is refused and the refusal is reported | `test_deps_maven.py::test_a_document_type_is_refused_and_said_so` |
| Gradle files are read as text, in linear time, and never run | `test_deps_maven.py::test_a_large_or_odd_gradle_file_is_read_in_linear_time` |
| A workflow file is read in linear time | `test_infra_rules.py::test_a_huge_or_odd_workflow_is_read_in_linear_time` |
| One very deep expression cannot hide a key elsewhere in the file | `test_encoded_keys.py::test_a_very_deep_expression_does_not_hide_a_key_found_elsewhere_in_the_file` |
| A huge or slow file does not carry an agent's change past the scan | `test_resource_limits.py::test_an_agent_adding_a_huge_or_slow_file_does_not_get_its_change_past_the_scan` |
| A check that crashes blocks the commit instead of passing it | `test_fail_safe.py::test_a_failing_checker_is_a_block_by_default` |
| The parsers survive garbage | `test_fuzz.py::test_the_lexer_never_crashes_or_hangs` |

### What is printed

| Claim | Test |
|---|---|
| A secret's value never reaches the text report | `test_output.py::test_secret_values_never_reach_the_text_report` |

## An agent is never treated more softly than a person

This is a security property, not a preference: a softer rule for agents would be the first thing an agent learns to use.

| Claim | Test |
|---|---|
| For every rule, an agent's result is at least as strict as a person's | `test_rule_maturity.py::test_an_agent_is_never_softer_than_a_person_for_any_rule` |
| The same in `aigate-lite ci` | `test_ci_command.py::test_an_agent_is_never_judged_softer_than_a_person_in_ci` |
| The same for a file that was not fully scanned | `test_resource_limits.py::test_an_agent_is_never_softer_than_a_person_for_any_reason` |

The evaluation counts every case where it does not hold (`agent-softer`), and fails when the count is not 0.

## Past security fixes

| Fixed in | What was possible before | Test |
|---|---|---|
| 0.2.0 | A cloned repository's `[[commands]]` ran without approval | `test_trust.py::test_repo_commands_do_not_run_until_trusted` |
| 0.2.0 | On Windows, a changed file named like `a&cmd&.py` could run a command through `{files}` | `test_trust.py::test_files_cannot_inject_shell_syntax` |
| 0.2.1 | A spelling such as `AIGATE_PROVENANCE=Agent` was not seen as an agent by the hook | `test_bytecode_cache.py::test_provenance_spelling_variants_still_count_as_an_agent` |
| 0.6.1 | An agent could widen its own task scope | `test_agent_self_loosening.py::test_an_agent_cannot_set_a_scope` |
| 0.6.1 | An agent could uninstall the hooks | `test_agent_self_loosening.py::test_an_agent_cannot_uninstall_the_hooks` |
| 0.8.0 | An agent's run read the result cache, where a forged entry could say "clean" | `test_audit_cache.py::test_provenance_is_part_of_the_key_and_an_agent_uses_nothing` |
