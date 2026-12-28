package ring

import "testing"

func TestPushWraps(t *testing.T) {
	r := New(2)
	r.Push(1)
	r.Push(2)
	r.Push(3)
	if r.Len() != 2 {
		t.Fatalf("len = %d, want 2", r.Len())
	}
	if r.buf[0] != 3 {
		t.Errorf("buf[0] = %d, want 3", r.buf[0])
	}
	if r.buf[1] != 2 {
		t.Errorf("buf[1] = %d, want 2", r.buf[1])
	}
}
