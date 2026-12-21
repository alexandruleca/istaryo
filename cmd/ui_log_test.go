package cmd

import (
	"errors"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

// numberedLog writes count lines of ten bytes each: "line 0000\n", "line 0001\n", ...
func numberedLog(t *testing.T, path string, count int) string {
	t.Helper()
	var b strings.Builder
	for i := 0; i < count; i++ {
		fmt.Fprintf(&b, "line %04d\n", i)
	}
	if err := os.WriteFile(path, []byte(b.String()), 0o644); err != nil {
		t.Fatal(err)
	}
	return b.String()
}

func readLog(t *testing.T, path string) string {
	t.Helper()
	b, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}

// smallUILog makes uiStartLog trim a log past 100 bytes to its last 35.
func smallUILog(t *testing.T) {
	limit, keep := uiLogLimit, uiLogKeep
	uiLogLimit, uiLogKeep = 100, 35
	t.Cleanup(func() { uiLogLimit, uiLogKeep = limit, keep })
}

func failingReplace(t *testing.T) {
	t.Cleanup(func() { replaceFile = os.Rename })
	replaceFile = func(string, string) error { return errors.New("the log is held open") }
}

func leftovers(t *testing.T, dir string) []string {
	t.Helper()
	parts, err := filepath.Glob(filepath.Join(dir, "*.part"))
	if err != nil {
		t.Fatal(err)
	}
	return parts
}

func TestTrimLogKeepsTheNewestWholeLinesOfALogOverTheLimit(t *testing.T) {
	path := filepath.Join(t.TempDir(), "imprint_ui.log")
	numberedLog(t, path, 20) // 200 bytes
	// The last 35 bytes start inside line 16, so lines 17 to 19 stay.
	if err := trimLog(path, 100, 35); err != nil {
		t.Fatal(err)
	}
	if got, want := readLog(t, path), "line 0017\nline 0018\nline 0019\n"; got != want {
		t.Fatalf("trimmed log = %q, want %q", got, want)
	}

	// Kept bytes that start exactly at a line keep that line.
	numberedLog(t, path, 20)
	if err := trimLog(path, 100, 30); err != nil {
		t.Fatal(err)
	}
	if got, want := readLog(t, path), "line 0017\nline 0018\nline 0019\n"; got != want {
		t.Fatalf("trimmed log = %q, want %q", got, want)
	}
	if parts := leftovers(t, filepath.Dir(path)); len(parts) != 0 {
		t.Fatalf("staged copies left behind: %v", parts)
	}
}

func TestTrimLogLeavesALogUnderTheLimitAndAMissingOne(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "imprint_ui.log")
	whole := numberedLog(t, path, 10) // 100 bytes, at the limit
	if err := trimLog(path, 100, 35); err != nil {
		t.Fatal(err)
	}
	if got := readLog(t, path); got != whole {
		t.Fatalf("a log at the limit changed: %q", got)
	}

	missing := filepath.Join(dir, "missing.log")
	if err := trimLog(missing, 100, 35); err != nil {
		t.Fatalf("a missing log: %v", err)
	}
	if _, err := os.Stat(missing); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("a missing log was created: %v", err)
	}
}

func TestTrimLogThatCannotReplaceTheLogLeavesItWhole(t *testing.T) {
	failingReplace(t)
	path := filepath.Join(t.TempDir(), "imprint_ui.log")
	whole := numberedLog(t, path, 20)
	if err := trimLog(path, 100, 35); err == nil {
		t.Fatal("a trim whose rename failed reported success")
	}
	if got := readLog(t, path); got != whole {
		t.Fatalf("a failed trim changed the log: %q", got)
	}
	if parts := leftovers(t, filepath.Dir(path)); len(parts) != 0 {
		t.Fatalf("staged copies left behind: %v", parts)
	}
}

func TestTrimLogLeavesALogHeldOpenOnWindowsWhole(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("only Windows refuses to rename over a file another handle holds open")
	}
	path := filepath.Join(t.TempDir(), "imprint_ui.log")
	whole := numberedLog(t, path, 20)
	held, err := os.Open(path) // Go opens without FILE_SHARE_DELETE
	if err != nil {
		t.Fatal(err)
	}
	defer held.Close()
	if err := trimLog(path, 100, 35); err == nil {
		t.Fatal("renamed over a log held open")
	}
	if got := readLog(t, path); got != whole {
		t.Fatalf("a failed trim changed the log: %q", got)
	}
}

func TestUIStartTrimsTheLogBeforeANewServerOnly(t *testing.T) {
	smallUILog(t)

	t.Run("over the limit", func(t *testing.T) {
		dataDir := t.TempDir()
		numberedLog(t, uiLogFile(dataDir), 20)
		running, logFH, err := uiStartLog(dataDir)
		if err != nil || running != nil {
			t.Fatalf("no server runs: got %v, %v", running, err)
		}
		fmt.Fprint(logFH, "new server\n")
		_ = logFH.Close()
		if got, want := readLog(t, uiLogFile(dataDir)), "line 0017\nline 0018\nline 0019\nnew server\n"; got != want {
			t.Fatalf("log = %q, want %q", got, want)
		}
	})

	t.Run("under the limit", func(t *testing.T) {
		dataDir := t.TempDir()
		whole := numberedLog(t, uiLogFile(dataDir), 5)
		_, logFH, err := uiStartLog(dataDir)
		if err != nil {
			t.Fatal(err)
		}
		fmt.Fprint(logFH, "new server\n")
		_ = logFH.Close()
		if got := readLog(t, uiLogFile(dataDir)); got != whole+"new server\n" {
			t.Fatalf("log = %q", got)
		}
	})

	t.Run("missing", func(t *testing.T) {
		dataDir := filepath.Join(t.TempDir(), "data")
		_, logFH, err := uiStartLog(dataDir)
		if err != nil {
			t.Fatal(err)
		}
		fmt.Fprint(logFH, "new server\n")
		_ = logFH.Close()
		if got := readLog(t, uiLogFile(dataDir)); got != "new server\n" {
			t.Fatalf("log = %q", got)
		}
	})

	t.Run("a healthy server keeps writing to the whole log", func(t *testing.T) {
		dataDir := registeredServer(t, func(w http.ResponseWriter, r *http.Request) {})
		whole := numberedLog(t, uiLogFile(dataDir), 20)
		running, logFH, err := uiStartLog(dataDir)
		if err != nil {
			t.Fatal(err)
		}
		if running == nil || running.PID != os.Getpid() || logFH != nil {
			t.Fatalf("want the registered server and no log, got %v, %v", running, logFH)
		}
		if got := readLog(t, uiLogFile(dataDir)); got != whole {
			t.Fatalf("the running server's log changed: %q", got)
		}
	})

	t.Run("a trim that fails still starts the server", func(t *testing.T) {
		failingReplace(t)
		dataDir := t.TempDir()
		whole := numberedLog(t, uiLogFile(dataDir), 20)
		running, logFH, err := uiStartLog(dataDir)
		if err != nil || running != nil || logFH == nil {
			t.Fatalf("want an open log for a new server, got %v, %v, %v", running, logFH, err)
		}
		fmt.Fprint(logFH, "new server\n")
		_ = logFH.Close()
		if got := readLog(t, uiLogFile(dataDir)); got != whole+"new server\n" {
			t.Fatalf("log = %q", got)
		}
	})
}
