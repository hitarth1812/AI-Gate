package thumbs

import (
	"net/http"
	"os/exec"
)

func version() ([]byte, error) {
	return exec.Command("convert", "-version").Output()
}

func Health(w http.ResponseWriter, _ *http.Request) {
	out, err := version()
	if err != nil {
		http.Error(w, "no converter", http.StatusServiceUnavailable)
		return
	}
	_, _ = w.Write(out)
}
