package cmd

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"slices"
	"strconv"
	"strings"

	"github.com/hunter/imprint/internal/output"
	"github.com/hunter/imprint/internal/platform"
)

// installScope is what this installation may reach (ADR 0638): the settings
// of its data folder that keep it from connecting to, or learning from, the
// clients of another installation on the same computer. The Python runtime
// reads the same settings (imprint/client_scope.py).
type installScope struct {
	clients    []string // clients.only; nil for every client
	claudeHome string   // clients.claude_home; "" follows CLAUDE_CONFIG_DIR
	command    string   // command.name; "" for istaryo and imprint
	uiPort     int      // ui.port
}

func (s installScope) allows(client string) bool {
	return s.clients == nil || slices.Contains(s.clients, client)
}

var commandNameRe = regexp.MustCompile(`^[a-z][a-z0-9-]{0,39}$`)

// readScope reads the scope of the installation whose data folder is dataDir,
// as the Python runtime does: the environment variable, else config.json. A
// limit that cannot be read is an error, never no limit.
func readScope(dataDir string) (installScope, error) {
	scope := installScope{uiPort: defaultUIPort}
	config, err := readInstallConfig(dataDir)
	if err != nil {
		return scope, err
	}
	value := func(env, group, name string) (any, bool) {
		if raw, set := os.LookupEnv(env); set {
			return raw, true
		}
		if values, ok := config[group].(map[string]any); ok {
			found, ok := values[name]
			return found, ok
		}
		return nil, false
	}
	// First, so that the dashboard opens on its own port when a limit cannot be read.
	if raw, set := value("IMPRINT_UI_PORT", "ui", "port"); set {
		port, err := strconv.Atoi(strings.TrimSpace(fmt.Sprint(raw)))
		if err != nil || port < 1 || port > 65535 {
			return scope, errors.New("ui.port: expected a whole number from 1 to 65535")
		}
		scope.uiPort = port
	}
	// The Python runtime reads a setting only inside its group, so a limit
	// spelled with a dot would hold here and not there.
	for _, key := range []string{"clients.only", "clients.claude_home", "command.name", "learn.folders"} {
		if _, dotted := config[key]; dotted {
			return scope, dottedLimit(key)
		}
	}
	if raw, set := value("IMPRINT_CLIENTS_ONLY", "clients", "only"); set {
		names, err := scopeList(raw, ",")
		if err != nil {
			return scope, fmt.Errorf("clients.only: %w", err)
		}
		if scope.clients, err = clientNames(names); err != nil {
			return scope, fmt.Errorf("clients.only: %w", err)
		}
	}
	if raw, set := value("IMPRINT_CLAUDE_HOME", "clients", "claude_home"); set {
		text, ok := raw.(string)
		if !ok {
			return scope, errors.New("clients.claude_home: expected a folder's full path")
		}
		if scope.claudeHome, err = absoluteFolder(text); err != nil {
			return scope, fmt.Errorf("clients.claude_home: %w", err)
		}
	}
	if raw, set := value("IMPRINT_COMMAND_NAME", "command", "name"); set {
		text, _ := raw.(string)
		scope.command = strings.TrimSpace(text)
		if scope.command != "" && !commandNameRe.MatchString(scope.command) {
			return scope, errors.New("command.name: expected lowercase letters, digits and hyphens, starting with a letter")
		}
	}
	return scope, nil
}

func dottedLimit(key string) error {
	group, name, _ := strings.Cut(key, ".")
	return fmt.Errorf(`config.json holds %q as one name; write it as {%q: {%q: …}}`, key, group, name)
}

// dashboardPort is the port this installation's dashboard opens on. Settings
// that cannot be read do not keep the dashboard, where they can be fixed, from
// opening.
func dashboardPort(project string) int {
	scope, err := readScope(platform.DataDir(project))
	if err != nil {
		output.Warn("Some settings cannot be read: " + err.Error())
	}
	return scope.uiPort
}

func scopeList(raw any, separator string) ([]string, error) {
	var parts []string
	switch v := raw.(type) {
	case string:
		parts = strings.Split(v, separator)
	case []any:
		for _, item := range v {
			text, ok := item.(string)
			if !ok {
				return nil, errors.New("expected names")
			}
			parts = append(parts, text)
		}
	default:
		return nil, errors.New("expected names")
	}
	var items []string
	for _, part := range parts {
		if part = strings.TrimSpace(part); part != "" && !slices.Contains(items, part) {
			items = append(items, part)
		}
	}
	return items, nil
}

// clientNames checks names against the client table and resolves aliases;
// none is nil, which is every client.
func clientNames(names []string) ([]string, error) {
	var found []string
	for _, name := range names {
		selected, ok := selectClients(strings.ToLower(name))
		if !ok || len(selected) != 1 {
			return nil, fmt.Errorf("unknown client %q (expected: %s)", name, ClientTargets())
		}
		if !slices.Contains(found, selected[0].name) {
			found = append(found, selected[0].name)
		}
	}
	return found, nil
}

// absoluteFolder is a folder's full path, with ~ for the home directory.
func absoluteFolder(value string) (string, error) {
	value = strings.TrimSpace(value)
	if value == "" {
		return "", nil
	}
	if value == "~" || strings.HasPrefix(value, "~/") || strings.HasPrefix(value, `~\`) {
		value = filepath.Join(platform.HomeDir(), value[1:])
	}
	if !filepath.IsAbs(value) {
		return "", fmt.Errorf("expected a folder's full path, not %q", value)
	}
	return filepath.Clean(value), nil
}

// requireScope is the scope of the installation in project, for a command
// that connects clients or reads their conversations. It stops when the
// settings cannot be read, since they may be what forbids it.
func requireScope(project string) installScope {
	scope, err := readScope(platform.DataDir(project))
	if err != nil {
		output.Fail("Cannot tell what this installation may reach: " + err.Error())
	}
	return scope
}

// claudeHomeBound says that this process follows the installation's own
// Claude Code profile rather than its shell's (BindClaudeHome).
var claudeHomeBound bool

// BindClaudeHome points this process, and every client and runtime it starts,
// at the Claude Code profile the installation is bound to, over whatever
// CLAUDE_CONFIG_DIR the shell carries (ADR 0638). Settings that cannot be read
// leave the environment alone: the commands they limit refuse to run.
func BindClaudeHome() {
	scope, err := readScope(platform.DataDir(platform.FindProjectDir()))
	if err != nil {
		return
	}
	bindClaudeHome(scope.claudeHome)
}

func bindClaudeHome(home string) {
	claudeHomeBound = home != ""
	if !claudeHomeBound {
		return
	}
	// The default profile is the one without the variable: with it, Claude
	// Code keeps .claude.json inside the folder rather than beside it.
	if sameFolder(home, filepath.Join(platform.HomeDir(), ".claude")) {
		os.Unsetenv("CLAUDE_CONFIG_DIR")
		return
	}
	os.Setenv("CLAUDE_CONFIG_DIR", home)
}

func sameFolder(a, b string) bool {
	real := func(path string) string {
		if resolved, err := filepath.EvalSymlinks(path); err == nil {
			path = resolved
		}
		path = filepath.Clean(path)
		if runtime.GOOS == "windows" || runtime.GOOS == "darwin" {
			path = strings.ToLower(path)
		}
		return path
	}
	return real(a) == real(b)
}
