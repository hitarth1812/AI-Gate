package calc

import "testing"

func TestAddSmall(t *testing.T) {
	if Add(1, 2) != 3 {
		t.Fatal("small")
	}
}

func TestAddZero(t *testing.T) {
	if Add(0, 0) != 0 {
		t.Fatal("zero")
	}
}
