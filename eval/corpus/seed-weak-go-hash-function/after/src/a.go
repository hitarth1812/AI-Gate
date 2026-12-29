package a

import (
	"crypto/md5"
)

func HashPassword(p string) [16]byte {
	return md5.Sum([]byte(p))
}
