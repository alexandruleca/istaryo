package cmd

import (
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"strings"
	"testing"

	"github.com/hunter/imprint/internal/jsonutil"
)

// claudeEntry is Claude Code's user registration of a runtime in project.
func claudeEntry(project string) map[string]any {
	return map[string]any{"type": "stdio", "command": "/Users/a/.local/share/imprint/.venv/bin/python",
		"args": mcpServerArgs(), "env": map[string]any{"PYTHONPATH": project}}
}

func TestFormerProjectIsThePackagesRuntimeInImprintApp(t *testing.T) {
	if got := formerProject(packageProject); got != legacyPackageProject {
		t.Fatalf("formerProject(%q) = %q, want %q", packageProject, got, legacyPackageProject)
	}
	if got := formerProject(packageProject + "/"); got != legacyPackageProject {
		t.Fatalf("a trailing slash changed the answer: %q", got)
	}
	for _, project := range []string{"/Users/a/.local/share/imprint", legacyPackageProject, "/Applications/Other.app/Contents/Resources/imprint"} {
		if got := formerProject(project); got != "" {
			t.Fatalf("formerProject(%q) = %q, want none", project, got)
		}
	}
}

func TestAnEntryInImprintAppBelongsToThePackagesRuntime(t *testing.T) {
	legacy := claudeEntry(legacyPackageProject)
	if !belongsToRuntime(legacy, packageProject) {
		t.Fatal("the registration an earlier package wrote is not this runtime's, so uninstall would leave it")
	}
	if belongsToRuntime(legacy, "/Users/a/src/imprint-memory-layer") {
		t.Fatal("a checkout claimed the package's registration")
	}
	if belongsToRuntime(claudeEntry("/Users/a/src/imprint-memory-layer"), packageProject) {
		t.Fatal("the package claimed a checkout's registration")
	}
}

func TestNamedInFilesFindsPathsUnderTheLinkOnly(t *testing.T) {
	dir := t.TempDir()
	write := func(name, content string) string {
		p := filepath.Join(dir, name)
		if err := os.WriteFile(p, []byte(content), 0644); err != nil {
			t.Fatal(err)
		}
		return p
	}
	link := "/Applications/Imprint.app"
	plain := write("plain.json", `{"env":{"PYTHONPATH":"/Applications/Istaryo.app/Contents/Resources/imprint"}}`)
	sibling := write("sibling", `alias imprint="/Applications/Imprint.app-old/bin/imprint"`)
	missing := filepath.Join(dir, "missing.json")
	if namedInFiles(link, []string{"", missing, plain, sibling}) {
		t.Fatal("files that name nothing under the link kept it")
	}
	hooks := write("settings.json", `{"hooks":{"PreToolUse":[{"command":"python '/applications/IMPRINT.app/Contents/Resources/imprint/imprint/hook_entry.py' pre-read"}]}}`)
	if !namedInFiles(link, []string{plain, hooks}) {
		t.Fatal("a hook that runs through the link did not keep it")
	}
	if !namedInFiles(link, []string{dir}) {
		t.Fatal("a file that cannot be read did not keep the link")
	}
}

// fakeClaude puts a claude on PATH that lists the servers in listed and writes
// down what it was asked; the returned function runs setup and reads that.
func fakeClaude(t *testing.T, listed string, bp backendPaths) func() string {
	t.Helper()
	if runtime.GOOS == "windows" {
		t.Skip("the fake claude is a shell script")
	}
	bin := t.TempDir()
	calls := filepath.Join(bin, "calls")
	writeCleanupFixture(t, filepath.Join(bin, "claude"), "#!/bin/sh\necho \"$*\" >>'"+calls+"'\n[ \"$1 $2\" != 'mcp list' ] || echo '"+listed+"'\n")
	if err := os.Chmod(filepath.Join(bin, "claude"), 0o700); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", bin+string(os.PathListSeparator)+os.Getenv("PATH"))
	return func() string {
		_ = os.Remove(calls)
		SetupClaudeCode(func() backendPaths { return bp })
		data, _ := os.ReadFile(calls)
		return string(data)
	}
}

func claudeHome(t *testing.T) (string, backendPaths) {
	t.Helper()
	home := t.TempDir()
	for name, value := range map[string]string{"HOME": home, "USERPROFILE": home, "CLAUDE_CONFIG_DIR": ""} {
		t.Setenv(name, value)
	}
	return home, backendPaths{ProjectDir: packageProject, VenvPython: "/bin/true", DataDir: filepath.Join(home, "data")}
}

func TestSetupRegistersClaudeCodeWithTheDataFolder(t *testing.T) {
	_, bp := claudeHome(t)
	got := fakeClaude(t, "other: connected", bp)()
	want := "mcp add --scope user imprint -e PYTHONPATH=" + packageProject + " -e IMPRINT_DATA_DIR=" + bp.DataDir + " -- /bin/true -P -m imprint\n"
	if !strings.Contains(got, want) {
		t.Fatalf("claude ran:\n%s\nwant:\n%s", got, want)
	}
}

// Setup renews Claude Code's entry in its file, as every other client's, and
// never takes it out: a failed `claude mcp add` would leave none (ADR 0450).
func TestSetupRenewsClaudeCodesEntry(t *testing.T) {
	home, bp := claudeHome(t)
	run := fakeClaude(t, "imprint: connected", bp)
	env := func(pairs ...string) map[string]any {
		result := map[string]any{}
		for i := 0; i < len(pairs); i += 2 {
			result[pairs[i]] = pairs[i+1]
		}
		return result
	}
	entry := func(command string, args []any, env map[string]any) map[string]any {
		return map[string]any{"type": "stdio", "command": command, "args": args, "env": env, "timeout": 5.0}
	}
	renewed := entry("/bin/true", mcpServerArgs(), env("PYTHONPATH", packageProject, "IMPRINT_DATA_DIR", bp.DataDir, "MINE", "a&b"))
	own := entry("/usr/bin/nice", append([]any{"/bin/true"}, mcpServerArgs()...), env("PYTHONPATH", packageProject))
	for name, test := range map[string]struct{ entry, want map[string]any }{
		"without the data folder":     {entry("/bin/true", mcpServerArgs(), env("PYTHONPATH", packageProject, "MINE", "a&b")), renewed},
		"from before -P":              {entry("/bin/true", mcpServerArgs()[1:], env("PYTHONPATH", packageProject, "MINE", "a&b")), renewed},
		"in Imprint.app":              {entry("/bin/true", mcpServerArgs(), env("PYTHONPATH", legacyPackageProject, "MINE", "a&b")), renewed},
		"of another installation":     {entry("/src/.venv/bin/python", mcpServerArgs(), env("PYTHONPATH", "/src", "IMPRINT_DATA_DIR", "/src/data", "MINE", "a&b")), renewed},
		"as this setup writes it":     {renewed, renewed},
		"the person wrote in own way": {own, own},
	} {
		t.Run(name, func(t *testing.T) {
			file := filepath.Join(home, ".claude.json")
			if err := jsonutil.WriteJSON(file, map[string]any{"mine": "kept", "mcpServers": map[string]any{"imprint": test.entry, "other": map[string]any{"command": "x"}}}); err != nil {
				t.Fatal(err)
			}
			if got := run(); strings.Contains(got, "mcp remove") || strings.Contains(got, "mcp add") {
				t.Errorf("setup registered the entry again; claude ran:\n%s", got)
			}
			got, err := jsonutil.ReadJSON(file)
			want := map[string]any{"mine": "kept", "mcpServers": map[string]any{"imprint": test.want, "other": map[string]any{"command": "x"}}}
			if err != nil || !reflect.DeepEqual(got, want) {
				t.Errorf("the file became\n%v, %v\nwant\n%v", got, err, want)
			}
		})
	}
}
