package fetch

import "time"

func Delay(attempt int) time.Duration {
	return time.Second
}
