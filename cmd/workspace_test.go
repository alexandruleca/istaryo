package cmd

import (
	"bytes"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/hunter/imprint/internal/platform"
)

func TestSwitchTargetCreatesOnlyWhenAskedTo(t *testing.T) {
	known := []string{"default", "work"}
	for _, args := range [][]string{{"work"}, {"switch", "work"}} {
		if name, err := switchTarget(args, known); err != nil || name != "work" {
			t.Errorf("%q = %q %v, want work", args, name, err)
		}
	}
	if name, err := switchTarget([]string{"switch", "research"}, known); err != nil || name != "research" {
		t.Errorf("switch to a new workspace = %q %v, want research", name, err)
	}
	for _, args := range [][]string{{"maps"}, {"resolve", "/p"}, {"help"}, {"--help"}} {
		_, err := switchTarget(args, known)
		if err == nil {
			t.Errorf("%q was taken as a workspace", args)
			continue
		}
		for _, want := range []string{args[0], "nothing changed", "list, use, switch, delete", "istaryo workspace switch <name>"} {
			if !strings.Contains(err.Error(), want) {
				t.Errorf("%q: error lacks %q: %v", args, want, err)
			}
		}
	}
	for _, args := range [][]string{{"switch"}, {"switch", "work", "now"}, {"work", "now"}} {
		if _, err := switchTarget(args, known); err == nil || !strings.Contains(err.Error(), "usage: istaryo workspace switch <name>") {
			t.Errorf("%q = %v, want the usage", args, err)
		}
	}
}

func TestWorkspaceUseNeedsANameOrATerminal(t *testing.T) {
	if _, _, err := parseWorkspaceUse(nil, false); err == nil || !strings.Contains(err.Error(), "usage: istaryo workspace use") {
		t.Fatalf("no name without a terminal = %v, want the usage", err)
	}
	if name, overlap, err := parseWorkspaceUse(nil, true); err != nil || name != "" || overlap {
		t.Fatalf("no name on a terminal = %q %v %v, want the picker", name, overlap, err)
	}
	name, overlap, err := parseWorkspaceUse([]string{"--allow-overlap", "client-x"}, false)
	if err != nil || name != "client-x" || !overlap {
		t.Fatalf("named = %q %v %v", name, overlap, err)
	}
	for _, args := range [][]string{{"Bad Name"}, {"a", "b"}, {"--force", "a"}} {
		if _, _, err := parseWorkspaceUse(args, true); err == nil {
			t.Errorf("%q was accepted", args)
		}
	}
}

func TestPickWorkspaceOffersKnownProposedAndNew(t *testing.T) {
	here := directoryWorkspace{Workspace: "default", Why: "the active workspace; nothing assigns this directory",
		Proposal: "client-x", File: "/p/.imprint/workspace.json"}
	known := []string{"default", "work"}
	pick := func(input string) (string, string, error) {
		var out bytes.Buffer
		name, err := pickWorkspace(known, here, "/p", strings.NewReader(input), &out)
		return name, out.String(), err
	}

	name, shown, err := pick("2\n")
	if err != nil || name != "work" {
		t.Fatalf("2 = %q %v", name, err)
	}
	for _, line := range []string{"Which workspace should /p use?", "1) default (now: the active workspace",
		"3) client-x (asked for by /p/.imprint/workspace.json; new)", "n) a new workspace"} {
		if !strings.Contains(shown, line) {
			t.Errorf("menu lacks %q:\n%s", line, shown)
		}
	}
	if name, _, _ := pick("3\n"); name != "client-x" {
		t.Errorf("the proposal = %q", name)
	}
	// A wrong choice or invalid name asks again; a new name is validated.
	name, shown, err = pick("9\nn\nBad Name\nresearch\n")
	if err != nil || name != "research" {
		t.Fatalf("new = %q %v", name, err)
	}
	if !strings.Contains(shown, "Enter a number from the list, or n.") || !strings.Contains(shown, "lowercase") {
		t.Errorf("no correction shown:\n%s", shown)
	}
	if _, _, err := pick(""); err == nil {
		t.Error("end of input chose a workspace")
	}
}

// A new workspace of the same name must not find the accounts of the deleted
// one, so a connector that stays keeps the workspace and its data.
func TestAWorkspacesConnectorsAreSignedOutBeforeItsDataGoes(t *testing.T) {
	if data := os.Getenv("IMPRINT_TEST_WORKSPACE_DELETE"); data != "" {
		t.Setenv("IMPRINT_FAKE_TOOL_LOG", filepath.Join(data, "calls"))
		if os.Getenv("IMPRINT_TEST_WIPE") != "" {
			wipeEverything(filepath.Join(data, "runtime"), data, true)
		} else {
			workspaceDelete(filepath.Join(data, "runtime"), data, "work")
		}
		return
	}
	self, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	for _, c := range []struct {
		name, connectors, calls, said string
		left                          []string
		fails                         bool
		wipe                          string
	}{
		{"with a connector", "kept", "connectors work,unpair work,delete memories", "removed the connector Work mail", []string{"default"}, false, ""},
		{"when one stays", "refused", "connectors work", "The keychain is locked", []string{"default", "work"}, true, ""},
		{"without connectors", "", "delete memories", "workspace 'work' deleted", []string{"default"}, false, ""},
		{"wiping everything", "kept", "connectors work,stop Qdrant", "removed the connector Work mail", []string{"default"}, false, "1"},
		{"wiping when one stays", "refused", "connectors work", "The keychain is locked", []string{"default", "work"}, true, "1"},
	} {
		t.Run(c.name, func(t *testing.T) {
			data := t.TempDir()
			copyFile(t, self, platform.VenvBin(filepath.Join(data, "runtime"), "python"))
			if err := writeWorkspaceConfig(data, workspaceConfig{Active: "default", Known: []string{"default", "work"}}); err != nil {
				t.Fatal(err)
			}
			if c.connectors != "" {
				writeCleanupFixture(t, filepath.Join(data, "connectors.json"), "{}")
				writeCleanupFixture(t, filepath.Join(data, "sync-pairs.sqlite3"), "")
			}
			child := exec.Command(self, "-test.run=^TestAWorkspacesConnectorsAreSignedOutBeforeItsDataGoes$")
			child.Env = append(os.Environ(), "IMPRINT_TEST_WORKSPACE_DELETE="+data, "IMPRINT_FAKE_CONNECTORS="+c.connectors, "IMPRINT_TEST_WIPE="+c.wipe, "NO_COLOR=1")
			out, err := child.CombinedOutput()
			if (err != nil) != c.fails || !strings.Contains(string(out), c.said) {
				t.Errorf("err=%v, want failure %v and %q in:\n%s", err, c.fails, c.said, out)
			}
			calls, _ := os.ReadFile(filepath.Join(data, "calls"))
			if got := strings.Join(strings.Fields(strings.ReplaceAll(string(calls), " ", "_")), ","); got != strings.ReplaceAll(c.calls, " ", "_") {
				t.Errorf("calls %q, want %q", got, c.calls)
			}
			if known := readWorkspaceConfig(data).Known; !slices.Equal(known, c.left) {
				t.Errorf("workspaces left %v, want %v", known, c.left)
			}
		})
	}
}
