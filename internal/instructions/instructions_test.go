package instructions

import (
	"strings"
	"testing"
)

// Every rules block, full and short, makes Imprint's Artifacts the first
// pick for work made to be looked at and names the skill (ADR 0411).
func TestEveryRulesBlockCarriesTheArtifactRule(t *testing.T) {
	for client := range rules {
		for _, full := range []bool{true, false} {
			block := Rule(client, full)
			for _, want := range []string{ArtifactRule, "`imprint-artifacts`"} {
				if !strings.Contains(block, want) {
					t.Errorf("%s (full=%v) lacks %q", client, full, want)
				}
			}
		}
	}
}

// With artifacts.first_pick off, every block asks for an Artifact only on
// request, still names the skill, and is recognised as the block it stands in
// for (ADR 0672).
func TestEveryRulesBlockCanLeaveArtifactsToThePerson(t *testing.T) {
	for client := range rules {
		for _, full := range []bool{true, false} {
			block := Rule(client, full)
			off := WithArtifactRule(block, false)
			if strings.Contains(off, ArtifactRule) || !strings.Contains(off, ArtifactOnRequestRule) || !strings.Contains(off, "`imprint-artifacts`") {
				t.Errorf("%s (full=%v): %s", client, full, off)
			}
			if WithArtifactRule(off, true) != block || WithArtifactRule(off, false) != off || WithArtifactRule(block, true) != block {
				t.Errorf("%s (full=%v) does not turn back into its block", client, full)
			}
		}
	}
}
