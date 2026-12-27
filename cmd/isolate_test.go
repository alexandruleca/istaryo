package cmd

import (
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

func readTestConfig(t *testing.T, data string) map[string]map[string]any {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join(data, "config.json"))
	if err != nil {
		t.Fatal(err)
	}
	var config map[string]map[string]any
	if err := json.Unmarshal(raw, &config); err != nil {
		t.Fatalf("%v in %s", err, raw)
	}
	return config
}

func TestIsolateBindsAFreshInstallation(t *testing.T) {
	_, _, work := scopeHome(t)
	options, err := parseIsolate([]string{"--claude-home", work, "--command=istaryo-work", "--port-offset", "10"})
	if err != nil {
		t.Fatal(err)
	}
	data := filepath.Join(t.TempDir(), "data")
	if err := writeIsolation(data, options); err != nil {
		t.Fatal(err)
	}
	config := readTestConfig(t, data)
	for key, want := range map[string]any{
		"clients.only": "claude-code", "clients.claude_home": work, "command.name": "istaryo-work", "learn.folders": "none",
		"workspace.locked": true, "workspace.required": true, "ui.port": 8430.0, "artifacts.port": 8431.0, "qdrant.port": 6343.0, "qdrant.grpc_port": 6344.0,
	} {
		group, name, _ := strings.Cut(key, ".")
		if got := config[group][name]; got != want {
			t.Fatalf("%s is %v, not %v", key, got, want)
		}
	}
	scope, err := readScope(data)
	if err != nil || !slices.Equal(scope.clients, []string{"claude-code"}) || scope.claudeHome != work || scope.uiPort != 8430 {
		t.Fatalf("scope %+v, %v", scope, err)
	}
}

func TestIsolateKeepsOtherSettingsAndTheFoldersChosen(t *testing.T) {
	_, personal, _ := scopeHome(t)
	folder := filepath.Join(t.TempDir(), "garden")
	quoted, _ := json.Marshal(folder)
	data := scopeConfig(t, `{"tagger": {"llm": true}, "learn": {"folders": `+string(quoted)+`}, "ui": {"mode": "advanced"}, "qdrant.port": 7000}`)
	if err := writeIsolation(data, isolateOptions{claudeHome: personal, clients: []string{"claude-code"}, lock: true}); err != nil {
		t.Fatal(err)
	}
	config := readTestConfig(t, data) // a dotted key left behind would not fit this type
	if config["tagger"]["llm"] != true || config["ui"]["mode"] != "advanced" || config["learn"]["folders"] != folder || config["qdrant"]["port"] != 6333.0 {
		t.Fatalf("config %v", config)
	}
}

func TestIsolateLeavesAConfigItCannotReadAlone(t *testing.T) {
	_, personal, _ := scopeHome(t)
	options := isolateOptions{claudeHome: personal, clients: []string{"claude-code"}}
	for _, content := range []string{`{"clients": `, `{"clients": "claude-code"}`} {
		data := scopeConfig(t, content)
		if err := writeIsolation(data, options); err == nil {
			t.Fatalf("%s overwritten", content)
		}
		if raw, _ := os.ReadFile(filepath.Join(data, "config.json")); string(raw) != content {
			t.Fatalf("changed to %s", raw)
		}
	}
}

func TestIsolateRefusesWhatItCannotHonour(t *testing.T) {
	home, personal, _ := scopeHome(t)
	for _, args := range [][]string{
		{}, {"--command", "istaryo-work"}, {"--claude-home"}, {"--claude-home", "relative"}, {"--claude-home", filepath.Join(home, "missing")},
		{"--claude-home", personal, "--clients", "vim"}, {"--claude-home", personal, "--clients", "all"}, {"--claude-home", personal, "--clients", ","},
		{"--claude-home", personal, "--command", "Two Words"}, {"--claude-home", personal, "--port-offset", "1"},
		{"--claude-home", personal, "--port-offset", "-10"}, {"--claude-home", personal, "--other"},
	} {
		if options, err := parseIsolate(args); err == nil {
			t.Fatalf("%v accepted as %+v", args, options)
		}
	}
	options, err := parseIsolate([]string{"--claude-home", personal, "--clients", "claude,codex", "--allow-other-workspaces", "--allow-unassigned-folders"})
	if err != nil || options.lock || options.required || !slices.Equal(options.clients, []string{"claude-code", "codex"}) {
		t.Fatalf("%+v, %v", options, err)
	}
}

func TestIsolateRefusesWhileConnectedToWhatItLeavesOut(t *testing.T) {
	home, personal, work := scopeHome(t)
	project := filepath.Join(home, "istaryo")
	entry := `{"mcpServers": {"imprint": {"command": "` + filepath.ToSlash(project) + `/.venv/bin/python", "args": ["-m", "imprint"], "env": {"PYTHONPATH": "` + filepath.ToSlash(project) + `"}}}}`
	if err := os.WriteFile(filepath.Join(home, ".claude.json"), []byte(entry), 0o600); err != nil {
		t.Fatal(err)
	}
	only := []string{"claude-code"}
	if err := connectedElsewhere(project, isolateOptions{claudeHome: personal, clients: only}); err != nil {
		t.Fatalf("its own profile refused: %v", err)
	}
	if err := connectedElsewhere(project, isolateOptions{claudeHome: work, clients: only}); err == nil {
		t.Fatal("moved to another profile while connected to the first")
	}
	if err := connectedElsewhere(project, isolateOptions{claudeHome: personal, clients: []string{"codex"}}); err == nil {
		t.Fatal("left out a client it is connected to")
	}
	if err := connectedElsewhere(filepath.Join(home, "second"), isolateOptions{claudeHome: work, clients: only}); err != nil {
		t.Fatalf("another installation's entry counted: %v", err)
	}
}
