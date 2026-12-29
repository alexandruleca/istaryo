package cmd

import (
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"testing"
)

// put creates what each store can have in the data folder, for the default
// workspace and for the workspace work, and returns the names.
func put(t *testing.T, dir string, stores []dataStore) []string {
	t.Helper()
	var names []string
	for _, store := range stores {
		for _, pattern := range store.patterns {
			base, database := strings.CutSuffix(pattern, "*")
			for _, workspace := range []string{"", "_work"} {
				name := strings.ReplaceAll(base, "*", workspace)
				names = append(names, name)
				if database {
					names = append(names, name+"-wal", name+"-shm", name+"-journal")
				}
			}
		}
	}
	for _, name := range names {
		if err := os.WriteFile(filepath.Join(dir, name), []byte("x"), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	return names
}

func TestWipeEverythingRemovesMemoriesAndAnswersAndKeepsTheRest(t *testing.T) {
	dir := t.TempDir()
	gone := put(t, dir, wipedStores)
	kept := put(t, dir, slices.Concat(keptStores, []dataStore{{"not listed", []string{"device_id.txt", "models"}}}))
	for _, folder := range []string{"artifacts", "recordings"} {
		if err := os.Remove(filepath.Join(dir, folder)); err != nil {
			t.Fatal(err)
		}
		if err := os.MkdirAll(filepath.Join(dir, folder, "ab"), 0o700); err != nil {
			t.Fatal(err)
		}
	}
	wipeEverything(t.TempDir(), dir, true)
	for _, name := range append(gone, "person-decisions.sqlite3") {
		if _, err := os.Lstat(filepath.Join(dir, name)); !os.IsNotExist(err) {
			t.Errorf("%s was not removed: %v", name, err)
		}
	}
	for _, name := range kept {
		if _, err := os.Lstat(filepath.Join(dir, name)); err != nil {
			t.Errorf("%s was removed: %v", name, err)
		}
	}
}

func TestAWipeTakesOnlyTheNameOfAWorkspace(t *testing.T) {
	force, all, workspace, err := parseWipe([]string{"--force", "--workspace", "work"})
	if !force || all || workspace != "work" || err != nil {
		t.Errorf("parsed %v %v %q %v", force, all, workspace, err)
	}
	for _, name := range []string{"..", "*", "work/../..", ""} {
		if _, _, _, err := parseWipe([]string{"--force", "--workspace", name}); err == nil {
			t.Errorf("%q was taken as a workspace", name)
		}
	}
	if _, _, _, err := parseWipe([]string{"--workspace"}); err == nil {
		t.Error("no name was taken as a workspace")
	}
}

// Whoever adds a database decides here whether a wipe takes it: it is in
// wipedStores or keptStores, and docs/workspaces.md names it.
func TestEveryDatabaseIsWipedOrSaidToStay(t *testing.T) {
	database := regexp.MustCompile(`["']([\w.-]+(?:\{\w+\}[\w.-]*)*\.sqlite3)["']`)
	found := map[string]string{}
	err := filepath.WalkDir(filepath.Join("..", "imprint"), func(path string, entry fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if entry.IsDir() && (entry.Name() == "ui" || entry.Name() == "__pycache__") {
			return filepath.SkipDir
		}
		if filepath.Ext(path) != ".py" {
			return nil
		}
		source, err := os.ReadFile(path)
		for _, match := range database.FindAllStringSubmatch(string(source), -1) {
			found[regexp.MustCompile(`\{\w+\}`).ReplaceAllString(match[1], "work")] = path
		}
		return err
	})
	if err != nil || len(found) < 20 {
		t.Fatalf("found only %d databases: %v", len(found), err)
	}
	stores := slices.Concat(wipedStores, keptStores)
	for name, path := range found {
		lists := 0
		for _, store := range stores {
			if store.holds(name) {
				lists++
			}
		}
		if lists != 1 {
			t.Errorf("%s (%s) is in %d of the stores a wipe removes or keeps, want 1", name, path, lists)
		}
	}
	raw, err := os.ReadFile(filepath.Join("..", "docs", "workspaces.md"))
	if err != nil {
		t.Fatal(err)
	}
	for _, store := range stores {
		for _, pattern := range store.patterns {
			if !strings.Contains(string(raw), "`"+strings.TrimSuffix(pattern, "*")+"`") {
				t.Errorf("docs/workspaces.md does not say what a wipe does to %s", pattern)
			}
		}
	}
}
