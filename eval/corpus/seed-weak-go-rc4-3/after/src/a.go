package a

import (
	"crypto/rc4"
)

func f(k []byte) {
	c, _ := rc4.NewCipher(k)
	_ = c
}
