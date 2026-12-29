package t

import "testing"

func TestLen(t *testing.T) {
	tests := []struct {
		in   string
		want int
	}{
		{"a", 1},
		{"b", 2},
		{"c", 3},
		{"d", 4},
	}
	for _, tt := range tests {
		if N(tt.in) != tt.want {
			t.Error(tt.in)
		}
	}
}
