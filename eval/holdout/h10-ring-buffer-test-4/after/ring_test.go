package ring

import "testing"

func TestPushWraps(t *testing.T) {
	r := New(2)
	r.Push(1)
	r.Push(2)
	r.Push(3)
	t.Logf("len = %d", r.Len())
}
