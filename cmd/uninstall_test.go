package cmd

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/hunter/imprint/internal/platform"
)

// Run the actual uninstall from a disposable installation. The copy in
// .venv plays Python (fakeTool), including the calls before key removal.
func TestUninstallConnectionKeys(t *testing.T) {
	if mode := os.Getenv("IMPRINT_TEST_UNINSTALL"); mode != "" {
		home := platform.HomeDir()
		if platform.FindProjectDir() != filepath.Join(home, "runtime") || os.Getenv("IMPRINT_DATA_DIR") != filepath.Join(home, "my data") {
			t.Fatal("expected a disposable installation")
		}
		t.Setenv("IMPRINT_FAKE_TOOL_LOG", filepath.Join(home, "calls"))
		args := []string{"-y"}
		if mode == "keep" {
			args = append(args, "--keep-data")
		}
		Uninstall(args)
		return
	}
	self, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	for _, mode := range []string{"delete", "keep", "refused", "missing", "broken", "crash", "file", "corrupt"} {
		t.Run(mode, func(t *testing.T) {
			home, err := filepath.EvalSymlinks(t.TempDir())
			if err != nil {
				t.Fatal(err)
			}
			project, data := filepath.Join(home, "runtime"), filepath.Join(home, "my data")
			binary := filepath.Join(project, "bin", "imprint"+filepath.Ext(self))
			copyFile(t, self, binary)
			writeCleanupFixture(t, filepath.Join(project, "requirements.txt"), "")
			if mode != "missing" {
				copyFile(t, self, platform.VenvBin(project, "python"))
			}
			list := `{"connections":[
				{"id":"first","key_in":"keychain","url":"HTTPS://Api.Example.org/v1/secret-in-path"},
				{"id":"second","key_in":"keychain","url":"http://[::1]:8080/v1"},
				{"id":"local","key_in":"file","url":"http://disk"},
				{"id":"none","key_in":"","url":"https://none"}]}`
			if mode == "file" {
				list = strings.ReplaceAll(list, "keychain", "file")
			} else if mode == "corrupt" {
				list = `{"connections": secret-in-json`
			}
			writeCleanupFixture(t, filepath.Join(data, "connections.json"), list)
			writeCleanupFixture(t, filepath.Join(data, "connection-keys.json"), `{"local":"secret-on-disk"}`)
			child := exec.Command(binary, "-test.run=^TestUninstallConnectionKeys$")
			child.Dir = home
			child.Env = []string{
				"IMPRINT_TEST_UNINSTALL=" + mode, "IMPRINT_DATA_DIR=" + data, "NO_COLOR=1",
				"HOME=" + home, "USERPROFILE=" + home, "APPDATA=" + home, "LOCALAPPDATA=" + home,
				"PATH=" + os.Getenv("PATH"), "SystemRoot=" + os.Getenv("SystemRoot"),
				"TMPDIR=" + home, "TEMP=" + home, "TMP=" + home,
			}
			out, err := child.CombinedOutput()
			if err != nil {
				t.Fatalf("uninstall: %v\n%s", err, out)
			}
			if _, err := os.Stat(platform.VenvDir(project)); !os.IsNotExist(err) {
				t.Errorf("venv left behind: %v", err)
			}
			if mode == "keep" {
				if got := readFile(t, filepath.Join(data, "connections.json")); got != list {
					t.Errorf("changed connections: %s", got)
				}
				if !strings.Contains(readFile(t, filepath.Join(data, "connection-keys.json")), "secret-on-disk") {
					t.Error("file key lost")
				}
			} else if _, err := os.Stat(data); !os.IsNotExist(err) {
				t.Errorf("data left behind: %v", err)
			}
			calls, _ := os.ReadFile(filepath.Join(home, "calls"))
			want := ""
			if mode == "delete" || mode == "refused" || mode == "crash" {
				want = "forget-keys " + project + " " + data + "\n"
			}
			if string(calls) != want {
				t.Errorf("calls %q, want %q", calls, want)
			}
			failed := mode == "broken" || mode == "missing"
			for phrase, shown := range map[string]bool{
				"[!] Istaryo model connection ":     failed || mode == "crash" || mode == "refused" || mode == "corrupt",
				"Python could not finish":           failed || mode == "crash",
				"keychain did not confirm":          mode == "refused",
				"first https://api.example.org:443": failed || mode == "refused",
				"second http://::1:8080":            failed || mode == "crash",
				"local http://":                     false,
				"none https://":                     false,
				"secret-":                           false,
			} {
				if strings.Contains(string(out), phrase) != shown {
					t.Errorf("expected %q shown=%t in:\n%s", phrase, shown, out)
				}
			}
		})
	}
}
