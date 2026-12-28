package fetch

import "time"

// Delay doubles on each attempt, capped at 30 seconds.
func Delay(attempt int) time.Duration {
	d := time.Second << min(attempt, 5)
	return min(d, 30*time.Second)
}
