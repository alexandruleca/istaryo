package cmd

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/hunter/imprint/internal/platform"
)

func TestNoPowerShellProfileIsCreatedWhereItCannotRun(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("the PowerShell profile is written on Windows only")
	}
	home := t.TempDir()
	t.Setenv("USERPROFILE", home)
	_, rc := platform.DetectShell()
	runs := false
	old := powershellRunsProfiles
	t.Cleanup(func() { powershellRunsProfiles = old })
	powershellRunsProfiles = func(string) bool { return runs }

	target := filepath.Join(home, "istaryo.exe")
	setupShellAlias(CommandName, target)
	if platform.FileExists(rc) {
		t.Fatal("wrote a profile PowerShell refuses to load")
	}
	runs = true
	setupShellAlias(CommandName, target)
	if content, _ := os.ReadFile(rc); !strings.Contains(string(content), "function "+CommandName+" {") {
		t.Fatalf("no alias in %q", content)
	}
	// A profile that is there already is the person's: it still gets the alias.
	runs = false
	setupShellAlias(LegacyCommandName, target)
	if content, _ := os.ReadFile(rc); !strings.Contains(string(content), "function "+LegacyCommandName+" {") {
		t.Fatalf("an existing profile did not get the alias: %q", content)
	}
}

// install.ps1 is often run with -ExecutionPolicy Bypass, which PowerShell
// hands down to setup; the windows the person opens later do not have it.
func TestAnInheritedExecutionPolicyDoesNotCount(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("execution policies are Windows' own")
	}
	_, rc := platform.DetectShell()
	os.Unsetenv("PSExecutionPolicyPreference")
	for _, inherited := range []string{"Bypass", "Restricted"} {
		want := powershellRunsProfiles(rc)
		t.Setenv("PSExecutionPolicyPreference", inherited)
		if got := powershellRunsProfiles(rc); got != want {
			t.Errorf("with %s inherited: runs profiles = %v, without it %v", inherited, got, want)
		}
		os.Unsetenv("PSExecutionPolicyPreference")
	}
}
