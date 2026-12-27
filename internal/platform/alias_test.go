package platform

import (
	"strings"
	"testing"
)

// A person can have an alias of their own beside setup's, such as
// istaryo-work; setup may not take one for the other.
func TestAnAliasIsNotFoundInOneThatBeginsWithItsName(t *testing.T) {
	for _, shell := range []string{"powershell", "bash", "zsh", "fish"} {
		work := AliasLine(shell, "istaryo-work", "/work/istaryo")
		content := "# istaryo-work CLI alias\n" + work + "\n"
		if strings.Contains(content, AliasSearchPattern(shell, "istaryo")) {
			t.Errorf("%s: istaryo found in %q", shell, content)
		}
		if got := ReplaceAliasBlock(content, "istaryo", AliasLine(shell, "istaryo", "/home/istaryo")); got != content {
			t.Errorf("%s: replaced the other alias: %q", shell, got)
		}
		if !strings.Contains(content, AliasSearchPattern(shell, "istaryo-work")) {
			t.Errorf("%s: its own alias is not found", shell)
		}
		bare := work + "\n"
		if got := ReplaceAliasBlock(bare, "istaryo-work", AliasLine(shell, "istaryo-work", "/moved/istaryo")); !strings.Contains(got, "/moved/istaryo") || strings.Contains(got, "/work/") {
			t.Errorf("%s: a bare alias was not moved: %q", shell, got)
		}
	}
}
