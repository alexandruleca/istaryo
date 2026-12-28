package cmd

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"testing"
)

// Every process reads workspace.json while one of them writes it. Windows
// refuses to replace a file that is being read, and a file written in place
// is read half written on every system.
func TestTheWorkspaceListIsWholeWhileItChanges(t *testing.T) {
	data := t.TempDir()
	known := []string{"default", "forge"}
	if err := writeWorkspaceConfig(data, workspaceConfig{Active: "forge", Known: known}); err != nil {
		t.Fatal(err)
	}
	stop, readers := make(chan struct{}), sync.WaitGroup{}
	for range 2 {
		readers.Add(1)
		go func() {
			defer readers.Done()
			for {
				select {
				case <-stop:
					return
				default:
				}
				if cfg := readWorkspaceConfig(data); cfg.Active != "forge" || !slices.Contains(cfg.Known, "forge") {
					t.Errorf("a reader saw %+v", cfg)
					return
				}
			}
		}()
	}
	for n := range 60 {
		known = append(known, fmt.Sprintf("w%d", n))
		if err := writeWorkspaceConfig(data, workspaceConfig{Active: "forge", Known: known}); err != nil {
			t.Errorf("write %d: %v", n, err)
			break
		}
	}
	close(stop)
	readers.Wait()
	if left, _ := filepath.Glob(filepath.Join(data, "*.tmp")); len(left) > 0 {
		t.Errorf("left %v behind", left)
	}
}

func TestAWorkspaceListThatCannotBeReadIsNotOverwritten(t *testing.T) {
	if data := os.Getenv("IMPRINT_TEST_BROKEN_WORKSPACES"); data != "" {
		workspaceSwitch(data, "anvil")
		return
	}
	data, broken := t.TempDir(), `{"active": "forge", "known": ["default", "for`
	path := filepath.Join(data, "workspace.json")
	if err := os.WriteFile(path, []byte(broken), 0600); err != nil {
		t.Fatal(err)
	}
	self, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	child := exec.Command(self, "-test.run=^TestAWorkspaceListThatCannotBeReadIsNotOverwritten$")
	child.Env = append(os.Environ(), "IMPRINT_TEST_BROKEN_WORKSPACES="+data, "NO_COLOR=1")
	out, err := child.CombinedOutput()
	if err == nil || !strings.Contains(string(out), "workspace.json") || !strings.Contains(string(out), "will not overwrite") {
		t.Errorf("err=%v, said:\n%s", err, out)
	}
	if left, _ := os.ReadFile(path); string(left) != broken {
		t.Errorf("the file now holds %q", left)
	}
}
