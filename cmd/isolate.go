package cmd

import (
	"encoding/json"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"

	"github.com/hunter/imprint/internal/configfile"
	"github.com/hunter/imprint/internal/output"
	"github.com/hunter/imprint/internal/platform"
)

const isolateUsage = `Usage: istaryo isolate [options]

Binds this installation to one Claude Code profile, before setup connects it.
Without options it shows what the installation may reach.

  --claude-home DIR     The only Claude Code profile it connects to and learns from
  --clients LIST        The only clients, comma-separated (at first claude-code)
  --command NAME        Shell command for this installation, in place of istaryo and imprint
  --port-offset N       Added to every port, a multiple of 10: 10 gives 8430, 8431, 6343 and 6344
  --allow-other-workspaces
                        Let an agent name another workspace (by default a session keeps to its own)
  --allow-unassigned-folders
                        Let sessions in a folder you gave no workspace use the active one
                        (by default Istaryo stays out of them)

Run again, it keeps the clients, command and ports you do not name.`

// isolateOptions is one `istaryo isolate` run.
type isolateOptions struct {
	claudeHome string
	clients    []string // nil when not named
	command    string   // "" when not named
	offset     int      // -1 when not named
	lock       bool
	required   bool
}

// Isolate binds this installation to one Claude Code profile and the clients
// named, with its own ports and command, so that a second installation on the
// computer keeps apart from it (ADR 0638). It writes only this installation's
// config.json and connects nothing: `istaryo setup` does, within these limits.
func Isolate(args []string) {
	dataDir := platform.DataDir(platform.FindProjectDir())
	if len(args) == 0 {
		showScope(dataDir)
		return
	}
	options, err := parseIsolate(args)
	if err != nil {
		output.Fail(err.Error() + "\n\n" + isolateUsage)
	}
	// A Dispatched session may not change settings (ADR 0229).
	if os.Getenv("IMPRINT_DISPATCH_RUN") != "" {
		output.Fail("A Dispatched session cannot change what this installation may reach")
	}
	if err := options.keepClients(dataDir); err != nil {
		output.Fail(err.Error())
	}
	if err := connectedElsewhere(platform.FindProjectDir(), options); err != nil {
		output.Fail(err.Error())
	}
	if err := writeIsolation(dataDir, options); err != nil {
		output.Fail(err.Error())
	}
	output.Success("Wrote " + filepath.Join(dataDir, "config.json"))
	for _, port := range isolatePorts(max(options.offset, 0)) {
		if options.offset < 0 {
			break // the ports are the ones it had, perhaps in use by this installation itself
		}
		if !portFree(port.value) {
			output.Warn(fmt.Sprintf("Port %d (%s) is in use now; choose another --port-offset if that is not this installation", port.value, port.key))
		}
	}
	showScope(dataDir)
}

func parseIsolate(args []string) (isolateOptions, error) {
	options := isolateOptions{offset: -1, lock: true, required: true}
	for i := 0; i < len(args); i++ {
		name, value, inline := strings.Cut(args[i], "=")
		if name == "--allow-other-workspaces" && !inline {
			options.lock = false
			continue
		}
		if name == "--allow-unassigned-folders" && !inline {
			options.required = false
			continue
		}
		if name != "--claude-home" && name != "--clients" && name != "--command" && name != "--port-offset" {
			return options, fmt.Errorf("unknown option %s", args[i])
		}
		if !inline {
			if i++; i >= len(args) {
				return options, fmt.Errorf("%s needs a value", name)
			}
			value = args[i]
		}
		var err error
		switch name {
		case "--claude-home":
			options.claudeHome, err = absoluteFolder(value)
		case "--clients":
			var names []string
			if names, err = scopeList(value, ","); err == nil {
				options.clients, err = clientNames(names)
			}
			if err == nil && options.clients == nil {
				err = fmt.Errorf("name at least one client (%s)", ClientTargets())
			}
		case "--command":
			if options.command = value; !commandNameRe.MatchString(value) {
				err = fmt.Errorf("expected lowercase letters, digits and hyphens, starting with a letter")
			}
		case "--port-offset":
			// Ports sit next to each other (6333 and 6334, 8420 and 8421).
			if options.offset, err = strconv.Atoi(value); err != nil || options.offset < 0 || options.offset > 10000 || options.offset%10 != 0 {
				err = fmt.Errorf("expected a multiple of 10 from 0 to 10000")
			}
		}
		if err != nil {
			return options, fmt.Errorf("%s: %w", name, err)
		}
	}
	if options.claudeHome == "" {
		return options, fmt.Errorf("--claude-home is required")
	}
	if !platform.DirExists(options.claudeHome) {
		return options, fmt.Errorf("--claude-home: %s does not exist; open that Claude Code once first", options.claudeHome)
	}
	return options, nil
}

// keepClients gives a run that names no clients the ones config.json already
// has, at first Claude Code alone.
func (o *isolateOptions) keepClients(dataDir string) error {
	if o.clients != nil {
		return nil
	}
	config, err := readInstallConfig(dataDir)
	if err != nil {
		return fmt.Errorf("%w; fix it first", err)
	}
	if values, ok := config["clients"].(map[string]any); ok && values["only"] != nil {
		names, err := scopeList(values["only"], ",")
		if err == nil {
			o.clients, err = clientNames(names)
		}
		if err != nil {
			return fmt.Errorf("clients.only: %w; name the clients with --clients", err)
		}
	}
	if o.clients == nil {
		o.clients = []string{"claude-code"}
	}
	return nil
}

type isolatePort struct {
	key   string
	value int
}

func isolatePorts(offset int) []isolatePort {
	return []isolatePort{{"ui.port", defaultUIPort + offset}, {"artifacts.port", 8421 + offset},
		{"qdrant.port", 6333 + offset}, {"qdrant.grpc_port", 6334 + offset}}
}

func portFree(port int) bool {
	listener, err := net.Listen("tcp", net.JoinHostPort("127.0.0.1", strconv.Itoa(port)))
	if err != nil {
		return false
	}
	_ = listener.Close()
	return true
}

// connectedElsewhere refuses to narrow an installation while it is connected
// to a client the new limits leave out: its entry, hooks and rules there would
// stay behind, out of reach of its own disconnect.
func connectedElsewhere(project string, options isolateOptions) error {
	for _, c := range clients {
		connected, err := isConnected(c, project)
		if err != nil {
			return fmt.Errorf("could not check %s: %w", c.label, err)
		}
		if !connected {
			continue
		}
		if !(installScope{clients: options.clients}).allows(c.name) {
			return fmt.Errorf("this installation is connected to %s, which these limits leave out. Run istaryo disconnect first", c.label)
		}
	}
	// The shell may name the new profile while the installation is connected to
	// the default one, so each profile's own entry counts.
	for _, r := range claudeCodeRegistrations() {
		entry, err := registeredEntry(r)
		if err != nil {
			return fmt.Errorf("could not check Claude Code: %w", err)
		}
		if home := filepath.Dir(r.hooks); entry != nil && belongsToRuntime(entry, project) && !sameFolder(home, options.claudeHome) {
			return fmt.Errorf("this installation is connected to the Claude Code profile %s, which these limits leave out. Run istaryo disconnect claude-code first", home)
		}
	}
	return nil
}

// writeIsolation sets the scope in config.json and keeps every other setting.
// Folders already chosen to learn from stay chosen; otherwise none is, so
// nothing is learned before the person chooses (ADR 0639). The command and the
// ports change only when the run names them.
func writeIsolation(dataDir string, options isolateOptions) error {
	config, err := readInstallConfig(dataDir)
	if err != nil {
		return fmt.Errorf("%w; fix it first", err)
	}
	set := func(key string, value any) error {
		// A top-level dotted key means the same setting; keep one of the two.
		delete(config, key)
		group, name, _ := strings.Cut(key, ".")
		values, ok := config[group].(map[string]any)
		if !ok {
			if _, taken := config[group]; taken {
				return fmt.Errorf("%s in config.json is not a group of settings; fix it first", group)
			}
			values = map[string]any{}
			config[group] = values
		}
		values[name] = value
		return nil
	}
	settings := []struct {
		key   string
		value any
	}{
		{"clients.only", strings.Join(options.clients, ",")}, {"clients.claude_home", options.claudeHome},
		{"workspace.locked", options.lock}, {"workspace.required", options.required},
	}
	add := func(key string, value any) {
		settings = append(settings, struct {
			key   string
			value any
		}{key, value})
	}
	if options.command != "" {
		add("command.name", options.command)
	}
	if options.offset >= 0 {
		for _, port := range isolatePorts(options.offset) {
			add(port.key, port.value)
		}
	}
	if chosen, _ := learnFolders(config); chosen == "" {
		add("learn.folders", "none")
	}
	for _, setting := range settings {
		if err := set(setting.key, setting.value); err != nil {
			return err
		}
	}
	raw, err := json.MarshalIndent(config, "", "  ")
	if err != nil {
		return err
	}
	if err := os.MkdirAll(dataDir, 0o755); err != nil {
		return err
	}
	return configfile.Write(filepath.Join(dataDir, "config.json"), append(raw, '\n'))
}

// learnFolders is learn.folders as config.json holds it, for display; the
// Python runtime checks and applies it.
func learnFolders(config map[string]any) (string, bool) {
	raw, ok := config["learn.folders"]
	if values, group := config["learn"].(map[string]any); !ok && group {
		raw, ok = values["folders"]
	}
	if !ok {
		return "", false
	}
	items, err := scopeList(raw, ";")
	if err != nil {
		return "", false
	}
	return strings.Join(items, "; "), true
}

// limitOn is whether a yes or no under "workspace" limits this installation, as
// the Python runtime reads it: what is neither counts as yes.
func limitOn(config map[string]any, env, name string) bool {
	raw, set := os.LookupEnv(env)
	if !set {
		if _, dotted := config["workspace."+name]; dotted {
			return true
		}
		values, _ := config["workspace"].(map[string]any)
		found, ok := values[name]
		if !ok {
			return false
		}
		raw = fmt.Sprint(found)
	}
	return !slices.Contains([]string{"0", "false", "off", "no", ""}, strings.ToLower(strings.TrimSpace(raw)))
}

func showScope(dataDir string) {
	scope, err := readScope(dataDir)
	if err != nil {
		output.Fail("Cannot tell what this installation may reach: " + err.Error())
	}
	config, err := readInstallConfig(dataDir)
	if err != nil {
		output.Fail(err.Error())
	}
	or := func(value, empty string) string {
		if value == "" {
			return empty
		}
		return value
	}
	folders, set := learnFolders(config)
	if !set || folders == "" {
		folders = "every folder"
	} else if folders == "none" {
		folders = "none chosen yet (istaryo learn --choose)"
	}
	values, _ := config["workspace"].(map[string]any)
	locked, others := "an agent may name another", "use the active workspace"
	if limitOn(config, "IMPRINT_WORKSPACE_LOCKED", "locked") {
		locked = "each session keeps to its own"
		if reaches, _ := values["reaches"].(string); reaches != "" {
			locked += ", with exceptions (istaryo workspace access)"
		}
	}
	if limitOn(config, "IMPRINT_WORKSPACE_REQUIRED", "required") {
		others = "Istaryo stays out until you give one a workspace (istaryo workspace use)"
	} else if name, _ := values["unassigned"].(string); name != "" {
		others = "use the workspace " + name
	}
	fmt.Println()
	fmt.Printf("  Data:            %s\n", dataDir)
	fmt.Printf("  Clients:         %s\n", or(strings.Join(scope.clients, ", "), "every client found"))
	fmt.Printf("  Claude profile:  %s\n", or(scope.claudeHome, "not bound: CLAUDE_CONFIG_DIR, else ~/.claude"))
	fmt.Printf("  Learns from:     %s\n", folders)
	fmt.Printf("  Workspaces:      %s\n", locked)
	fmt.Printf("  Other folders:   %s\n", others)
	fmt.Printf("  Command:         %s\n", or(scope.command, "istaryo, imprint"))
	fmt.Printf("  Dashboard:       http://127.0.0.1:%d\n", scope.uiPort)
	fmt.Println()
}
