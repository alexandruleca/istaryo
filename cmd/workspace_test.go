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
			workspaceDelete(filepath.Join(data, "runtime"), data, "work", true, strings.NewReader(""))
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
		{"with a connector", "kept", "look work,connectors work,unpair work,delete memories,delete work", "removed the connector Work mail", []string{"default"}, false, ""},
		{"when one stays", "refused", "look work,connectors work", "The keychain is locked", []string{"default", "work"}, true, ""},
		{"without connectors", "", "look work,delete memories,delete work", "workspace 'work' deleted", []string{"default"}, false, ""},
		{"wiping everything", "kept", "connectors work,drop-others,stop Qdrant", "removed the connector Work mail", []string{"default"}, false, "1"},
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

// Deleting a workspace takes its chats too, which cannot be undone (ADR 0703).
func TestADeleteSaysWhatGoesAndAsksForTheWorkspacesName(t *testing.T) {
	if data := os.Getenv("IMPRINT_TEST_DELETE_ASKS"); data != "" {
		t.Setenv("IMPRINT_FAKE_TOOL_LOG", filepath.Join(data, "calls"))
		workspaceDelete(filepath.Join(data, "runtime"), data, "work", os.Getenv("IMPRINT_TEST_FORCE") != "", os.Stdin)
		return
	}
	self, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	const held = `{"chats": 12, "sessions": 1, "running": null}`
	for _, c := range []struct {
		name, held, fails, typed string
		force                    bool
		calls                    string
		said                     []string
		stays, failed            bool
	}{
		{"the name", held, "", "work\n", false, "look work,delete memories,delete work",
			[]string{"12 chats, and the files attached to them", "1 agent session of the Agents page", "a paired device keeps its own copy",
				"keeps your recordings", "type the workspace's name", "removed chat_work.sqlite3", "workspace 'work' deleted"}, false, false},
		{"another name", held, "", "wor\n", false, "look work", []string{"nothing was deleted"}, true, false},
		{"no answer", held, "", "", false, "look work", []string{"12 chats", "nothing was deleted", "--force"}, true, true},
		{"--force", `{"chats": null, "sessions": 0, "running": null}`, "", "", true, "look work,delete memories,delete work",
			[]string{"its chats, and the files attached to them", "no agent sessions"}, false, false},
		{"a running session", `{"chats": 1, "sessions": 1, "running": "an agent session runs: stop it there first"}`, "", "work\n", true, "look work",
			[]string{"nothing was deleted: an agent session runs"}, true, true},
		{"a look that fails", held, "look", "work\n", true, "look work", []string{"nothing was deleted"}, true, true},
		{"memories that stay", held, "memories", "work\n", false, "look work,delete memories",
			[]string{"was not deleted completely, and stays", "RuntimeError: Qdrant is not reachable"}, true, true},
		{"files that stay", held, "delete", "work\n", false, "look work,delete memories,delete work",
			[]string{"chat_work.attachments is in use", "was not deleted completely, and stays", "run the command again"}, true, true},
	} {
		t.Run(c.name, func(t *testing.T) {
			data := t.TempDir()
			copyFile(t, self, platform.VenvBin(filepath.Join(data, "runtime"), "python"))
			if err := writeWorkspaceConfig(data, workspaceConfig{Active: "default", Known: []string{"default", "work"}}); err != nil {
				t.Fatal(err)
			}
			child := exec.Command(self, "-test.run=^TestADeleteSaysWhatGoesAndAsksForTheWorkspacesName$")
			force := ""
			if c.force {
				force = "1"
			}
			child.Env = append(os.Environ(), "IMPRINT_TEST_DELETE_ASKS="+data, "IMPRINT_TEST_FORCE="+force, "IMPRINT_FAKE_HELD="+c.held,
				"IMPRINT_FAKE_REMOVAL_FAILS="+c.fails, "NO_COLOR=1")
			child.Stdin = strings.NewReader(c.typed)
			out, err := child.CombinedOutput()
			if (err != nil) != c.failed {
				t.Errorf("err=%v, want failure %v in:\n%s", err, c.failed, out)
			}
			for _, want := range c.said {
				if !strings.Contains(string(out), want) {
					t.Errorf("%q is not said in:\n%s", want, out)
				}
			}
			if c.stays && strings.Contains(string(out), "workspace 'work' deleted") {
				t.Errorf("a success was reported:\n%s", out)
			}
			calls, _ := os.ReadFile(filepath.Join(data, "calls"))
			if got := strings.Join(strings.Split(strings.TrimSpace(strings.ReplaceAll(string(calls), "\r", "")), "\n"), ","); got != c.calls {
				t.Errorf("calls %q, want %q", got, c.calls)
			}
			if known := readWorkspaceConfig(data).Known; slices.Contains(known, "work") != c.stays {
				t.Errorf("workspaces left %v, want work there: %v", known, c.stays)
			}
		})
	}
}

// A wipe keeps the chats, and the person reads so before it asks.
func TestWipingOneWorkspaceKeepsItsChatsAndDropsWhatWasMadeFromItsMemories(t *testing.T) {
	if data := os.Getenv("IMPRINT_TEST_WIPE_ONE"); data != "" {
		t.Setenv("IMPRINT_FAKE_TOOL_LOG", filepath.Join(data, "calls"))
		wipeSingleWorkspace(filepath.Join(data, "runtime"), data, "work", true)
		return
	}
	self, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	for _, fails := range []string{"", "memories", "wiped"} {
		t.Run("fails="+fails, func(t *testing.T) {
			data := t.TempDir()
			copyFile(t, self, platform.VenvBin(filepath.Join(data, "runtime"), "python"))
			chats := []string{"chat_work.sqlite3", filepath.Join("chat_work.attachments", "a"), filepath.Join("hosted", "a.jsonl"), "chat.sqlite3"}
			for _, name := range append(chats, "organize.sqlite3", "tasks_work.sqlite3", "tasks_work-2.sqlite3") {
				writeCleanupFixture(t, filepath.Join(data, name), "x")
			}
			child := exec.Command(self, "-test.run=^TestWipingOneWorkspaceKeepsItsChatsAndDropsWhatWasMadeFromItsMemories$")
			child.Env = append(os.Environ(), "IMPRINT_TEST_WIPE_ONE="+data, "IMPRINT_FAKE_REMOVAL_FAILS="+fails, "NO_COLOR=1")
			out, err := child.CombinedOutput()
			if (err != nil) != (fails != "") || strings.Contains(string(out), "workspace 'work' wiped") != (fails == "") {
				t.Errorf("err=%v:\n%s", err, out)
			}
			for _, want := range []string{"keeps every chat with the files attached to it", "istaryo workspace delete work"} {
				if !strings.Contains(string(out), want) {
					t.Errorf("%q is not said in:\n%s", want, out)
				}
			}
			for _, name := range append(chats, "tasks_work-2.sqlite3") {
				if !platform.FileExists(filepath.Join(data, name)) {
					t.Errorf("%s is gone", name)
				}
			}
			if platform.FileExists(filepath.Join(data, "tasks_work.sqlite3")) != (fails != "") {
				t.Error("the Board: gone after a failure, or there after a wipe")
			}
		})
	}
}

func TestADeleteTakesOneWorkspacesName(t *testing.T) {
	for _, args := range [][]string{{"work"}, {"work", "--force"}, {"-f", "work"}} {
		if name, force, err := parseWorkspaceDelete(args); err != nil || name != "work" || force != (len(args) == 2) {
			t.Errorf("%q = %q %v %v", args, name, force, err)
		}
	}
	for _, args := range [][]string{nil, {"--force"}, {"a", "b"}, {"--all"}, {".."}, {"work/../x"}, {"work_b"}, {"*"}, {"work\n"}} {
		if _, _, err := parseWorkspaceDelete(args); err == nil {
			t.Errorf("%q was accepted", args)
		}
	}
}
