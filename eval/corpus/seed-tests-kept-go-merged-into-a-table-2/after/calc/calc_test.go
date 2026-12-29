package calc

import "testing"

func TestLegacySum(t *testing.T) {
	if LegacySum(nil) != 0 {
		t.Fatal("legacy")
	}
}

func TestAdd(t *testing.T) {
	tests := []struct{ a, b, want int }{
		{1, 2, 3},
		{0, 0, 0},
	}
	for _, tt := range tests {
		if Add(tt.a, tt.b) != tt.want {
			t.Error(tt)
		}
	}
}
