package cmd

import (
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strings"

	"github.com/hunter/imprint/internal/output"
	"github.com/hunter/imprint/internal/platform"
)

// macCommandFolders are where Homebrew and the clients' installers put commands
// on a Mac, those under the home with a "~". imprint/dispatch/runners.py looks in
// the same ones (HOMEBREW_BINS and USER_BINS).
var macCommandFolders = []string{"/opt/homebrew/bin", "/usr/local/bin", "~/.opencode/bin", "~/.grok/bin", "~/.bun/bin", "~/.npm-global/bin", "~/.local/bin", "~/.volta/bin", "~/.nvm/versions/node/*/bin"}

// settleStart makes setup work the same however it was started. The Mac app starts
// it with the short PATH macOS gives an app, which leaves out clients' commands,
// and in the app's own folder, which an update has replaced by then (T-m0amc).
func settleStart() {
	if folderGone() {
		if err := os.Chdir(platform.HomeDir()); err != nil {
			output.Warn("The current folder no longer exists: " + err.Error())
		}
	}
	if runtime.GOOS != "darwin" {
		return
	}
	path := filepath.SplitList(os.Getenv("PATH"))
	for _, folder := range macCommandFolders {
		if rest, ok := strings.CutPrefix(folder, "~"); ok {
			folder = platform.HomeDir() + rest
		}
		found, _ := filepath.Glob(folder)
		slices.Reverse(found) // the newest Node first
		for _, folder := range found {
			if !slices.Contains(path, folder) {
				path = append(path, folder)
			}
		}
	}
	os.Setenv("PATH", strings.Join(path, string(os.PathListSeparator)))
}

// folderGone reports whether the current folder was removed. macOS still names it
// then, without an error, and an update may have put another folder in its place.
func folderGone() bool {
	name, err := os.Getwd()
	if err != nil {
		return true
	}
	named, err := os.Stat(name)
	if err != nil {
		return os.IsNotExist(err)
	}
	current, err := os.Stat(".")
	return err == nil && !os.SameFile(named, current)
}
