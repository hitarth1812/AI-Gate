package auth2

import "math/rand"

const size = 16

func NewToken() int64 {
	return rand.Int63()
}
