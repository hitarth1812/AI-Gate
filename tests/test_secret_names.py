"""secrets.generic: a credential-named variable whose value is a name, a selector, a reference or a kind of token is information for a
person; an AI agent keeps the finding. A random-looking value counts for both, whatever the variable is called."""
import pytest

from test_review_api import AGENT, base, change

RANDOM = "Zx9" + "kQ2rT7mWp4Lb"


def checked(repo, env=None):
    """The findings of a check; a check that failed is an error here, not "nothing found"."""
    found = repo.check("--offline", env=env)["findings"]
    assert not [f for f in found if f["rule"] == "gate.error"], found
    return found


def fired(repo, path, text):
    base(repo, {"README.md": "x\n"})
    change(repo, {path: text})
    return tuple([f["action"] for f in checked(repo, env) if f["rule"] == "secrets.generic" and f["action"] != "pass"]
                 for env in (None, AGENT))


NAMES = {
    "scoped-package": ("a.ts", "const ACCESS_TOKEN_KEY = '@acme/accessToken';\n"),
    "selector": ("a.ts", "const passwordSelector = '#login-password-field';\n"),
    "css": ("a.ts", "export const tokens = { tokenRadius: 'var(--radius-md)' };\n"),
    "translation-key": ("a.ts", "const labels = { forgotPassword: 'auth.forgot-password.title' };\n"),
    "kind-of-token": ("a.ts", "const t = { token: 'LeftParenthesis' };\n"),
    "secret-name": ("a.ts", "const secretName = 'prod/payments/stripe';\n"),
    "template": ("a.py", "token = f'{prefix}-{user.id}'\n"),
    "hasher": ("a.py", "password_hasher = 'argon2id$v=19$m=65536'\n"),
    "html-template": ("a.py", "password_reset_template = 'accounts/password_reset.html'\n"),
    "tokenizer": ("a.py", "TOKENIZER = 'cl100k_base'\n"),
    "special-token": ("a.py", "eos_token = '[SEPARATOR]'\n"),
    "sops": ("a.yml", "password: ENC[AES256_GCM,data:Tr7o1kqf,iv:abc=,tag:def=]\n"),
    "one-password": ("a.yml", "token: op://Private/github/token\n"),
    "policy": ("a.json", '{"passwordPolicy": "min8-upper-digit"}\n'),
    "header": ("a.go", 'package a\n\nconst tokenHeader = "X-Auth-Token"\n'),
    "key-file": ("a.py", "PRIVATE_KEY = 'certs/server-key.pem'\n"),
    "checksum": ("a.py", "PASSWORD_LIST_SHA256 = '" + "9f86d081884c7d65" * 4 + "'\n"),
    "build-filter": ("a.properties", "spring.datasource.password=@db.password@\n"),
}


@pytest.mark.parametrize("name", sorted(NAMES))
def test_a_value_that_is_no_credential_is_information_for_a_person_only(repo, name):
    path, text = NAMES[name]
    assert fired(repo, "src/" + path, text) == ([], ["fix"])


@pytest.mark.parametrize("line", [f"passwordInput = '{RANDOM}'", f"tokenStore = '{RANDOM}'", f"password = '{RANDOM}'", f"api_token = '{RANDOM.lower()}'",
                                  "password = 'correct/horse/battery'", "db_password = 'LeftParenthesis'"])
def test_a_real_looking_value_counts_for_both(repo, line):
    assert fired(repo, "src/a.py", line + "\n") == (["fix"], ["fix"])
