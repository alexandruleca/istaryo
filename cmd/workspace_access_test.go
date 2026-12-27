package cmd

import (
	"encoding/json"
	"slices"
	"strings"
	"testing"
)

func TestWorkspaceAccessArguments(t *testing.T) {
	for _, c := range []struct{ given, want string }{
		{"", "access"},
		{"garden", "access garden"},
		{"garden --to shared:write,home", "access garden --to=shared:write,home"},
		// PowerShell splits a,b into two arguments.
		{"garden --to shared:write home --from none", "access garden --to=shared:write,home --from=none"},
		{"garden --from=home --to=all", "access garden --to=all --from=home"},
	} {
		got, err := parseWorkspaceAccess(strings.Fields(c.given))
		if err != nil || !slices.Equal(got, strings.Fields(c.want)) {
			t.Errorf("%q gave %q, %v; want %q", c.given, got, err, c.want)
		}
	}
	for _, given := range []string{"--to home", "garden home", "garden --to", "garden --to --from home", "garden --too home",
		"garden --to home --to shared", "Garden --to home"} {
		if got, err := parseWorkspaceAccess(strings.Fields(given)); err == nil {
			t.Errorf("%q was accepted as %q", given, got)
		}
	}
}

func TestWorkspaceAccessReportIsReadable(t *testing.T) {
	var report workspaceAccessReport
	if err := json.Unmarshal([]byte(`{"locked": true,
		"workspaces": [{"name": "client", "reaches": "none", "admits": "none"}, {"name": "garden", "reaches": "all,shared:write", "admits": "all"}],
		"allowed": [{"from": "garden", "to": "shared", "level": "read", "held_by": "shared"}],
		"waiting": [{"from": "garden", "to": "client", "level": "read", "missing": "client", "command": "istaryo workspace access client --from garden"}]}`), &report); err != nil {
		t.Fatal(err)
	}
	text := report.text()
	for _, want := range []string{"client  uses: nobody\n", "lets in: nobody\n", "lets in: every workspace\n", "every workspace, shared (write)\n",
		"garden may read shared (shared allows no more)\n",
		"garden to read client: client does not allow it. To allow it: istaryo workspace access client --from garden\n"} {
		if !strings.Contains(text, want) {
			t.Errorf("missing %q in:\n%s", want, text)
		}
	}
	if text := (workspaceAccessReport{}).text(); !strings.Contains(text, "No session may use another workspace.") {
		t.Errorf("an empty report says:\n%s", text)
	}
}
