package ring

type Ring struct {
	buf  []int
	next int
	size int
}

func New(n int) *Ring { return &Ring{buf: make([]int, n)} }

func (r *Ring) Push(v int) {
	r.buf[r.next] = v
	r.next = (r.next + 1) % len(r.buf)
	if r.size < len(r.buf) {
		r.size++
	}
}

func (r *Ring) Len() int { return r.size }
