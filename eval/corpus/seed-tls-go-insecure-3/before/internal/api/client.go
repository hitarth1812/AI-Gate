package api

import "net/http"

// New returns a client.
func New() *http.Client { return &http.Client{} }
