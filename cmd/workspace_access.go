package cmd

import (
	"encoding/json"
	"errors"
	"fmt"
	"strings"

	"github.com/hunter/imprint/internal/output"
)

const workspaceAccessUsage = "usage: istaryo workspace access [<name> [--to LIST] [--from LIST]]\n" +
	"  --to LIST    the workspaces <name>'s sessions may use beside their own\n" +
	"  --from LIST  the workspaces whose sessions <name> lets in\n" +
	"  LIST is workspaces' names, all or none, and replaces what that side listed.\n" +
	"  They may read; add :write to a name, or to all, to let them change it too.\n" +
	"  A session uses another workspace only when both sides allow it."

// workspaceAccessReport is `cli_workspace access`: each workspace's two sides,
// what they come to, and the pairs only one side names (ADR 0641).
type workspaceAccessReport struct {
	Locked     bool `json:"locked"`
	Workspaces []struct {
		Name    string `json:"name"`
		Reaches string `json:"reaches"`
		Admits  string `json:"admits"`
	} `json:"workspaces"`
	Allowed []struct {
		From   string `json:"from"`
		To     string `json:"to"`
		Level  string `json:"level"`
		HeldBy string `json:"held_by"`
	} `json:"allowed"`
	Waiting []struct {
		From    string `json:"from"`
		To      string `json:"to"`
		Level   string `json:"level"`
		Missing string `json:"missing"`
		Command string `json:"command"`
	} `json:"waiting"`
}

// parseWorkspaceAccess turns the arguments into cli_workspace's. A list may
// come in several arguments: PowerShell splits a,b into two.
func parseWorkspaceAccess(args []string) ([]string, error) {
	usage := errors.New(workspaceAccessUsage)
	if len(args) == 0 {
		return []string{"access"}, nil
	}
	if strings.HasPrefix(args[0], "-") {
		return nil, usage
	}
	if err := validateWorkspaceName(args[0]); err != nil {
		return nil, errors.New("invalid workspace name: " + err.Error())
	}
	lists := map[string][]string{}
	option := ""
	for _, arg := range args[1:] {
		if strings.HasPrefix(arg, "-") {
			name, value, inline := strings.Cut(arg, "=")
			if _, again := lists[name]; again || name != "--to" && name != "--from" {
				return nil, usage
			}
			option, lists[name] = name, nil
			if !inline {
				continue
			}
			arg = value
		}
		if option == "" {
			return nil, usage
		}
		lists[option] = append(lists[option], arg)
	}
	call := []string{"access", args[0]}
	for _, name := range []string{"--to", "--from"} {
		if values, given := lists[name]; given {
			if len(values) == 0 {
				return nil, usage
			}
			call = append(call, name+"="+strings.Join(values, ","))
		}
	}
	return call, nil
}

func workspaceAccess(projectDir, dataDir string, args []string) {
	call, err := parseWorkspaceAccess(args)
	if err != nil {
		output.Fail(err.Error())
	}
	out, err := workspacePython(projectDir, dataDir, call...)
	if err != nil {
		output.Fail(err.Error())
	}
	var report workspaceAccessReport
	if err := json.Unmarshal(out, &report); err != nil {
		output.Fail("Unexpected answer from imprint.cli_workspace: " + err.Error())
	}
	fmt.Print(report.text())
	if !report.Locked {
		output.Warn("Workspaces are not locked, so this changes nothing yet: any session may use any workspace. " +
			"Lock them with `istaryo config set workspace.locked true`.")
	}
}

func (r workspaceAccessReport) text() string {
	var b strings.Builder
	side := func(list string) string {
		if list == "none" {
			return "nobody"
		}
		names := strings.Split(list, ",")
		for i, name := range names {
			name, write := strings.CutSuffix(name, ":write")
			if name == "all" {
				name = "every workspace"
			}
			if write {
				name += " (write)"
			}
			names[i] = name
		}
		return strings.Join(names, ", ")
	}
	width := 0
	for _, ws := range r.Workspaces {
		width = max(width, len(ws.Name))
	}
	b.WriteString("\nEach workspace's two sides\n")
	for _, ws := range r.Workspaces {
		fmt.Fprintf(&b, "  %-*s  uses: %s\n", width, ws.Name, side(ws.Reaches))
		fmt.Fprintf(&b, "  %-*s  lets in: %s\n", width, "", side(ws.Admits))
	}
	b.WriteString("\nWhat they come to\n")
	if len(r.Allowed) == 0 {
		b.WriteString("  No session may use another workspace.\n")
	}
	verb := map[string]string{"read": "read", "write": "read and change"}
	for _, pair := range r.Allowed {
		held := ""
		if pair.HeldBy != "" {
			held = fmt.Sprintf(" (%s allows no more)", pair.HeldBy)
		}
		fmt.Fprintf(&b, "  %s may %s %s%s\n", pair.From, verb[pair.Level], pair.To, held)
	}
	if len(r.Waiting) > 0 {
		b.WriteString("\nRefused, since only one side allows it\n")
	}
	for _, pair := range r.Waiting {
		fmt.Fprintf(&b, "  %s to %s %s: %s does not allow it. To allow it: %s\n", pair.From, verb[pair.Level], pair.To, pair.Missing, pair.Command)
	}
	b.WriteString("\n")
	return b.String()
}
