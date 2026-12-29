package cmd

import (
	"bufio"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"

	"github.com/hunter/imprint/internal/output"
	"github.com/hunter/imprint/internal/platform"
	"github.com/hunter/imprint/internal/runner"
)

// Wipe destroys imprint data and restarts fresh.
//
//	imprint wipe                    — wipe active workspace
//	imprint wipe --workspace <name> — wipe a specific workspace
//	imprint wipe --all              — wipe the memories of all workspaces (wipedStores)
//	imprint wipe --force            — skip confirmation
func Wipe(args []string) {
	force, wipeAll, targetWorkspace, err := parseWipe(args)
	if err != nil {
		output.Fail(err.Error())
	}

	projectDir := platform.FindProjectDir()
	dataDir := platform.DataDir(projectDir)

	if !platform.DirExists(dataDir) {
		output.Info("no data directory found — nothing to wipe")
		return
	}

	if wipeAll {
		wipeEverything(projectDir, dataDir, force)
	} else {
		ws := targetWorkspace
		if ws == "" {
			// Read active workspace from config
			cfg := readWorkspaceConfig(dataDir)
			ws = cfg.Active
		}
		wipeSingleWorkspace(projectDir, dataDir, ws, force)
	}
}

func parseWipe(args []string) (force, all bool, workspace string, err error) {
	for i := 0; i < len(args); i++ {
		switch args[i] {
		case "--force", "-f":
			force = true
		case "--all":
			all = true
		case "--workspace", "-w":
			if i++; i == len(args) {
				return false, false, "", errors.New("--workspace requires a name")
			}
			workspace = args[i]
			// The name becomes that of files and a folder to delete: ".." would be the data folder itself.
			if err := validateWorkspaceName(workspace); err != nil {
				return false, false, "", fmt.Errorf("invalid workspace name: %w", err)
			}
		}
	}
	return force, all, workspace, nil
}

// wipeSingleWorkspace deletes a single workspace's collection + DB + WAL.
// Does NOT stop/restart Qdrant — other workspaces may be in use.
func wipeSingleWorkspace(projectDir, dataDir, workspace string, force bool) {
	coll := collectionName(workspace)

	fmt.Println()
	output.Warn(fmt.Sprintf("this will permanently delete workspace '%s' data:", workspace))
	fmt.Printf("    collection: %s\n", coll)
	for _, dbBase := range workspaceDatabases(workspace) {
		fmt.Printf("    %s/%s\n", dataDir, dbBase)
	}
	for _, folder := range workspaceFolders(workspace) {
		fmt.Printf("    %s/%s/\n", dataDir, filepath.ToSlash(folder))
	}
	for _, name := range workspaceFiles(workspace) {
		fmt.Printf("    %s/%s\n", dataDir, name)
	}
	fmt.Println("    Organize's proposals and the project links made from its memories")
	fmt.Println("  It keeps every chat with the files attached to it, the sessions of the Agents page, and the workspace's")
	fmt.Println("  connectors, pairings and approved folders.")
	if workspace != "default" {
		fmt.Printf("  To delete those too, delete the workspace: istaryo workspace delete %s\n", workspace)
	}
	fmt.Println()

	if !force {
		fmt.Print("type 'wipe' to confirm: ")
		reader := bufio.NewReader(os.Stdin)
		answer, _ := reader.ReadString('\n')
		answer = strings.TrimSpace(answer)
		if answer != "wipe" {
			output.Info("aborted")
			return
		}
	}

	// Delete Qdrant collection via API (no server restart needed)
	python := platform.FileExists(platform.VenvPython(projectDir))
	shared := slices.ContainsFunc([]string{"organize.sqlite3", "project-associations.sqlite3", "workspace-copies.sqlite3"},
		func(name string) bool { return platform.FileExists(filepath.Join(dataDir, name)) })
	if !python && (shared || platform.FileExists(filepath.Join(dataDir, "source-snapshots.sqlite3"))) {
		output.Fail("cannot wipe what other workspaces share a file with, such as source snapshots, without the Python runtime; " +
			"run istaryo bootstrap and retry")
	}
	again := "the workspace '" + workspace + "' was not wiped completely. Solve that, then run the command again"
	if python {
		deleteMemories(projectDir, dataDir, workspace, again)
	}
	if shared {
		workspaceRemoval(projectDir, dataDir, again, "wiped", workspace)
	}

	// Delete SQLite DB files: facts and the Board
	removeWorkspaceDatabases(dataDir, workspace)

	removeWorkspaceFiles(dataDir, workspace)

	fmt.Println()
	output.Success(fmt.Sprintf("workspace '%s' wiped", workspace))
}

// dataStore is something Istaryo keeps in the data folder: what it is, and
// the names it has there, as patterns.
type dataStore struct {
	what     string
	patterns []string
}

// wipedStores go with `wipe --all`: every workspace's memories, what was made
// from them or points at them, and what the person answered to agents. A new
// store belongs here or in keptStores, and in docs/workspaces.md.
var wipedStores = []dataStore{
	{"vector store", []string{"qdrant_storage", "qdrant_snapshots", "qdrant.pid", "qdrant.started"}},
	{"knowledge graphs", []string{"imprint_graph*.sqlite3*"}},
	{"Boards of Tasks", []string{"tasks*.sqlite3*"}},
	{"stored note journals", []string{"notes*.sqlite3*"}},
	{"the Notes you wrote", []string{"person_notes*.sqlite3*"}},
	{"Artifacts and their files", []string{"artifacts*.sqlite3*", "artifacts"}},
	{"write-ahead logs", []string{"wal*.jsonl"}},
	{"session state", []string{".sessions"}},
	{"redacted sources and chunk manifests", []string{"source-snapshots.sqlite3*"}},
	{"documents found to have no text", []string{"extraction-results.sqlite3*"}},
	{"conversations read from Grok and OpenCode", []string{"grok_sessions", "opencode_sessions"}},
	{"which chat exports were learned", []string{"desktop_exports_*.json"}},
	{"memories of an unfinished sync", []string{"sync-buffer.jsonl", "sync-*.jsonl.tmp"}},
	{"local project links and review decisions", []string{"project-associations.sqlite3*"}},
	{"Organize's proposals, and what it has read", []string{"organize.sqlite3*"}},
	{"lists of memories to copy to another workspace", []string{"workspace-copies.sqlite3*"}},
	{"your answers to agents' prompts and questions", []string{"person-decisions.sqlite3*"}},
	{"changes agents asked to make in a connector", []string{"connector-changes.sqlite3*"}},
	{"the list of workspaces, with the connectors, pairings, approved folders, exclusions and settings of every one but default",
		[]string{"workspace.json"}},
}

// keptStores stay with `wipe --all`; docs/workspaces.md says why.
var keptStores = []dataStore{
	{"every chat with the files attached to it, and sessions and files from the Agents page", []string{"chat*.sqlite3*", "chat*.attachments", "hosted", "message-files"}},
	{"recordings", []string{"recordings"}},
	{"core memories and guidelines", []string{"core-memories.sqlite3*"}},
	{"skills and personas", []string{"registry.sqlite3*"}},
	{"reminders", []string{"schedule.sqlite3*"}},
	{"bundles made with istaryo sync export", []string{"exports"}},
	{"connectors of the default workspace, and shared ones", []string{"connectors.json", "connector-secrets.json", "connector-calls.json"}},
	{"settings, keys, paired devices and browsers, and the default workspace's pairings and approved folders", []string{"config.json", "connections.json",
		"sync-pairs.sqlite3*", "browser-pairings.sqlite3*", "remote_controllers.sqlite3*", "link-name.sqlite3*", "workspace-policy.sqlite3*"}},
	{"which memories you deleted in the default workspace, so that sync does not bring them back", []string{"sync-deletions.sqlite3*"}},
	{"the history of agents, jobs and token use", []string{"agent_activity.sqlite3*", "usage.sqlite3*", "dispatch.sqlite3*", "dispatch",
		"queue.sqlite3*", "queue_logs", "prompts"}},
}

func (s dataStore) holds(name string) bool {
	return slices.ContainsFunc(s.patterns, func(pattern string) bool {
		matches, _ := filepath.Match(pattern, name)
		return matches
	})
}

// removeStore deletes what a store has in the data folder.
func removeStore(dataDir string, store dataStore) {
	entries, err := os.ReadDir(dataDir)
	if err != nil {
		output.Warn("failed to read " + dataDir + ": " + err.Error())
	}
	for _, entry := range entries {
		if store.holds(entry.Name()) {
			removeFromData(dataDir, entry.Name())
		}
	}
}

// removeFromData deletes a file or folder of the data folder, if it is there,
// and says so, or that it could not.
func removeFromData(dataDir, name string) {
	path := filepath.Join(dataDir, name)
	if _, err := os.Lstat(path); os.IsNotExist(err) {
		return
	}
	if err := os.RemoveAll(path); err != nil {
		output.Warn("failed to remove " + name + ": " + err.Error())
	} else {
		output.Success("removed " + name)
	}
}

// dropOtherWorkspaces ends the pairings of every workspace but default, and
// drops its approved folders, exclusions and settings: they are in stores
// that also hold the default workspace's, which stay.
func dropOtherWorkspaces(projectDir, dataDir string) {
	if !platform.FileExists(filepath.Join(dataDir, "sync-pairs.sqlite3")) && !platform.FileExists(filepath.Join(dataDir, "workspace-policy.sqlite3")) {
		return
	}
	if !platform.FileExists(platform.VenvPython(projectDir)) {
		if len(readWorkspaceConfig(dataDir).Known) > 1 {
			output.Fail("cannot drop the pairings and approved folders of your other workspaces without the Python runtime; " +
				"run istaryo bootstrap and retry")
		}
		return
	}
	for _, line := range workspaceRemoval(projectDir, dataDir, "no memories were wiped", "drop-others") {
		output.Success(line)
	}
}

// wipeEverything stops Qdrant, deletes wipedStores and starts Qdrant again.
func wipeEverything(projectDir, dataDir string, force bool) {
	fmt.Println()
	output.Warn("this will permanently delete the memories of all workspaces from " + dataDir + ":")
	for _, store := range wipedStores {
		fmt.Printf("    %s (%s)\n", store.what, strings.Join(store.patterns, ", "))
	}
	fmt.Println("  It keeps:")
	for _, store := range keptStores {
		fmt.Printf("    %s\n", store.what)
	}
	fmt.Println("  A workspace you make later with the name of one you have now shows its chats again.")
	fmt.Println("  To delete a workspace's chats too, delete it instead: istaryo workspace delete <name>")
	fmt.Println()

	if !force {
		fmt.Print("type 'wipe' to confirm: ")
		reader := bufio.NewReader(os.Stdin)
		answer, _ := reader.ReadString('\n')
		answer = strings.TrimSpace(answer)
		if answer != "wipe" {
			output.Info("aborted")
			return
		}
	}

	// Every workspace but default goes with workspace.json.
	for _, name := range readWorkspaceConfig(dataDir).Known {
		if name != "default" {
			removeWorkspaceConnectors(projectDir, dataDir, name)
		}
	}

	dropOtherWorkspaces(projectDir, dataDir)

	// Stop Qdrant before its files go
	venvPython := platform.VenvPython(projectDir)
	if platform.FileExists(venvPython) {
		envVars := []string{
			"PYTHONPATH=" + projectDir,
			"IMPRINT_DATA_DIR=" + dataDir,
		}
		output.Info("stopping Qdrant server...")
		runner.PythonOutput(venvPython, envVars,
			"-c", `from imprint import qdrant_runner as q; q.stop()`)
	}

	for _, store := range wipedStores {
		removeStore(dataDir, store)
	}

	// Restart Qdrant
	if platform.FileExists(venvPython) {
		envVars := []string{
			"PYTHONPATH=" + projectDir,
			"IMPRINT_DATA_DIR=" + dataDir,
		}
		output.Info("restarting Qdrant server...")
		out, err := runner.PythonOutput(venvPython, envVars,
			"-c", `from imprint import qdrant_runner as q; h,p=q.ensure_running(download_now=True); print(f"running at {h}:{p}")`)
		if err != nil {
			output.Warn("server restart failed: " + err.Error() + "\n" + out)
		} else {
			output.Success(out)
		}
	}

	fmt.Println()
	output.Success("wipe complete")
}
