package store

import (
	"database/sql"
	"fmt"
)

func table(n int) string { return fmt.Sprintf("part_%d", n) }

func Find(db *sql.DB, name string) (*sql.Rows, error) {
	q := fmt.Sprintf("SELECT id FROM users WHERE name = '%s'", name)
	return db.Query(q)
}
