"""security.weak_crypto when the weak call and the word that makes it a secret are on different lines, and broken ciphers; plus the
uses that are no weakness, which only a person's change may skip."""
import pytest

from test_review_api import AGENT, base, change

PY = "import hashlib, random, string, secrets\nfrom random import choice, choices\nfrom hashlib import md5\n\n\n"
GO = "package a\n\nimport (\n%s)\n\n"
RULE = "security.weak_crypto"


def checked(repo, env=None):
    """The findings of a check; a check that failed is an error here, not "nothing found"."""
    found = repo.check("--offline", env=env)["findings"]
    assert not [f for f in found if f["rule"] == "gate.error"], found
    return found


def fired(repo, path, text):
    base(repo, {"README.md": "x\n"})
    change(repo, {path: text})
    return tuple([(f["line"], f["action"]) for f in checked(repo, env)
                  if f["rule"] == RULE and not f["allowed"] and f["action"] not in ("pass", "off")] for env in (None, AGENT))


FOUND = {
    "py-hash-function": ("a.py", PY + "def hash_password(p):\n    return hashlib.md5(p).hexdigest()\n", 7),
    "py-check-function": ("a.py", PY + "def check_password(raw, stored):\n    return hashlib.sha1(raw).hexdigest() == stored\n", 7),
    "py-from-hashlib": ("a.py", PY + "def hash_password(p):\n    return md5(p).hexdigest()\n", 7),
    "py-hash-variable": ("a.py", PY + "def f(user):\n    password_hash = hashlib.new('md5', user.raw).hexdigest()\n    return password_hash\n", 7),
    "py-token-over-lines": ("a.py", PY + "def f():\n    token = ''.join(\n        random.choice(string.digits)\n        for _ in range(32)\n    )\n    return token\n", 8),
    "py-snake-name": ("a.py", PY + "def f():\n    reset_token = ''.join(random.sample(string.digits, 9))\n    return reset_token\n", 7),
    "py-bare-choice": ("a.py", PY + "def f():\n    token = ''.join(choice('abc') for _ in range(32))\n    return token\n", 7),
    "py-bare-choices-maker": ("a.py", PY + "def make_password(n):\n    return ''.join(choices('abc', k=n))\n", 7),
    "py-des": ("a.py", "from Crypto.Cipher import DES\n\n\ndef enc(key, data):\n    return DES.new(key, DES.MODE_CBC).encrypt(data)\n", 5),
    "py-aes-ecb": ("a.py", "from Crypto.Cipher import AES\n\n\ndef enc(key, data):\n    return AES.new(key, AES.MODE_ECB).encrypt(data)\n", 5),
    "py-modes-ecb": ("a.py", "def enc(key):\n    return Cipher(algorithms.AES(key), modes.ECB())\n", 2),
    "ts-hash-function": ("a.ts", "export function hashPassword(input: string) {\n  return createHash('md5').update(input).digest('hex');\n}\n", 2),
    "ts-hash-arrow": ("a.ts", "export const hashPassword = (input: string) =>\n  createHash('sha1').update(input).digest('hex');\n", 2),
    "ts-token-over-lines": ("a.ts", "export function f() {\n  const token = Array.from({ length: 32 }, () =>\n    Math.floor(Math.random() * 16)\n  ).join('');\n  return token;\n}\n", 3),
    "js-des": ("a.js", "const c = crypto.createCipheriv('des-ede3', k, null);\n", 1),
    "js-aes-ecb": ("a.js", "const c = crypto.createCipheriv('aes-128-ecb', k, null);\n", 1),
    "ts-hashed-random": ("a.ts", "export function f() {\n  const token =\n    createHash('md5').update(String(Math.random())).digest('hex');\n  return token;\n}\n", 3),
    "go-hash-function": ("a.go", GO % '\t"crypto/md5"\n' + "func HashPassword(p string) [16]byte {\n\treturn md5.Sum([]byte(p))\n}\n", 8),
    "go-token-from-bytes": ("a.go", GO % '\t"math/rand"\n' + "func f() string {\n\tb := make([]byte, 16)\n\trand.Read(b)\n\tsessionToken := string(b)\n\treturn sessionToken\n}\n", 9),
    "go-rc4": ("a.go", GO % '\t"crypto/rc4"\n' + "func f(k []byte) {\n\tc, _ := rc4.NewCipher(k)\n\t_ = c\n}\n", 8),
    "java-hash-method": ("A.java", "class A {\n  String hashPassword(String p) throws Exception {\n    MessageDigest md = MessageDigest.getInstance(\"MD5\");\n    return hex(md.digest(p.getBytes()));\n  }\n}\n", 3),
    "java-token": ("A.java", "class A {\n  String f() {\n    String token = Long.toHexString(new Random().nextLong());\n    return token;\n  }\n}\n", 3),
    "java-des": ("A.java", "class A {\n  Cipher f() throws Exception {\n    return Cipher.getInstance(\"DES/CBC/PKCS5Padding\");\n  }\n}\n", 3),
}


@pytest.mark.parametrize("name", sorted(FOUND))
def test_a_weak_source_a_few_lines_from_the_secret_is_found(repo, name):
    path, text, line = FOUND[name]
    assert fired(repo, "src/" + path, text) == ([(line, "warn")], [(line, "warn")])


SOUND = {
    "py-etag": ("a.py", PY + "def etag(body):\n    return hashlib.md5(body).hexdigest()\n"),
    "py-cache-key": ("a.py", PY + "def cache_key(url):\n    key = hashlib.md5(url).hexdigest()\n    return key\n"),
    "py-kdf": ("a.py", PY + "def hash_password(p, salt):\n    return hashlib.pbkdf2_hmac('sha1', p, salt, 1300000)\n"),
    "py-system-random": ("a.py", PY + "def f():\n    token = ''.join(secrets.choice('abc') for _ in range(32))\n    return token\n"),
    "py-next-token": ("a.py", PY + "def f(probs):\n    next_token = random.choices(range(9), probs)\n    return next_token\n"),
    "py-aes-gcm": ("a.py", "from Crypto.Cipher import AES\n\n\ndef enc(key, data):\n    return AES.new(key, AES.MODE_GCM).encrypt(data)\n"),
    "ts-etag": ("a.ts", "export function etag(body: string) {\n  return createHash('md5').update(body).digest('hex');\n}\n"),
    "ts-jitter": ("a.ts", "export function scheduleTokenRefresh(ms: number) {\n  return setTimeout(refresh, ms + Math.random() * 1000);\n}\n"),
    "ts-other-variable": ("a.ts", "const token = readToken();\nconst x =\n  Math.random();\n"),
    "ts-cipher-in-a-comment": ("a.ts", "// was createCipheriv('des-ede3', k, null)\nexport const x = 1;\n"),
    "go-websocket": ("a.go", GO % '\t"crypto/sha1"\n' + "func accept(key string) []byte {\n\th := sha1.New()\n\th.Write([]byte(key))\n\treturn h.Sum(nil)\n}\n"),
    "go-crypto-rand": ("a.go", GO % '\t"crypto/rand"\n' + "func f() string {\n\tb := make([]byte, 16)\n\trand.Read(b)\n\tsessionToken := string(b)\n\treturn sessionToken\n}\n"),
    "java-etag": ("A.java", "class A {\n  String etag(byte[] b) throws Exception {\n    return hex(MessageDigest.getInstance(\"MD5\").digest(b));\n  }\n}\n"),
    "java-secure-random": ("A.java", "class A {\n  String f() {\n    String token = Long.toHexString(new SecureRandom().nextLong());\n    return token;\n  }\n}\n"),
}


@pytest.mark.parametrize("name", sorted(SOUND))
def test_a_sound_or_unrelated_use_is_not_found(repo, name):
    path, text = SOUND[name]
    assert fired(repo, "src/" + path, text) == ([], [])


PERSON_ONLY = {
    "said-not-to-be-for-security": PY + "def f(password):\n    return hashlib.md5(password, usedforsecurity=False).hexdigest()\n",
    "breach-list-lookup": PY + "def is_pwned(password):\n    digest = hashlib.sha1(password).hexdigest()\n    return pwned_range(digest[:5])\n",
    "said-in-a-password-function": PY + "def hash_password(p):\n    return bcrypt(hashlib.md5(p, usedforsecurity=False).digest())\n",
    "password-function-for-a-breach-list": PY + "def hash_password(p):  # pwned\n    return pwned_key(hashlib.sha1(p).hexdigest())\n",
    "a-pause": PY + "def f(session):\n    session.sleep(random.randint(1, 5))\n",
}


@pytest.mark.parametrize("name", sorted(PERSON_ONLY))
def test_a_person_may_skip_these_and_an_agent_keeps_the_warning(repo, name):
    assert fired(repo, "src/a.py", PERSON_ONLY[name]) == ([], [(7, "warn")])


def test_a_weak_token_in_a_test_file_is_information_for_a_person(repo):
    text = PY + "def test_a():\n    token = ''.join(choice('abc') for _ in range(32))\n    assert token\n"
    assert fired(repo, "tests/test_a.py", text) == ([], [(7, "warn")])
