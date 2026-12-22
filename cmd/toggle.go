package cmd

import (
	"context"
	"fmt"

	"github.com/hunter/imprint/internal/output"
	"github.com/hunter/imprint/internal/platform"
	"github.com/hunter/imprint/internal/runner"
)

// Disable disconnects all managed clients while preserving runtime and memories.
func Disable(args []string) {
	if len(args) != 0 {
		output.Fail("Usage: istaryo disable")
	}
	if err := disable(context.Background(), platform.FindProjectDir()); err != nil {
		output.Fail(err.Error())
	}
	output.Success("Disabled Istaryo. Runtime and memories preserved; run istaryo enable to reconnect.")
}

// Client cleanup must succeed even on uninstall. Only the Python stop can
// fall back to uninstall's independent check of every owned process.
func disable(ctx context.Context, project string) error {
	if err := disconnectClientsContext(ctx, clients, project); err != nil {
		output.Fail("Cleanup incomplete; runtime preserved for retry: " + err.Error())
	}
	uiStop(nil)
	python := platform.VenvPython(project)
	if platform.FileExists(python) {
		child := runner.PythonContext(ctx, python, []string{"-c", `from imprint import qdrant_runner as q; q.stop()`},
			"PYTHONPATH="+project, "IMPRINT_DATA_DIR="+platform.DataDir(project))
		if out, err := child.CombinedOutput(); err != nil {
			return fmt.Errorf("Could not stop Qdrant: %w: %s", err, out)
		}
	}
	return nil
}

// Enable re-runs setup — idempotent install path that re-registers the MCP
// server, re-installs hooks, ensures venv + data dir, and starts Qdrant.
func Enable(args []string) {
	target := "all"
	if len(args) > 0 {
		target = args[0]
	}

	fmt.Println()
	output.Header("═══ Enabling Istaryo ═══")
	fmt.Printf("  Target: %s\n", target)
	fmt.Println()

	if !Setup(target) {
		output.Fail("unknown target: " + target + " (expected: " + ClientTargets() + ")")
	}

	// Pre-warm the Qdrant server so the next MCP call doesn't pay the
	// download/startup cost in the user's session.
	projectDir := platform.FindProjectDir()
	venvPython := platform.VenvPython(projectDir)
	dataDir := platform.DataDir(projectDir)
	if platform.FileExists(venvPython) {
		out, _ := runner.PythonOutput(venvPython,
			[]string{"PYTHONPATH=" + projectDir, "IMPRINT_DATA_DIR=" + dataDir},
			"-c", `from imprint import qdrant_runner as q; h,p=q.ensure_running(download_now=True); print(f'qdrant ready at {h}:{p}')`)
		output.Info(out)
	}

	fmt.Println()
	output.Header("═══ Enabled ═══")
	fmt.Println()
}
