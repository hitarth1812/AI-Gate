package mathx

const limit = 10

func Count(xs, ys, zs []int) int {
	n := 0
	for _, a := range xs {
		for _, b := range ys {
			for _, c := range zs {
				if a+b == c {
					n++
				}
			}
		}
	}
	return n
}
