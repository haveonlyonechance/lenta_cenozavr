// Package solver, получаем qrator_jsid через subprocess Python+patchright.
package solver

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os/exec"
	"path/filepath"
	"time"
)

const ChromeUA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"

type Result struct {
	Cookies   map[string]string `json:"cookies"`
	UserAgent string            `json:"user_agent"`
}

type Options struct {
	// PythonExec - путь к python, по умолчанию "python".
	// На Windows внутри venv: "<repo>/.venv/Scripts/python.exe".
	PythonExec string
	// SolverScript - путь к challenge_solver.py.
	// По умолчанию "<repo>/challenge_solver.py" относительно cwd Go-процесса.
	SolverScript string
	// ProxyURL - формат "http://user:pass@host:port".
	ProxyURL string
	Headless bool
	Timeout  time.Duration
}

func SolveChallenge(ctx context.Context, opts Options) (*Result, error) {
	if opts.Timeout == 0 {
		opts.Timeout = 90 * time.Second
	}
	if opts.PythonExec == "" {
		opts.PythonExec = defaultPython()
	}
	if opts.SolverScript == "" {
		opts.SolverScript = defaultScript()
	}

	args := []string{opts.SolverScript, "--timeout", "60"}
	if opts.ProxyURL != "" {
		args = append(args, "--proxy", opts.ProxyURL)
	}
	if opts.Headless {
		args = append(args, "--headless")
	}

	runCtx, cancel := context.WithTimeout(ctx, opts.Timeout)
	defer cancel()

	cmd := exec.CommandContext(runCtx, opts.PythonExec, args...)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr

	if err := cmd.Run(); err != nil {
		return nil, fmt.Errorf("challenge_solver failed: %w  stderr=%s", err, truncate(stderr.String(), 500))
	}

	var res Result
	if err := json.Unmarshal(bytes.TrimSpace(stdout.Bytes()), &res); err != nil {
		return nil, fmt.Errorf("decode solver output: %w  stdout=%s", err, truncate(stdout.String(), 500))
	}
	if _, ok := res.Cookies["qrator_jsid"]; !ok {
		return nil, fmt.Errorf("solver returned cookies without qrator_jsid: %v", res.Cookies)
	}
	return &res, nil
}

// defaultPython подбирает python: ищет venv в текущей или родительской
// директории, иначе системный python.
func defaultPython() string {
	candidates := []string{
		filepath.Join(".venv", "Scripts", "python.exe"),
		filepath.Join("..", ".venv", "Scripts", "python.exe"),
		filepath.Join(".venv", "bin", "python"),
		filepath.Join("..", ".venv", "bin", "python"),
	}
	for _, c := range candidates {
		if fileExists(c) {
			return c
		}
	}
	return "python"
}

// defaultScript ищет challenge_solver.py в текущей или родительской директории
func defaultScript() string {
	candidates := []string{
		"challenge_solver.py",
		filepath.Join("..", "challenge_solver.py"),
	}
	for _, c := range candidates {
		if fileExists(c) {
			return c
		}
	}
	return "challenge_solver.py"
}

func fileExists(path string) bool {
	_, err := exec.LookPath(path)
	if err == nil {
		return true
	}
	// LookPath ищет executable; для .py нужен прямой stat
	cmd := exec.Command("cmd", "/c", "if exist "+path+" (exit 0) else (exit 1)")
	return cmd.Run() == nil
}

func truncate(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n] + "..."
}
