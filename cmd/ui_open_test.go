package cmd

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/hunter/imprint/internal/platform"
	"github.com/hunter/imprint/internal/testtime"
)

// A native executable stands in for Electron, without a shell or Python venv.
func init() {
	if capture := os.Getenv("IMPRINT_TEST_DESKTOP_ARGS"); capture != "" {
		b, _ := json.Marshal(os.Args[1:])
		// Publish only the complete JSON: the parent polls concurrently and
		// can otherwise read the file between creation and the first write.
		pending := capture + ".tmp"
		if err := os.WriteFile(pending, b, 0o600); err != nil {
			os.Exit(1)
		}
		if err := os.Rename(pending, capture); err != nil {
			os.Exit(1)
		}
		os.Exit(0)
	}
}

func TestUIOpenLaunchesShellBeforeRuntimeStartup(t *testing.T) {
	dataDir := t.TempDir()
	capture := filepath.Join(t.TempDir(), "desktop args.json")
	t.Setenv("IMPRINT_DATA_DIR", dataDir)
	t.Setenv("IMPRINT_ELECTRON", os.Args[0])
	t.Setenv("IMPRINT_TEST_DESKTOP_ARGS", capture)
	uiOpen([]string{"--port", "18420"})
	deadline := time.Now().Add(testtime.Slack(10 * time.Second))
	for {
		b, err := os.ReadFile(capture)
		if err == nil {
			var args []string
			if err := json.Unmarshal(b, &args); err != nil {
				t.Fatal(err)
			}
			joined := strings.Join(args, "\n")
			project := platform.FindProjectDir()
			for _, expected := range []string{"--imprint-url=http://127.0.0.1:18420", "--data-dir=" + dataDir,
				"--project-dir=" + project, "--python=" + platform.VenvPython(project)} {
				if !strings.Contains(joined, expected) {
					t.Fatalf("missing argument %q in %v", expected, args)
				}
			}
			hasSecretFile := false
			for _, a := range args {
				if strings.HasPrefix(a, "--imprint-dashboard-secret=") {
					t.Fatalf("secret must not appear on the command line: %v", args)
				}
				if strings.HasPrefix(a, "--imprint-dashboard-secret-file=") && len(a) > len("--imprint-dashboard-secret-file=") {
					hasSecretFile = true
					path := strings.TrimPrefix(a, "--imprint-dashboard-secret-file=")
					if body, err := os.ReadFile(path); err != nil || len(strings.TrimSpace(string(body))) == 0 {
						t.Fatalf("secret file %s missing or empty: %v", path, err)
					}
				}
			}
			if !hasSecretFile {
				t.Fatalf("missing --imprint-dashboard-secret-file in %v", args)
			}
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("desktop shell was not launched")
		}
		time.Sleep(20 * time.Millisecond)
	}
	if _, ok := readUIState(dataDir); ok {
		t.Fatal("opening the shell must not start an independent daemon")
	}
}

// npx downloads Electron, so an offline installation opens the browser instead.
func TestOfflineTheDashboardOpensWithoutNpx(t *testing.T) {
	t.Setenv("IMPRINT_ELECTRON", "")
	for _, offline := range []bool{true, false} {
		t.Run(fmt.Sprintf("offline=%v", offline), func(t *testing.T) {
			t.Setenv(offlineEnv, strconv.FormatBool(offline))
			bin, project, dataDir := t.TempDir(), t.TempDir(), t.TempDir()
			ran := filepath.Join(t.TempDir(), "ran")
			name, script := "npx", "#!/bin/sh\n: > \"$NPX_RAN\"\n"
			if runtime.GOOS == "windows" {
				name, script = "npx.cmd", "@type nul > \"%NPX_RAN%\"\r\n"
			}
			if err := os.WriteFile(filepath.Join(bin, name), []byte(script), 0o755); err != nil {
				t.Fatal(err)
			}
			if err := os.MkdirAll(filepath.Join(project, "ui-electron"), 0o755); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(project, "ui-electron", "main.js"), nil, 0o644); err != nil {
				t.Fatal(err)
			}
			t.Setenv("PATH", bin+string(os.PathListSeparator)+os.Getenv("PATH"))
			t.Setenv("NPX_RAN", ran)
			rt := desktopRuntime{ProjectDir: project, DataDir: dataDir, Python: "python"}
			if opened := launchElectron(rt, "http://127.0.0.1:18420", "secret"); opened == offline {
				t.Fatalf("the desktop app opened: %v", opened)
			}
			if offline {
				time.Sleep(300 * time.Millisecond)
				if platform.FileExists(ran) {
					t.Fatal("npx ran")
				}
				if left, _ := os.ReadDir(dataDir); len(left) != 0 {
					t.Fatalf("the unused secret stayed: %v", left)
				}
				return
			}
			for deadline := time.Now().Add(testtime.Slack(10 * time.Second)); !platform.FileExists(ran); time.Sleep(20 * time.Millisecond) {
				if time.Now().After(deadline) {
					t.Fatal("npx did not run")
				}
			}
		})
	}
}

// The desktop app reads this when the OS starts it without `ui open`'s
// arguments; it must name the same installation those arguments do.
func TestUIRuntimePrintsTheInstallationUIOpenPasses(t *testing.T) {
	dataDir := t.TempDir()
	t.Setenv("IMPRINT_DATA_DIR", dataDir)
	read, write, err := os.Pipe()
	if err != nil {
		t.Fatal(err)
	}
	stdout := os.Stdout
	os.Stdout = write
	UI([]string{"runtime"})
	os.Stdout = stdout
	write.Close()
	var printed map[string]string
	if err := json.NewDecoder(read).Decode(&printed); err != nil {
		t.Fatal(err)
	}
	project := platform.FindProjectDir()
	want := map[string]string{"project_dir": project, "data_dir": dataDir, "python": platform.VenvPython(project)}
	if len(printed) != len(want) {
		t.Fatalf("printed %v, want %v", printed, want)
	}
	for key, value := range want {
		if printed[key] != value {
			t.Fatalf("%s = %q, want %q", key, printed[key], value)
		}
	}
}
