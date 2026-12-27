package cmd

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"slices"

	"github.com/hunter/imprint/internal/output"
	"github.com/hunter/imprint/internal/platform"
	"github.com/hunter/imprint/internal/queuelock"
	"github.com/hunter/imprint/internal/runner"
)

// Learn indexes the conversations of every client store Imprint is
// integrated with: this computer's Claude Code transcripts and auto-memory
// files, Codex sessions, Cursor agent conversations and Cline sessions, and
// those of each profile registered for WSL (ADR 0037, ADR 0052, ADR 0056).
// The clients table names the stores (client.store, client.wslStore). With --desktop it also scans the user's Downloads folder(s) for
// Claude Desktop / ChatGPT Desktop export zips and ingests them. Separated from ingest so project file indexing doesn't
// re-process sessions.
//
//	imprint learn              # coding-client conversations, auto-memory files
//	imprint learn --desktop    # also index new desktop-app export zips
//	imprint learn --watch      # poll-loop the desktop scanner (implies --desktop)
//	imprint learn --path DIR   # add an extra scan root (repeatable)
//	imprint learn --folders    # list the folders conversations were held in
//	imprint learn --choose     # choose the only folders to learn from
func Learn(args []string) {
	if len(args) == 1 && isFolderChoice(args[0]) {
		learnFolderChoice(args[0])
		return
	}
	args, run := queueOptions("learn", args)
	if !run {
		return
	}
	projectDir := platform.FindProjectDir()
	venvPython := platform.VenvPython(projectDir)
	dataDir := platform.DataDir(projectDir)
	pinWorkspace(dataDir)

	if !platform.FileExists(venvPython) {
		output.Fail("Python venv not found — run 'istaryo setup' first")
	}

	repair := slices.Contains(args, "--repair-worktrees")
	if repair {
		for _, arg := range args {
			if arg != "--repair-worktrees" && arg != "--apply" {
				output.Fail("Use istaryo learn --repair-worktrees [--apply]")
			}
		}
	} else if slices.Contains(args, "--apply") {
		output.Fail("--apply requires --repair-worktrees")
	}
	var lock *queuelock.Handle
	if repair {
		var err error
		lock, err = queuelock.TryAcquire(dataDir, "learn")
		if err != nil {
			output.Fail(err.Error())
		}
	} else {
		lock = acquireOrEnqueue(dataDir, "learn", queueArgs(args, false, []string{"--path"}, []string{"--interval"}))
	}
	defer lock.Release()

	// Learn reads the clients' own stores, so it needs no approved root. Each
	// conversation's recorded cwd decides whether it belongs to this workspace
	// (workspace_policy.transcript_allowed, ADR 0034).
	envVars := []string{
		"PYTHONPATH=" + projectDir,
		"IMPRINT_DATA_DIR=" + dataDir,
	}

	desktop := false
	watch := false
	var passThrough []string
	for i := 0; i < len(args); i++ {
		switch args[i] {
		case "--desktop":
			desktop = true
		case "--watch":
			desktop = true
			watch = true
			passThrough = append(passThrough, "--watch")
		case "--interval":
			if i+1 < len(args) {
				passThrough = append(passThrough, "--interval", args[i+1])
				i++
			}
		case "--path":
			if i+1 < len(args) {
				passThrough = append(passThrough, "--path", args[i+1])
				i++
			}
		}
	}

	fmt.Println()
	output.Header("═══ Istaryo Learn ═══")
	fmt.Println()

	// Normal learning reads the client stores. --desktop is additive: on top of them,
	// also scan Downloads for Claude Desktop / ChatGPT Desktop export zips.
	groups, notLearned := learnStores(projectDir)
	if repair {
		repairWorktreeConversations(venvPython, envVars, args, groups, notLearned)
		return
	}
	steps := len(groups)
	if desktop {
		steps++
	}

	for i, g := range groups {
		output.Info(fmt.Sprintf("Step %d/%d: Learning conversations on %s...", i+1, steps, g.label))
		cmd := runner.Python(venvPython, g.learnArgs(), append(envVars, g.pathContext()...)...)
		cmd.Stdout = os.Stdout
		cmd.Stderr = os.Stderr
		cmd.Stdin = os.Stdin
		if err := cmd.Run(); err != nil {
			notLearned = append(notLearned, fmt.Sprintf("%s: %v", g.label, err))
		}
		fmt.Println()
	}

	if desktop {
		label := fmt.Sprintf("Step %d/%d: Scanning Downloads for Claude Desktop / ChatGPT Desktop exports", steps, steps)
		if watch {
			label = fmt.Sprintf("Step %d/%d: Watching Downloads for Claude Desktop / ChatGPT Desktop exports", steps, steps)
		}
		output.Info(label)
		cmdArgs := append([]string{"-m", "imprint.cli_desktop_learn"}, passThrough...)
		cmd := runner.Python(venvPython, cmdArgs, envVars...)
		cmd.Stdout = os.Stdout
		cmd.Stderr = os.Stderr
		cmd.Stdin = os.Stdin
		if err := cmd.Run(); err != nil {
			output.Fail("Desktop learning failed: " + err.Error())
		}
		fmt.Println()
	}

	fmt.Println()
	output.Header("═══ Learn Complete ═══")
	// A store that cannot be reached does not stop the others; say which
	// conversations this run did not learn.
	for _, problem := range notLearned {
		output.Warn("Not learned: " + problem)
	}

	runPython(venvPython, envVars, `
from imprint import vectorstore as vs
s = vs.status()
print(f"  Total memories: {s['total_memories']}")
for p, c in sorted(s['by_project'].items(), key=lambda x: -x[1]):
    print(f"    {p}: {c}")
`)
	fmt.Println()
}

func isFolderChoice(arg string) bool { return arg == "--folders" || arg == "--choose" }

// learnFolderChoice lists the folders the conversations of this computer and its
// WSL profiles were held in, or lets the person choose the only ones to learn from (ADR 0639). It
// learns nothing, so it takes no lock and cannot be queued.
func learnFolderChoice(option string) {
	projectDir := platform.FindProjectDir()
	venvPython, dataDir := platform.VenvPython(projectDir), platform.DataDir(projectDir)
	if !platform.FileExists(venvPython) {
		output.Fail("Python venv not found — run 'istaryo setup' first")
	}
	env := []string{"PYTHONPATH=" + projectDir, "IMPRINT_DATA_DIR=" + dataDir}
	groups, problems := learnStores(projectDir)
	held := []json.RawMessage{}
	for _, group := range groups {
		// Each in its own path context: a WSL conversation names Linux folders.
		child := runner.Python(venvPython, append(group.learnArgs(), "--held-folders"), append(env, group.pathContext()...)...)
		child.Stderr = os.Stderr
		rows, err := child.Output()
		if err != nil {
			problems = append(problems, fmt.Sprintf("%s: %v", group.label, err))
			continue
		}
		held = append(held, json.RawMessage(rows))
	}
	for _, problem := range problems {
		output.Warn("Not listed: " + problem)
	}
	if err := showHeldFolders(venvPython, env, held, option); err != nil {
		output.Fail("Could not list the folders: " + err.Error())
	}
}

// showHeldFolders lists the folders of all stores together, or lets the person
// choose among them. They go through a file, since the answer is on standard input.
func showHeldFolders(python string, env []string, held []json.RawMessage, option string) error {
	rows, err := json.Marshal(held)
	if err != nil {
		return err
	}
	file, err := os.CreateTemp("", "istaryo-folders-*.json")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	_, err = file.Write(rows)
	if err := errors.Join(err, file.Close()); err != nil {
		return err
	}
	child := runner.Python(python, []string{"-m", "imprint.cli_conversations", "--held", file.Name(), option}, env...)
	child.Stdin, child.Stdout, child.Stderr = os.Stdin, os.Stdout, os.Stderr
	return child.Run()
}

// Gather the working-directory evidence in each client's path context before
// letting the repair move any memory. Conflicting source keys across contexts
// can then be detected together, and an unreadable store stops the apply.
func repairWorktreeConversations(python string, env, args []string, groups []conversationStores, problems []string) {
	evidence := make([]json.RawMessage, 0, len(groups))
	for _, group := range groups {
		output.Info("Checking worktree conversations on " + group.label + "...")
		command := runner.Python(python, append(group.learnArgs(), "--worktree-evidence"), append(env, group.pathContext()...)...)
		command.Stderr = os.Stderr
		data, err := command.Output()
		if err != nil {
			problems = append(problems, fmt.Sprintf("%s: %v", group.label, err))
			continue
		}
		evidence = append(evidence, json.RawMessage(data))
	}
	if len(problems) > 0 {
		for _, problem := range problems {
			output.Warn("Not checked: " + problem)
		}
		output.Fail("Could not check every configured conversation store")
		return
	}
	data, err := json.Marshal(evidence)
	if err != nil {
		output.Fail("Could not read conversation evidence: " + err.Error())
		return
	}
	child := runner.Python(python, append([]string{"-m", "imprint.cli_conversations"}, args...), env...)
	child.Stdin = bytes.NewReader(data)
	child.Stdout, child.Stderr = os.Stdout, os.Stderr
	if err := child.Run(); err != nil {
		output.Fail("Worktree conversation repair failed: " + err.Error())
	}
}

// conversationStores are client stores that share one path context.
type conversationStores struct {
	label        string
	distribution string      // WSL distribution; empty for this computer
	user         string      // registered Linux user; empty for the default
	home         string      // that user's home directory; empty for this computer
	mounts       string      // its Windows drive mounts (wslDriveMounts)
	stores       [][2]string // client name, store directory
}

func (g conversationStores) learnArgs() []string {
	args := []string{"-m", "imprint.cli_conversations"}
	for _, store := range g.stores {
		args = append(args, "--store", store[0], store[1])
	}
	return args
}

// pathContext is the context the WSL bridge gives a distribution's hooks: a
// WSL profile's directories and recorded cwds are Linux paths, translated by
// imprint.wsl_paths exactly as for that distribution's Stop hook (ADR 0026),
// and its home bounds the search for project files (ADR 0072).
// This computer's stores state an empty context, so a learn started through
// the bridge does not apply its caller's distribution to them.
func (g conversationStores) pathContext() []string {
	return []string{"IMPRINT_WSL_DISTRO=" + g.distribution, "IMPRINT_WSL_MOUNTS=" + g.mounts, "IMPRINT_WSL_HOME=" + g.home}
}

// localStores are this computer's conversations of the clients in scope.
func localStores(scope installScope) [][2]string {
	var stores [][2]string
	for _, c := range clients {
		if c.store != nil && scope.allows(c.name) {
			stores = append(stores, [2]string{c.name, c.store()})
		}
	}
	return stores
}

// learnStores lists the client stores Imprint is integrated with: this
// computer's store of each client whose conversations are learned
// (client.store), then each profile registered for WSL with the store in the
// registered target's recorded directory (client.wslStore). Reading a
// distribution's mount table may start it, as WSL discovery does. A
// registration whose setup did not finish is skipped: Connected agents and
// the WSL profiles list report that profile disconnected, and its record
// only says what there is to remove. Registrations that cannot be learned
// are returned as problems instead of stopping the others.
func learnStores(project string) ([]conversationStores, []string) {
	scope := requireScope(project)
	groups := []conversationStores{{label: "this computer", stores: localStores(scope)}}
	records, err := readWSLRegistrations(project)
	if err != nil {
		return groups, []string{"WSL profiles: " + err.Error()}
	}
	var problems []string
	wsl := map[[2]string]int{}
	for _, r := range records {
		if r.Unfinished {
			continue // setup did not finish: the profile counts as disconnected, not as a store to learn
		}
		if !scope.allows(r.Target) {
			continue
		}
		dir, err := wslStoreDir(r.Profile, r.Target)
		if err != nil || !validDistro(r.Profile.Distribution) || !validLinuxPath(dir) {
			problems = append(problems, fmt.Sprintf("WSL %s %s: invalid saved WSL profile", r.Profile.Distribution, r.Target))
			continue
		}
		key := [2]string{r.Profile.Distribution, r.User}
		i, ok := wsl[key]
		if !ok {
			label := "WSL " + r.Profile.Distribution
			if r.User != "" {
				label += " (" + r.User + ")"
			}
			i = len(groups)
			wsl[key] = i
			groups = append(groups, conversationStores{label: label, distribution: r.Profile.Distribution, user: r.User, home: r.Profile.Home})
		}
		if store := [2]string{r.Target, dir}; !slices.Contains(groups[i].stores, store) {
			groups[i].stores = append(groups[i].stores, store)
		}
	}
	var reachable []conversationStores
	if len(groups[0].stores) > 0 { // none when the clients in scope keep no conversations here
		reachable = append(reachable, groups[0])
	}
	for _, g := range groups[1:] {
		mounts, err := runWSL(wslArgs(g.distribution, g.user, "sh", "-c", wslDriveMounts)...)
		if err != nil {
			problems = append(problems, fmt.Sprintf("%s is unavailable (%v)", g.label, err))
			continue
		}
		g.mounts = mounts
		reachable = append(reachable, g)
	}
	return reachable, problems
}
