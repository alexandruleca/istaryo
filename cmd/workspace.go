package cmd

import (
	"bufio"
	"bytes"
	"cmp"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/hunter/imprint/internal/output"
	"github.com/hunter/imprint/internal/platform"
	"github.com/hunter/imprint/internal/runner"
)

var workspaceNameRE = regexp.MustCompile(`^[a-z0-9][a-z0-9-]*$`)

type workspaceConfig struct {
	Active string   `json:"active"`
	Known  []string `json:"known"`
}

func readWorkspaceConfig(dataDir string) workspaceConfig {
	cfg, err := loadWorkspaceConfig(dataDir)
	if err != nil {
		return workspaceConfig{Active: "default", Known: []string{"default"}}
	}
	return cfg
}

// workspacesForChange reads the workspaces for a change, which must not
// overwrite a list Istaryo cannot read: that would drop every other
// workspace from it.
func workspacesForChange(dataDir string) workspaceConfig {
	cfg, err := loadWorkspaceConfig(dataDir)
	if err != nil {
		output.Fail(err.Error() + ". Istaryo will not overwrite it, since that would drop your other workspaces from the list. Fix the file, or delete it and switch to each workspace by name again: their memories stay on disk")
	}
	return cfg
}

func loadWorkspaceConfig(dataDir string) (workspaceConfig, error) {
	path := filepath.Join(dataDir, "workspace.json")
	raw, err := readShared(path)
	if errors.Is(err, fs.ErrNotExist) {
		return workspaceConfig{Active: "default", Known: []string{"default"}}, nil
	}
	if err != nil {
		return workspaceConfig{}, fmt.Errorf("cannot read %s: %w", path, err)
	}
	var cfg workspaceConfig
	if err := json.Unmarshal(raw, &cfg); err != nil {
		return workspaceConfig{}, fmt.Errorf("cannot read %s: %w", path, err)
	}
	if cfg.Active == "" {
		cfg.Active = "default"
	}
	if len(cfg.Known) == 0 {
		cfg.Known = []string{"default"}
	}
	return cfg, nil
}

// readShared reads a file that another process may be replacing. Windows
// meanwhile refuses to open it, or finds no file by that name: neither says
// anything about what it holds, so look again.
func readShared(path string) ([]byte, error) {
	until, missing := time.Now().Add(500*time.Millisecond), 0
	for {
		raw, err := os.ReadFile(path)
		if err == nil || runtime.GOOS != "windows" {
			return raw, err
		}
		if errors.Is(err, fs.ErrNotExist) {
			if missing++; missing > 5 {
				return nil, err
			}
			continue
		}
		if time.Now().After(until) {
			return nil, err
		}
		time.Sleep(5 * time.Millisecond)
	}
}

// replaceShared puts content in the place of a file that others read, whole:
// a reader sees the old list or the new one. Windows refuses while one of
// them has it open, which lasts a moment.
func replaceShared(path string, content []byte) error {
	made, err := os.CreateTemp(filepath.Dir(path), "*.tmp")
	if err != nil {
		return err
	}
	defer os.Remove(made.Name())
	_, err = made.Write(content)
	if closed := made.Close(); err == nil {
		err = closed
	}
	if err != nil {
		return err
	}
	for until := time.Now().Add(2 * time.Second); ; time.Sleep(10 * time.Millisecond) {
		if err = os.Rename(made.Name(), path); err == nil || runtime.GOOS != "windows" || time.Now().After(until) {
			return err
		}
	}
}

func writeWorkspaceConfig(dataDir string, cfg workspaceConfig) error {
	path := filepath.Join(dataDir, "workspace.json")
	raw, err := json.MarshalIndent(cfg, "", "  ")
	if err != nil {
		return err
	}
	return replaceShared(path, append(raw, '\n'))
}

func validateWorkspaceName(name string) error {
	if name == "" {
		return fmt.Errorf("name cannot be empty")
	}
	if len(name) > 40 {
		return fmt.Errorf("name too long (max 40)")
	}
	if !workspaceNameRE.MatchString(name) {
		return fmt.Errorf("must be lowercase alphanumeric + hyphens, start with letter/digit")
	}
	return nil
}

func collectionName(workspace string) string {
	if workspace == "default" {
		return "memories"
	}
	return "memories_" + workspace
}

// Workspace dispatches workspace subcommands.
//
//	imprint workspace              — list
//	imprint workspace list         — list
//	imprint workspace switch <n>   — switch (create if new)
//	imprint workspace <n>          — switch to a workspace that exists
//	imprint workspace delete <n>   — delete a workspace with its chats (--force: without asking)
//	imprint workspace use [<n>]    — this folder's workspace (ADR 0072)
//	imprint workspace access       — which workspaces use which (ADR 0641)
func Workspace(args []string) {
	projectDir := platform.FindProjectDir()
	dataDir := platform.DataDir(projectDir)

	if len(args) == 0 {
		workspaceList(dataDir)
		return
	}

	switch args[0] {
	case "map":
		runWorkspacePolicy(append([]string{"map"}, args[1:]...), false)
	case "roots", "exclusions":
		action := args[0]
		tail := args[1:]
		if len(tail) > 0 && (tail[0] == "add" || tail[0] == "remove" || tail[0] == "restore") {
			action, tail = tail[0], tail[1:]
		}
		runWorkspacePolicy(append([]string{action}, tail...), false)
	case "list":
		workspaceList(dataDir)
	case "use":
		workspaceUse(projectDir, dataDir, args[1:])
	case "access":
		workspaceAccess(projectDir, dataDir, args[1:])
	case "delete":
		name, force, err := parseWorkspaceDelete(args[1:])
		if err != nil {
			output.Fail(err.Error())
		}
		workspaceDelete(projectDir, dataDir, name, force, os.Stdin)
	default:
		name, err := switchTarget(args, readWorkspaceConfig(dataDir).Known)
		if err != nil {
			output.Fail(err.Error())
		}
		workspaceSwitch(dataDir, name)
	}
}

// switchTarget is the workspace `workspace switch <name>` or the short
// `workspace <name>` asks for. Only the long form may name a new one: a
// mistyped command would otherwise create a workspace of that name and make
// it the active one.
func switchTarget(args, known []string) (string, error) {
	if args[0] == "switch" {
		if len(args) != 2 {
			return "", errors.New("usage: istaryo workspace switch <name>")
		}
		return args[1], nil
	}
	if !slices.Contains(known, args[0]) {
		return "", fmt.Errorf("%q is neither a workspace on this device nor a command, so nothing changed.\n"+
			"  Commands: list, use, switch, delete, access, map, roots, exclusions\n"+
			"  To create a workspace: istaryo workspace switch <name>", args[0])
	}
	if len(args) != 1 {
		return "", fmt.Errorf("unexpected %q after the workspace's name; usage: istaryo workspace switch <name>", args[1])
	}
	return args[0], nil
}

func workspaceList(dataDir string) {
	cfg := readWorkspaceConfig(dataDir)
	fmt.Println()
	output.Header("Workspaces")
	fmt.Println()
	for _, ws := range cfg.Known {
		if ws == cfg.Active {
			fmt.Printf("  %s (active)\n", ws)
		} else {
			fmt.Printf("  %s\n", ws)
		}
	}
	fmt.Println()
}

func workspaceSwitch(dataDir string, name string) {
	if err := validateWorkspaceName(name); err != nil {
		output.Fail("invalid workspace name: " + err.Error())
	}

	cfg := workspacesForChange(dataDir)
	cfg.Active = name

	// Add to known if new
	found := false
	for _, ws := range cfg.Known {
		if ws == name {
			found = true
			break
		}
	}
	if !found {
		cfg.Known = append(cfg.Known, name)
	}

	if err := writeWorkspaceConfig(dataDir, cfg); err != nil {
		output.Fail("failed to write config: " + err.Error())
	}

	if found {
		output.Success("switched to workspace: " + name)
	} else {
		output.Success("created and switched to workspace: " + name)
	}
}

// workspaceRemoval runs a step of imprint.workspace_removal and returns the
// lines it printed. A step that fails ends the command with what it said and
// what that means.
func workspaceRemoval(projectDir, dataDir, failed string, step ...string) []string {
	out, err := runner.PythonOutput(platform.VenvPython(projectDir),
		[]string{"PYTHONPATH=" + projectDir, "IMPRINT_DATA_DIR=" + dataDir}, append([]string{"-m", "imprint.workspace_removal"}, step...)...)
	if err != nil {
		if out != "" {
			output.Info(out)
		}
		output.Fail(failed + ": " + err.Error())
	}
	if out == "" {
		return nil
	}
	return strings.Split(out, "\n")
}

// stillThere is what a step of a delete that failed means: the workspace is
// listed until all of it is gone, so that none of its name finds the rest.
func stillThere(name string) string {
	return "the workspace '" + name + "' was not deleted completely, and stays. Solve that, then run the command again"
}

// removeWorkspaceConnectors signs a workspace's connectors out before its data
// goes: a new workspace of the same name must not inherit an account.
func removeWorkspaceConnectors(projectDir, dataDir, name string) {
	if !platform.FileExists(filepath.Join(dataDir, "connectors.json")) {
		return
	}
	for _, connector := range workspaceRemoval(projectDir, dataDir, stillThere(name), "connectors", name) {
		output.Success("removed the connector " + connector)
	}
}

// deleteMemories deletes a workspace's collection and the redacted sources
// kept for it. When they stay the command ends with why, and with failed.
func deleteMemories(projectDir, dataDir, workspace, failed string) {
	coll := collectionName(workspace)
	output.Info("deleting collection: " + coll)
	out, err := runner.PythonOutput(platform.VenvPython(projectDir), []string{"PYTHONPATH=" + projectDir, "IMPRINT_DATA_DIR=" + dataDir},
		"-c", fmt.Sprintf(`
from imprint import qdrant_runner, source_snapshots
source_snapshots.remove(workspace=%q)
c = qdrant_runner.client(timeout=60)
if c.collection_exists(%q):
    c.delete_collection(%q)
`, workspace, coll, coll))
	if err != nil {
		why := out[strings.LastIndex(out, "\n")+1:] // the error itself, below its traceback
		output.Fail(failed + ". Its memories could not be deleted: " + cmp.Or(why, err.Error()))
	}
	output.Success("removed collection " + coll)
}

// heldWorkspace is what a delete takes and no wipe does, and why the
// workspace cannot be deleted now (imprint/workspace_removal.py held).
type heldWorkspace struct {
	Chats    *int   `json:"chats"`
	Sessions int    `json:"sessions"`
	Running  string `json:"running"`
}

// goes says what deleting the workspace takes and what stays.
func (held heldWorkspace) goes(name string) string {
	chats, files := "its chats", ", and the files attached to them"
	if held.Chats != nil {
		chats = counted(*held.Chats, "chat")
		switch *held.Chats {
		case 0:
			files = ""
		case 1:
			files = ", and the files attached to it"
		}
	}
	return "this permanently deletes the workspace '" + name + "' and what this device keeps for it:\n" +
		"    its memories, facts, Board of Tasks, Notes and Artifacts\n" +
		"    " + chats + files + "\n" +
		"    " + counted(held.Sessions, "agent session") + " of the Agents page\n" +
		"    the messages and files you sent to its agents\n" +
		"    its connectors, which are signed out, its approved folders and its settings\n" +
		"    its pairings: a paired device keeps its own copy of the workspace\n" +
		"  It keeps your recordings, reminders, core memories, skills and answers to agents, and the history of agents and jobs."
}

func counted(n int, what string) string {
	switch n {
	case 0:
		return "no " + what + "s"
	case 1:
		return "1 " + what
	}
	return strconv.Itoa(n) + " " + what + "s"
}

// confirmed asks for the workspace's name. No answer at all is a script
// without --force, which must not take the workspace for deleted.
func confirmed(name string, in io.Reader) bool {
	fmt.Printf("type the workspace's name, %s, to delete it: ", name)
	answer, err := bufio.NewReader(in).ReadString('\n')
	answer = strings.TrimSpace(answer)
	if err != nil && answer == "" {
		fmt.Println()
		output.Fail("nothing was deleted: confirm it on a terminal, or add --force")
	}
	return answer == name
}

func parseWorkspaceDelete(args []string) (name string, force bool, err error) {
	for _, arg := range args {
		switch {
		case arg == "--force" || arg == "-f":
			force = true
		case name != "" || strings.HasPrefix(arg, "-"):
			return "", false, errors.New("usage: istaryo workspace delete <name> [--force]")
		default:
			name = arg
		}
	}
	if name == "" {
		return "", false, errors.New("usage: istaryo workspace delete <name> [--force]")
	}
	// The name becomes that of files and folders to delete.
	if err := validateWorkspaceName(name); err != nil {
		return "", false, fmt.Errorf("invalid workspace name: %w", err)
	}
	return name, force, nil
}

// workspaceDelete deletes a workspace with everything a later one of its
// name would find, its chats with it (ADR 0704). It leaves the list last.
func workspaceDelete(projectDir, dataDir, name string, force bool, in io.Reader) {
	if name == "default" {
		output.Fail("cannot delete the default workspace — use 'istaryo wipe' instead")
	}

	cfg := workspacesForChange(dataDir)
	if name == cfg.Active {
		output.Fail("cannot delete the active workspace — switch to a different workspace first")
	}
	if !slices.Contains(cfg.Known, name) {
		output.Fail("workspace not found: " + name)
	}
	if !platform.FileExists(platform.VenvPython(projectDir)) {
		output.Fail("cannot delete a workspace without the Python runtime; run istaryo bootstrap and retry")
	}

	var held heldWorkspace
	said := workspaceRemoval(projectDir, dataDir, "could not look at the workspace, and nothing was deleted", "look", name)
	if len(said) == 0 || json.Unmarshal([]byte(said[len(said)-1]), &held) != nil {
		output.Fail("could not look at the workspace, and nothing was deleted: " + strings.Join(said, "\n"))
	}
	if held.Running != "" {
		output.Fail("nothing was deleted: " + held.Running)
	}
	fmt.Println()
	output.Warn(held.goes(name))
	fmt.Println()
	if !force && !confirmed(name, in) {
		output.Info("aborted: nothing was deleted")
		return
	}

	// The step the person may have to repeat comes first.
	removeWorkspaceConnectors(projectDir, dataDir, name)

	// Before any data goes: a sync of this workspace must not run meanwhile.
	if platform.FileExists(filepath.Join(dataDir, "sync-pairs.sqlite3")) {
		for _, host := range workspaceRemoval(projectDir, dataDir, stillThere(name), "unpair", name) {
			output.Success("no longer syncs with " + host + ", which keeps its copy and drops the pairing when both next connect")
		}
	}

	deleteMemories(projectDir, dataDir, name, stillThere(name))
	for _, line := range workspaceRemoval(projectDir, dataDir, stillThere(name), "delete", name) {
		output.Success(line)
	}

	fmt.Println()
	output.Success("workspace '" + name + "' deleted")
}

// directoryWorkspace is `cli_workspace resolve`: the workspace a command
// acting on a directory uses, and why (ADR 0072).
type directoryWorkspace struct {
	Workspace string `json:"workspace"`
	Reason    string `json:"reason"`
	Why       string `json:"why"`
	Project   string `json:"project"`
	File      string `json:"file"`
	Proposal  string `json:"proposal"`
	Note      string `json:"note"`
}

// workspacePython runs `python -m imprint.cli_workspace args...` in the
// current directory and returns its standard output. A failure carries the
// message it printed.
func workspacePython(projectDir, dataDir string, args ...string) ([]byte, error) {
	python := platform.VenvPython(projectDir)
	if !platform.FileExists(python) {
		return nil, errors.New("Python venv not found — run 'istaryo setup' first")
	}
	child := runner.Python(python, append([]string{"-m", "imprint.cli_workspace"}, args...),
		"PYTHONPATH="+projectDir, "IMPRINT_DATA_DIR="+dataDir)
	var stderr bytes.Buffer
	child.Stderr = &stderr
	out, err := child.Output()
	if err != nil {
		if message := strings.TrimSpace(stderr.String()); message != "" {
			return nil, errors.New(message)
		}
		return nil, err
	}
	return out, nil
}

func resolveWorkspace(projectDir, dataDir, dir string) (directoryWorkspace, error) {
	var ws directoryWorkspace
	out, err := workspacePython(projectDir, dataDir, "resolve", dir)
	if err == nil {
		err = json.Unmarshal(out, &ws)
	}
	return ws, err
}

// pinDirectoryWorkspace pins the workspace of a command that acts on dir:
// IMPRINT_WORKSPACE when set, else dir's own (its approved project file or
// root), else the active one. It says which and why.
func pinDirectoryWorkspace(projectDir, dataDir, dir string) {
	ws, err := resolveWorkspace(projectDir, dataDir, dir)
	if err != nil {
		output.Fail("Could not resolve the workspace for " + dir + ": " + err.Error())
	}
	if ws.Note != "" {
		output.Warn(ws.Note)
	}
	if ws.Proposal != "" && ws.Proposal != ws.Workspace && ws.Reason != "env" {
		output.Warn(ws.File + " asks for workspace " + ws.Proposal + ", which this device has not approved for it. " +
			"Run `istaryo workspace use " + ws.Proposal + "` there to approve it.")
	}
	output.Info("Workspace: " + ws.Workspace + " (" + ws.Why + ")")
	if err := os.Setenv("IMPRINT_WORKSPACE", ws.Workspace); err != nil {
		output.Fail(err.Error())
	}
}

const workspaceUseUsage = "usage: istaryo workspace use [<name>] [--allow-overlap]\n" +
	"  Without a name, run it in a terminal to pick a workspace."

// parseWorkspaceUse reads `workspace use` arguments. Without a name the
// user picks one, which needs a terminal.
func parseWorkspaceUse(args []string, terminal bool) (name string, allowOverlap bool, err error) {
	for _, arg := range args {
		switch {
		case arg == "--allow-overlap":
			allowOverlap = true
		case strings.HasPrefix(arg, "-") || name != "":
			return "", false, errors.New(workspaceUseUsage)
		default:
			name = arg
		}
	}
	if name == "" && !terminal {
		return "", false, errors.New(workspaceUseUsage)
	}
	if name != "" {
		if err := validateWorkspaceName(name); err != nil {
			return "", false, errors.New("invalid workspace name: " + err.Error())
		}
	}
	return name, allowOverlap, nil
}

// workspaceUse makes this folder's project use a workspace on this device:
// it creates the workspace if new, approves the project folder as one of its
// roots and writes .imprint/workspace.json there. The project folder is the
// one holding a project file, else the git repository's root, else this one.
// The global active workspace is unchanged; git is left to the user.
func workspaceUse(projectDir, dataDir string, args []string) {
	name, allowOverlap, err := parseWorkspaceUse(args, stdinIsTerminal())
	if err != nil {
		output.Fail(err.Error())
	}
	if name == "" {
		cwd, err := os.Getwd()
		if err != nil {
			output.Fail(err.Error())
		}
		here, err := resolveWorkspace(projectDir, dataDir, cwd)
		if err != nil {
			output.Fail("Could not resolve this folder's workspace: " + err.Error())
		}
		if here.Project != "" {
			cwd = here.Project
		}
		name, err = pickWorkspace(readWorkspaceConfig(dataDir).Known, here, cwd, os.Stdin, os.Stdout)
		if err != nil {
			output.Fail(err.Error())
		}
	}
	use := []string{"use", name}
	if allowOverlap {
		use = append(use, "--allow-overlap")
	}
	out, err := workspacePython(projectDir, dataDir, use...)
	if err != nil {
		output.Fail(err.Error())
	}
	var result struct {
		Workspace string   `json:"workspace"`
		Created   bool     `json:"created"`
		Project   string   `json:"project"`
		File      string   `json:"file"`
		RootAdded bool     `json:"root_added"`
		Overlaps  []string `json:"overlaps"`
	}
	if err := json.Unmarshal(out, &result); err != nil {
		output.Fail("Unexpected answer from imprint.cli_workspace: " + err.Error())
	}
	created := ""
	if result.Created {
		created = " (created)"
	}
	output.Success(result.Project + " now uses workspace " + result.Workspace + created + ".")
	if result.RootAdded {
		output.Info("Approved " + result.Project + " as a root of " + result.Workspace + ".")
	}
	if len(result.Overlaps) > 0 {
		output.Info("Shared with " + strings.Join(result.Overlaps, ", ") + ".")
	}
	output.Info("Wrote " + result.File + ". Committing it, or ignoring it in git, is your choice.")
	output.Info("Agent sessions started here use " + result.Workspace + "; `istaryo workspace switch` still selects the global one.")
}

// pickWorkspace asks which workspace the project at dir should use: one of
// this device's workspaces, the one its project file asks for, or a new name.
func pickWorkspace(known []string, here directoryWorkspace, dir string, in io.Reader, out io.Writer) (string, error) {
	options := append([]string(nil), known...)
	if here.Proposal != "" && !slices.Contains(options, here.Proposal) {
		options = append(options, here.Proposal)
	}
	fmt.Fprintf(out, "Which workspace should %s use?\n", dir)
	for i, ws := range options {
		var notes []string
		if ws == here.Workspace {
			notes = append(notes, "now: "+here.Why)
		}
		if ws == here.Proposal {
			notes = append(notes, "asked for by "+here.File)
		}
		if !slices.Contains(known, ws) {
			notes = append(notes, "new")
		}
		line := fmt.Sprintf("  %d) %s", i+1, ws)
		if len(notes) > 0 {
			line += " (" + strings.Join(notes, "; ") + ")"
		}
		fmt.Fprintln(out, line)
	}
	fmt.Fprintln(out, "  n) a new workspace")
	reader := bufio.NewReader(in)
	ask := func(prompt string) (string, error) {
		fmt.Fprint(out, prompt)
		line, err := reader.ReadString('\n')
		if err != nil && (err != io.EOF || line == "") {
			return "", errors.New("no workspace chosen")
		}
		return strings.TrimSpace(line), nil
	}
	for {
		choice, err := ask(fmt.Sprintf("Choose 1-%d or n: ", len(options)))
		if err != nil {
			return "", err
		}
		if index, err := strconv.Atoi(choice); err == nil && index >= 1 && index <= len(options) {
			return options[index-1], nil
		}
		if strings.EqualFold(choice, "n") {
			for {
				name, err := ask("New workspace name: ")
				if err != nil {
					return "", err
				}
				if err := validateWorkspaceName(name); err != nil {
					fmt.Fprintln(out, "  "+err.Error())
					continue
				}
				return name, nil
			}
		}
		fmt.Fprintln(out, "  Enter a number from the list, or n.")
	}
}
