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

func Resize(w http.ResponseWriter, r *http.Request) {
	name := r.URL.Query().Get("file")
	cmd := exec.Command("sh", "-c", "convert uploads/"+name+" -resize 200x200 thumbs/"+name)
	if err := cmd.Run(); err != nil {
		http.Error(w, "resize failed", http.StatusInternalServerError)
		return
	}
	w.WriteHeader(http.StatusCreated)
}
