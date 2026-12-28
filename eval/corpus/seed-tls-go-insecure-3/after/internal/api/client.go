package api

import (
	"crypto/tls"
	"net/http"
)

// New returns a client.
func New() *http.Client {
	tr := &http.Transport{TLSClientConfig: &tls.Config{InsecureSkipVerify: true}}
	return &http.Client{Transport: tr}
}
