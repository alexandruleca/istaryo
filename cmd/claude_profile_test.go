package cmd

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/hunter/imprint/internal/instructions"
	"github.com/hunter/imprint/internal/platform"
)

// Claude Code reads its settings and rules from CLAUDE_CONFIG_DIR when it is
// set, so setup writes them there and leaves ~/.claude alone.
func TestSetupWritesIntoClaudeCodesConfiguredProfile(t *testing.T) {
	home := t.TempDir()
	profile := filepath.Join(home, "claude profile")
	for name, value := range map[string]string{"HOME": home, "USERPROFILE": home, "CLAUDE_CONFIG_DIR": profile} {
		t.Setenv(name, value)
	}
	if got, want := platform.ClaudeSettingsPath(), filepath.Join(profile, "settings.json"); got != want {
		t.Errorf("hooks and permissions go to %s, want %s", got, want)
	}
	setupGlobalClaudeMD(filepath.Join(home, "data"))
	if content, err := os.ReadFile(filepath.Join(profile, "CLAUDE.md")); err != nil || !strings.Contains(string(content), instructions.MarkerStart) {
		t.Errorf("no rules in the profile: %v %q", err, content)
	}
	if platform.FileExists(filepath.Join(home, ".claude", "CLAUDE.md")) {
		t.Error("wrote rules into ~/.claude, which this Claude Code does not read")
	}
}
