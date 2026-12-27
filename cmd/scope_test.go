package cmd

import (
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"testing"

	"github.com/hunter/imprint/internal/platform"
)

// scopeHome is a disposable home with two Claude Code profiles, and none of
// this process's own scope settings.
func scopeHome(t *testing.T) (home, personal, work string) {
	t.Helper()
	home = t.TempDir()
	t.Setenv("HOME", home)
	t.Setenv("USERPROFILE", home)
	for _, name := range []string{"IMPRINT_CLIENTS_ONLY", "IMPRINT_CLAUDE_HOME", "IMPRINT_COMMAND_NAME", "IMPRINT_UI_PORT", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "COPILOT_HOME", "IMPRINT_DISPATCH_RUN"} {
		t.Setenv(name, "")
		os.Unsetenv(name)
	}
	personal, work = filepath.Join(home, ".claude"), filepath.Join(home, ".claude-work")
	for _, dir := range []string{personal, work} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	was := claudeHomeBound
	t.Cleanup(func() { claudeHomeBound = was })
	claudeHomeBound = false
	return home, personal, work
}

func scopeConfig(t *testing.T, content string) string {
	t.Helper()
	data := t.TempDir()
	if err := os.WriteFile(filepath.Join(data, "config.json"), []byte(content), 0o600); err != nil {
		t.Fatal(err)
	}
	return data
}

func TestAnInstallationWithoutLimitsReachesEveryClient(t *testing.T) {
	scopeHome(t)
	for _, data := range []string{t.TempDir(), scopeConfig(t, `{"clients": {"only": "", "claude_home": ""}}`)} {
		scope, err := readScope(data)
		if err != nil || scope.clients != nil || scope.claudeHome != "" || scope.command != "" || scope.uiPort != defaultUIPort {
			t.Fatalf("scope %+v, %v", scope, err)
		}
		for _, c := range clients {
			if !scope.allows(c.name) {
				t.Fatalf("%s left out without a limit", c.name)
			}
		}
	}
}

func TestScopeIsReadFromNestedAndEnvironmentSettings(t *testing.T) {
	_, _, work := scopeHome(t)
	quoted, _ := json.Marshal(work)
	for name, content := range map[string]string{
		"nested": `{"clients": {"only": "claude, codex", "claude_home": ` + string(quoted) + `}, "command": {"name": "istaryo-work"}, "ui": {"port": 8430}}`,
		"listed": "\ufeff" + `{"clients": {"only": ["claude-code", "codex"], "claude_home": ` + string(quoted) + `}, "command": {"name": "istaryo-work"}, "ui": {"port": "8430"}}`,
	} {
		scope, err := readScope(scopeConfig(t, content))
		if err != nil || !slices.Equal(scope.clients, []string{"claude-code", "codex"}) || scope.claudeHome != work || scope.command != "istaryo-work" || scope.uiPort != 8430 {
			t.Fatalf("%s: %+v, %v", name, scope, err)
		}
		if scope.allows("copilot") || !scope.allows("codex") {
			t.Fatalf("%s: wrong clients allowed", name)
		}
	}
	t.Setenv("IMPRINT_CLIENTS_ONLY", "cursor")
	scope, err := readScope(scopeConfig(t, `{"clients": {"only": "claude-code"}}`))
	if err != nil || !slices.Equal(scope.clients, []string{"cursor"}) {
		t.Fatalf("environment not first: %+v, %v", scope, err)
	}
}

func TestALimitThatCannotBeReadIsAnErrorNotNoLimit(t *testing.T) {
	scopeHome(t)
	for _, content := range []string{
		`{"clients": {"only": "claude-code"`, `[]`, `null`, ``,
		`{"clients": {"only": "claude-cod"}}`, `{"clients": {"only": 7}}`, `{"clients": {"only": [7]}}`,
		`{"clients": {"claude_home": "relative/profile"}}`, `{"clients": {"claude_home": 7}}`,
		`{"command": {"name": "Two Words"}}`, `{"ui": {"port": 0}}`, `{"ui": {"port": "x"}}`,
		// The Python runtime reads no name with a dot, so these would hold only here.
		`{"clients.only": "claude-code"}`, `{"clients.claude_home": ""}`, `{"command.name": "istaryo-work"}`, `{"learn.folders": "none"}`,
	} {
		if scope, err := readScope(scopeConfig(t, content)); err == nil {
			t.Fatalf("%s accepted as %+v", content, scope)
		}
	}
}

func TestTheDashboardOpensOnItsPortWhenALimitCannotBeRead(t *testing.T) {
	scopeHome(t)
	for content, want := range map[string]int{
		`{"ui": {"port": 8430}, "clients": {"only": "claude-cod"}}`: 8430, `{"ui": {"port": "x"}}`: defaultUIPort, `{`: defaultUIPort,
	} {
		t.Setenv("IMPRINT_DATA_DIR", scopeConfig(t, content))
		if got := dashboardPort(t.TempDir()); got != want {
			t.Fatalf("%s opens on %d, not %d", content, got, want)
		}
	}
}

func TestABoundInstallationIgnoresTheShellsProfile(t *testing.T) {
	home, personal, work := scopeHome(t)
	t.Setenv("CLAUDE_CONFIG_DIR", work)
	bindClaudeHome(personal)
	if _, set := os.LookupEnv("CLAUDE_CONFIG_DIR"); set {
		t.Fatal("the default profile is the one without the variable")
	}
	if platform.ClaudeConfigDir() != personal || platform.ClaudeSettingsPath() != filepath.Join(personal, "settings.json") {
		t.Fatalf("not the bound profile: %s, %s", platform.ClaudeConfigDir(), platform.ClaudeSettingsPath())
	}
	if got := claudeCodeRegistrations(); len(got) != 1 || got[0].registry != filepath.Join(home, ".claude.json") || got[0].hooks != filepath.Join(personal, "settings.json") {
		t.Fatalf("personal registrations %+v", got)
	}

	os.Unsetenv("CLAUDE_CONFIG_DIR")
	bindClaudeHome(work)
	if os.Getenv("CLAUDE_CONFIG_DIR") != work {
		t.Fatal("clients it starts would use another profile")
	}
	got := claudeCodeRegistrations()
	if len(got) != 1 || got[0].registry != filepath.Join(work, ".claude.json") || got[0].hooks != filepath.Join(work, "settings.json") || got[0].rules != filepath.Join(work, "CLAUDE.md") {
		t.Fatalf("work registrations %+v", got)
	}
}

func TestAnUnboundInstallationKeepsFollowingTheShell(t *testing.T) {
	_, personal, work := scopeHome(t)
	t.Setenv("CLAUDE_CONFIG_DIR", work)
	bindClaudeHome("")
	if os.Getenv("CLAUDE_CONFIG_DIR") != work || claudeHomeBound {
		t.Fatal("the environment changed without a binding")
	}
	if got := claudeCodeRegistrations(); len(got) != 2 || got[0].hooks != filepath.Join(personal, "settings.json") {
		t.Fatalf("both profiles are looked at when cleaning up: %+v", got)
	}
}

func TestLearningLeavesOutOtherClientsAndTheirWSLProfiles(t *testing.T) {
	_, personal, _ := scopeHome(t)
	project := t.TempDir()
	t.Setenv("IMPRINT_CLIENTS_ONLY", "claude-code")
	record := wslRegistration{Profile: wslProfile{Distribution: "Ubuntu", Home: "/home/test", CodexHome: "/home/test/.codex"}, Target: "codex"}
	encoded, _ := json.Marshal([]wslRegistration{record})
	if err := os.WriteFile(wslRegistrationFile(project), encoded, 0o600); err != nil {
		t.Fatal(err)
	}
	old := runWSL
	t.Cleanup(func() { runWSL = old })
	runWSL = func(args ...string) (string, error) {
		t.Fatalf("a client left out must not start its distribution: %v", args)
		return "", nil
	}
	groups, _ := learnStores(project)
	if len(groups) != 1 || !slices.Equal(groups[0].stores, [][2]string{{"claude-code", personal}}) {
		t.Fatalf("stores %+v", groups)
	}
}

func TestAComputerWithoutAStoreOfTheClientsInScopeHasNothingToLearnFrom(t *testing.T) {
	scopeHome(t)
	t.Setenv("IMPRINT_CLIENTS_ONLY", "claude-desktop")
	if groups, problems := learnStores(t.TempDir()); len(groups) != 0 || len(problems) != 0 {
		t.Fatalf("stores %+v, %v", groups, problems)
	}
}

func TestAnUpdateLeavesTheCommandsOfAnotherInstallationAlone(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("the links are made on Linux and macOS")
	}
	home, _, _ := scopeHome(t)
	links := filepath.Join(home, ".local", "bin")
	project := filepath.Join(home, "second")
	binary := filepath.Join(project, "bin", LegacyCommandName)
	for _, dir := range []string{links, filepath.Dir(binary)} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	for _, name := range []string{LegacyCommandName, CommandName} {
		if err := errors.Join(os.WriteFile(filepath.Join(project, "bin", name), nil, 0o755), os.Symlink("/first/bin/"+name, filepath.Join(links, name))); err != nil {
			t.Fatal(err)
		}
	}
	for content, want := range map[string]string{`{"command": {"name": "istaryo-work"}}`: "/first/bin/imprint", `{`: "/first/bin/imprint", `{}`: binary} {
		t.Setenv("IMPRINT_DATA_DIR", scopeConfig(t, content))
		_ = os.Remove(filepath.Join(links, LegacyCommandName))
		_ = os.Symlink("/first/bin/imprint", filepath.Join(links, LegacyCommandName))
		refreshCommandLinks(project, binary)
		if got, _ := os.Readlink(filepath.Join(links, LegacyCommandName)); got != want {
			t.Fatalf("%s: imprint runs %s, not %s", content, got, want)
		}
	}
}

func TestUninstallRemovesTheAliasOfAnInstallationsOwnCommand(t *testing.T) {
	project := filepath.Join(t.TempDir(), "runtime")
	rc := filepath.Join(t.TempDir(), "shellrc")
	own := "# istaryo-work CLI alias\nalias istaryo-work='" + filepath.ToSlash(project) + "/bin/istaryo'\n"
	other := "# istaryo CLI alias\nalias istaryo='/another/install/istaryo'\n"
	if err := os.WriteFile(rc, []byte("before\n"+own+other), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := removeManagedAlias(rc, project); err != nil {
		t.Fatal(err)
	}
	content, _ := os.ReadFile(rc)
	if strings.Contains(string(content), "istaryo-work") || !strings.Contains(string(content), "/another/install/istaryo") || !strings.Contains(string(content), "before") {
		t.Fatalf("left %q", content)
	}
}

// Learn's other options go through the queue's parser, which refuses what it
// does not know; listing and choosing folders are never queued.
func TestLearnTakesTheFolderOptionsBeforeTheQueueReadsThem(t *testing.T) {
	if option := os.Getenv("ISTARYO_TEST_LEARN"); option != "" {
		Learn([]string{option})
		return
	}
	for _, option := range []string{"--folders", "--choose", "--foldrs"} {
		command := exec.Command(os.Args[0], "-test.run=^"+t.Name()+"$")
		home := t.TempDir() // no runtime is installed there
		command.Env = append(os.Environ(), "ISTARYO_TEST_LEARN="+option, "HOME="+home, "USERPROFILE="+home, "IMPRINT_DATA_DIR="+home)
		output, err := command.CombinedOutput()
		if err == nil {
			t.Fatalf("%s succeeded without a runtime", option)
		}
		if unknown := strings.Contains(string(output), "unknown option"); unknown != (option == "--foldrs") {
			t.Fatalf("%s: %s", option, output)
		}
	}
}
