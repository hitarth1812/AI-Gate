package store

import (
	"database/sql"
	"fmt"
)

func table(n int) string { return fmt.Sprintf("part_%d", n) }

func First(db *sql.DB, n int) (*sql.Rows, error) {
	q := fmt.Sprintf("SELECT id FROM users LIMIT %d", n)
	return db.Query(q)
}
