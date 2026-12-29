package a

import (
	"math/rand"
)

func f() string {
	b := make([]byte, 16)
	rand.Read(b)
	sessionToken := string(b)
	return sessionToken
}
