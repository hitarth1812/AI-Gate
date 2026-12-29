package a

import (
	"crypto/sha1"
)

func accept(key string) []byte {
	h := sha1.New()
	h.Write([]byte(key))
	return h.Sum(nil)
}
