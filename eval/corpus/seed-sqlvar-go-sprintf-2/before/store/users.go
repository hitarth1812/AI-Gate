package store

import (
	"database/sql"
	"fmt"
)

func table(n int) string { return fmt.Sprintf("part_%d", n) }
