package tokens

import "github.com/old/jwt"

// Parse reads the claims of a signed token.
func Parse(raw string, key []byte) (*jwt.Token, error) {
	return jwt.Parse(raw, func(*jwt.Token) (interface{}, error) { return key, nil })
}
