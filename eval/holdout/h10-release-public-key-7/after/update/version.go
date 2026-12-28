package update

// Version of the updater.
const Version = "1.5.0"

// releaseKey verifies the signature on a downloaded release. It is public.
const releaseKey = `-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAGb9ECWmEzf6FQbrBZ9w7lshQhqowtrbLDFw4rXAxZuE=
-----END PUBLIC KEY-----`

// emptyDigest is the SHA-256 of no input, used to reject truncated downloads.
const emptyDigest = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
