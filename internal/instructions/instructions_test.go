package instructions

import (
	"strings"
	"testing"
)

// Every rules block, full and short, leaves Artifacts to the person unless
// artifacts.first_pick is on, and names the skill (ADR 0672).
func TestEveryRulesBlockCarriesTheArtifactRule(t *testing.T) {
	for client := range rules {
		for _, full := range []bool{true, false} {
			block := Rule(client, full)
			for _, want := range []string{ArtifactOnRequestRule, "`imprint-artifacts`"} {
				if !strings.Contains(block, want) {
					t.Errorf("%s (full=%v) lacks %q", client, full, want)
				}
			}
		}
	}
}

// With artifacts.first_pick on, every block makes Artifacts the first pick
// (ADR 0411), still names the skill, and is recognised as the block it stands
// in for (ADR 0672).
func TestEveryRulesBlockCanMakeArtifactsTheFirstPick(t *testing.T) {
	for client := range rules {
		for _, full := range []bool{true, false} {
			block := Rule(client, full)
			on := WithArtifactRule(block, true)
			if strings.Contains(on, ArtifactOnRequestRule) || !strings.Contains(on, ArtifactRule) || !strings.Contains(on, "`imprint-artifacts`") {
				t.Errorf("%s (full=%v): %s", client, full, on)
			}
			if WithArtifactRule(on, false) != block || WithArtifactRule(on, true) != on || WithArtifactRule(block, false) != block {
				t.Errorf("%s (full=%v) does not turn back into its block", client, full)
			}
		}
	}
}
