package cmd

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/hunter/imprint/internal/instructions"
)

func isShort(rule string) bool {
	return strings.Contains(rule, "Load the `imprint` skill") && !strings.Contains(rule, "## Do NOT store")
}

// Clients that load skills get the short block; a client the user lists in
// instructions.full_rules, and every client that loads none, the full one
// (ADR 0214).
func TestEachClientGetsTheRulesBlockItLoads(t *testing.T) {
	t.Setenv("IMPRINT_INSTRUCTIONS_FULL_RULES", "")
	os.Unsetenv("IMPRINT_INSTRUCTIONS_FULL_RULES") // Set, even empty, it wins over config.json, as in Python.
	data := t.TempDir()
	for _, client := range []string{"claude-code", "codex", "cursor", "copilot", "opencode", "grok"} {
		if rule := rulesFor(client, data); !isShort(rule) {
			t.Fatalf("%s got the full block: %s", client, rule)
		}
	}
	if rule := rulesFor("cline", data); isShort(rule) || rule != instructions.ClineRule {
		t.Fatalf("cline: %s", rule)
	}
	if !strings.HasPrefix(rulesFor("cursor", data), "---\ndescription:") || !strings.Contains(rulesFor("opencode", data), "imprint") {
		t.Fatal("client framing lost")
	}
	if err := os.WriteFile(filepath.Join(data, "config.json"), []byte(`{"instructions":{"full_rules":"codex, cursor"}}`), 0600); err != nil {
		t.Fatal(err)
	}
	if rulesFor("codex", data) != instructions.CodexRule || rulesFor("cursor", data) != instructions.CursorRule || !isShort(rulesFor("copilot", data)) {
		t.Fatal("instructions.full_rules not honoured")
	}
	t.Setenv("IMPRINT_INSTRUCTIONS_FULL_RULES", "copilot")
	if !isShort(rulesFor("codex", data)) || rulesFor("copilot", data) != instructions.CopilotRule {
		t.Fatal("the environment does not take precedence over config.json")
	}
	// A data folder that is not a path on this system, as a WSL profile's
	// Windows folder in a Linux test, reads and writes nothing.
	if !isShort(rulesFor("codex", `C:\not here`)) {
		t.Fatal("relative data folder")
	}
}

// artifacts.first_pick on puts the first-pick rule in every client's
// block, off by default, read as the Python runtime reads it (ADR 0676).
func TestArtifactsFirstPickChoosesTheRuleInEveryBlock(t *testing.T) {
	t.Setenv("IMPRINT_ARTIFACTS_FIRST_PICK", "")
	os.Unsetenv("IMPRINT_ARTIFACTS_FIRST_PICK")
	data := t.TempDir()
	expect := func(why string, firstPick bool) {
		t.Helper()
		want, other := instructions.ArtifactRule, instructions.ArtifactOnRequestRule
		if !firstPick {
			want, other = other, want
		}
		for _, client := range []string{"claude-code", "codex", "cursor", "copilot", "opencode", "grok", "cline"} {
			if rule := rulesFor(client, data); !strings.Contains(rule, want) || strings.Contains(rule, other) {
				t.Errorf("%s: %s got %s", why, client, rule)
			}
		}
	}
	expect("no config.json", false)
	for content, firstPick := range map[string]bool{
		`{"artifacts":{"first_pick":false}}`:   false,
		`{"artifacts":{"first_pick":"off"}}`:   false,
		`{"artifacts":{"first_pick":0}}`:       false,
		`{"artifacts":{"first_pick":true}}`:    true,
		`{"artifacts":{"first_pick":" On "}}`:  true,
		`{"artifacts":{"first_pick":1}}`:       true,
		`{"artifacts":{"first_pick":"maybe"}}`: false, // Python reports it and keeps the default.
		`{"artifacts":{"first_pick":null}}`:    false,
		`{"artifacts":{"sync":true}}`:          false,
		`{"artifacts.first_pick":true}`:        false, // No setting is read from a name with a dot.
		`not JSON`:                             false,
	} {
		if err := os.WriteFile(filepath.Join(data, "config.json"), []byte(content), 0600); err != nil {
			t.Fatal(err)
		}
		expect(content, firstPick)
	}
	t.Setenv("IMPRINT_ARTIFACTS_FIRST_PICK", "true")
	expect("the environment on", true)
	if err := os.WriteFile(filepath.Join(data, "config.json"), []byte(`{"artifacts":{"first_pick":true}}`), 0600); err != nil {
		t.Fatal(err)
	}
	t.Setenv("IMPRINT_ARTIFACTS_FIRST_PICK", "false")
	expect("the environment over config.json", false)
}

func TestTheFirstSwitchToTheShortBlockIsRecordedOncePerClient(t *testing.T) {
	t.Setenv("IMPRINT_INSTRUCTIONS_FULL_RULES", "codex")
	data := t.TempDir()
	read := func() map[string]map[string]any {
		raw, err := os.ReadFile(filepath.Join(data, "instructions.json"))
		if err != nil {
			t.Fatal(err)
		}
		var doc struct {
			Clients map[string]map[string]any `json:"clients"`
		}
		if err := json.Unmarshal(raw, &doc); err != nil {
			t.Fatal(err)
		}
		return doc.Clients
	}
	rulesFor("claude-code", data)
	rulesFor("codex", data)
	rulesFor("cline", data)
	first := read()
	if since, _ := first["claude-code"]["short_since"].(float64); since <= 0 || len(first) != 1 {
		t.Fatalf("recorded: %v", first)
	}
	if err := os.WriteFile(filepath.Join(data, "instructions.json"),
		[]byte(`{"clients":{"claude-code":{"short_since":1000,"decision":{"outcome":"kept"}}},"other":true}`), 0600); err != nil {
		t.Fatal(err)
	}
	rulesFor("claude-code", data)
	rulesFor("cursor", data)
	again := read()
	if kept, _ := again["claude-code"]["short_since"].(float64); kept != 1000 {
		t.Fatalf("re-recorded: %v", again)
	}
	if since, _ := again["cursor"]["short_since"].(float64); since <= 1000 {
		t.Fatalf("re-recorded: %v", again)
	}
	raw, _ := os.ReadFile(filepath.Join(data, "instructions.json"))
	if !strings.Contains(string(raw), `"outcome":"kept"`) && !strings.Contains(string(raw), `"outcome": "kept"`) || !strings.Contains(string(raw), `"other"`) {
		t.Fatalf("lost what upkeep recorded: %s", raw)
	}
}

// Disconnect removes the rule files Imprint owns whole in either form.
func TestCleanupRemovesOwnedRulesInTheShortForm(t *testing.T) {
	home := clineHome(t)
	t.Setenv("XDG_CONFIG_HOME", filepath.Join(home, ".config"))
	t.Setenv("OPENCODE_CONFIG_DIR", "")
	for client, registrations := range map[string][]clientCleanup{"cursor": cursorRegistrations(), "opencode": openCodeRegistrations()} {
		c := registrations[0]
		c.registry, c.hooks, c.owned, c.instruction = "", "", "", ""
		writeCleanupFixture(t, c.rules, instructions.Rule(client, false))
		if err := cleanupClient(c, t.TempDir()); err != nil {
			t.Fatal(err)
		}
		if _, err := os.Stat(c.rules); !os.IsNotExist(err) {
			t.Fatalf("%s: the short rule file remains", client)
		}
	}
}

// The setting may have changed since setup wrote them, so disconnect removes
// the rule files Imprint owns whole with either Artifact rule (ADR 0676), and
// still keeps one the person edited.
func TestCleanupRemovesOwnedRulesWithEitherArtifactRule(t *testing.T) {
	home := clineHome(t)
	t.Setenv("XDG_CONFIG_HOME", filepath.Join(home, ".config"))
	t.Setenv("OPENCODE_CONFIG_DIR", "")
	for client, registrations := range map[string][]clientCleanup{"cursor": cursorRegistrations(), "opencode": openCodeRegistrations(), "cline": clineRegistrations()} {
		c := registrations[0]
		c.registry, c.hooks, c.owned, c.instruction = "", "", "", ""
		for _, full := range []bool{true, false} {
			rule := instructions.WithArtifactRule(instructions.Rule(client, full), true)
			writeCleanupFixture(t, c.rules, rule)
			if err := cleanupClient(c, t.TempDir()); err != nil {
				t.Fatal(err)
			}
			if _, err := os.Stat(c.rules); !os.IsNotExist(err) {
				t.Fatalf("%s (full=%v): the rule file remains", client, full)
			}
			writeCleanupFixture(t, c.rules, rule+"My addition.\n")
			if err := cleanupClient(c, t.TempDir()); err != nil {
				t.Fatal(err)
			}
			if readFile(t, c.rules) != rule+"My addition.\n" {
				t.Fatalf("%s (full=%v): an edited rule file was changed", client, full)
			}
		}
	}
}
