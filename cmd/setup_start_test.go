package cmd

import (
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"runtime"
	"slices"
	"strings"
	"testing"

	"github.com/hunter/imprint/internal/runner"
)

const appPath = "/usr/bin:/bin:/usr/sbin:/sbin"

// codexProfile writes a disposable Codex profile and returns what setup makes of
// its entry, and the rest of the file.
func codexProfile(t *testing.T, config string) func() (entry, rest map[string]any) {
	t.Helper()
	home := t.TempDir()
	for name, value := range map[string]string{"HOME": home, "USERPROFILE": home, "CODEX_HOME": ""} {
		t.Setenv(name, value)
	}
	writeCleanupFixture(t, filepath.Join(home, ".codex", "config.toml"), config)
	return func() (map[string]any, map[string]any) {
		value, err := registeredEntry(codexRegistrations()[0])
		if err != nil {
			t.Fatal(err)
		}
		entry, _ := value.(map[string]any)
		other, err := registeredEntry(clientCleanup{registry: codexRegistrations()[0].registry, keys: []string{"kept"}, toml: true})
		if err != nil {
			t.Fatal(err)
		}
		rest, _ := other.(map[string]any)
		return entry, rest
	}
}

// printedBy is what do prints.
func printedBy(t *testing.T, do func()) string {
	t.Helper()
	file, err := os.CreateTemp(t.TempDir(), "out")
	if err != nil {
		t.Fatal(err)
	}
	defer file.Close()
	stdout := os.Stdout
	os.Stdout = file
	defer func() { os.Stdout = stdout }()
	do()
	return readFile(t, file.Name())
}

func packageBackend(t *testing.T) backendPaths {
	return backendPaths{ProjectDir: packageProject, VenvPython: "/venv/bin/python", DataDir: filepath.Join(t.TempDir(), "data")}
}

// The macOS package replaces the app's folder while an update from the dashboard
// stands in it. Python modules that look up the current folder then failed, and
// setup stopped before it renewed any client's entry (T-m0amc).
func TestSetupRenewsCodexFromAFolderAnUpdateReplaced(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("Windows keeps a folder that a program stands in")
	}
	read := codexProfile(t, `[kept.imprint]
mine = true

[mcp_servers.imprint]
command = "/venv/bin/python"
args = ["-m", "imprint"]
env_vars = ["IMPRINT_DISPATCH_DEADLINE", "IMPRINT_DISPATCH_RUN", "IMPRINT_WORKSPACE", "MINE"]
startup_timeout_sec = 40

[mcp_servers.imprint.env]
PYTHONPATH = "`+legacyPackageProject+`"
IMPRINT_DATA_DIR = "/old/data"
MINE = "a&b"
`)
	bp := packageBackend(t)
	for name, again := range map[string]bool{"removed": false, "replaced": true} {
		t.Run(name, func(t *testing.T) {
			folder := filepath.Join(t.TempDir(), "app")
			if err := os.Mkdir(folder, 0o755); err != nil {
				t.Fatal(err)
			}
			t.Chdir(folder)
			if err := os.Remove(folder); err != nil {
				t.Fatal(err)
			}
			if again {
				if err := os.Mkdir(folder, 0o755); err != nil {
					t.Fatal(err)
				}
			}
			connectClients("codex", func() backendPaths {
				if out, err := exec.Command("/bin/pwd").CombinedOutput(); err != nil {
					t.Errorf("a program setup starts has no current folder: %s", out)
				}
				return bp
			})
			entry, rest := read()
			want := map[string]any{
				"command": bp.VenvPython, "args": mcpServerArgs(), "startup_timeout_sec": int64(40),
				"env":      map[string]any{"PYTHONPATH": packageProject, "IMPRINT_DATA_DIR": bp.DataDir, "MINE": "a&b"},
				"env_vars": []any{"IMPRINT_DISPATCH_DEADLINE", "IMPRINT_DISPATCH_RUN", "IMPRINT_WORKSPACE", "MINE"},
			}
			if !reflect.DeepEqual(entry, want) || rest["mine"] != true {
				t.Errorf("the entry became\n%v\nwant\n%v\nthe rest %v", entry, want, rest)
			}
		})
	}
}

func TestSetupStaysInAFolderThatIsThere(t *testing.T) {
	folder := t.TempDir()
	t.Chdir(folder)
	settleStart()
	here, err := os.Stat(".")
	there, _ := os.Stat(folder)
	if err != nil || !os.SameFile(here, there) {
		t.Errorf("setup left %s: %v", folder, err)
	}
}

// Setup from the Mac app, at the first start and in an update, gets the short PATH
// macOS gives an app. It then passed over Claude Code as not installed.
func TestSetupFindsCommandsAMacAppsPathLeavesOut(t *testing.T) {
	if runtime.GOOS != "darwin" {
		t.Skip("macOS gives its apps a short PATH")
	}
	home := t.TempDir()
	t.Setenv("HOME", home)
	first := t.TempDir()
	for _, file := range []string{filepath.Join(first, "both"), filepath.Join(home, ".local", "bin", "both"), filepath.Join(home, ".local", "bin", "claude"),
		filepath.Join(home, ".nvm", "versions", "node", "v20.1.0", "bin", "grok"), filepath.Join(home, ".nvm", "versions", "node", "v22.2.0", "bin", "grok")} {
		writeCleanupFixture(t, file, "#!/bin/sh\n")
		if err := os.Chmod(file, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	t.Setenv("PATH", first+":"+appPath)
	settleStart()
	once := os.Getenv("PATH")
	for name, want := range map[string]string{"both": first, "claude": filepath.Join(home, ".local", "bin"), "grok": filepath.Join(home, ".nvm", "versions", "node", "v22.2.0", "bin")} {
		if got, _ := runner.Exists(name); got != filepath.Join(want, name) {
			t.Errorf("%s is found at %q, want it in %s", name, got, want)
		}
	}
	settleStart()
	if got := os.Getenv("PATH"); got != once || !strings.HasPrefix(got, first+":"+appPath) {
		t.Errorf("PATH went from %q to %q", once, got)
	}
}

// An entry the person wrote in another way stays, as Claude Code's does (ADR 0450).
func TestSetupLeavesACodexEntryThePersonWrote(t *testing.T) {
	read := codexProfile(t, "[mcp_servers.imprint]\ncommand = \"/usr/bin/nice\"\nargs = [\"/venv/bin/python\", \"-m\", \"imprint\"]\n")
	before, _ := read()
	said := printedBy(t, func() { connectClients("codex", func() backendPaths { return packageBackend(t) }) })
	if after, _ := read(); !reflect.DeepEqual(after, before) {
		t.Errorf("the entry became %v", after)
	}
	for _, want := range []string{"as you wrote it", "Put -P before -m", "IMPRINT_DATA_DIR"} {
		if !strings.Contains(said, want) {
			t.Errorf("setup does not say %q:\n%s", want, said)
		}
	}
	if !slices.Equal(before["args"].([]any), []any{"/venv/bin/python", "-m", "imprint"}) {
		t.Fatal(before)
	}
}
