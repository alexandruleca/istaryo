package cmd

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"testing/synctest"
	"time"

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
		if platform.IsWSL() {
			// Desktop discovery in WSL can reach the Windows profile
			// outside this child's disposable home.
			clients, _ = selectClients("cursor")
		}
		t.Setenv("IMPRINT_FAKE_TOOL_LOG", filepath.Join(home, "calls"))
		args := []string{"-y"}
		if mode == "keep" {
			args = append(args, "--keep-data")
		}
		if mode == "slow-wsl" {
			// Advance the fake clock past both Python timeouts while
			// disconnecting a recorded profile, before either command runs.
			profile := wslProfile{Distribution: "Ubuntu", Home: "/home/test", CursorHome: "/home/test/.cursor"}
			if err := saveWSLRegistration(platform.FindProjectDir(), wslRegistration{Profile: profile, Target: "cursor"}, false); err != nil {
				t.Fatal(err)
			}
			synctest.Test(t, func(t *testing.T) {
				local := func(path string) string { return filepath.Join(home, "wsl", filepath.FromSlash(path)) }
				answer := answerWSL(local, nil)
				start := time.Now()
				runWSL = func(args ...string) (string, error) {
					time.Sleep(10 * time.Minute)
					return answer(args...)
				}
				Uninstall(args)
				if time.Since(start) < 10*time.Minute {
					t.Fatal("uninstall skipped the slow WSL profile")
				}
			})
			return
		}
		Uninstall(args)
		return
	}
	self, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	for _, mode := range []string{"delete", "keep", "refused", "missing", "broken", "crash", "file", "corrupt", "slow-wsl"} {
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
			// The digest binds a sign-in to these addresses; tests/test_connectors.py has the same one.
			connectors := `{"google":{"123-abc.apps.googleusercontent.com":"keychain"},"connectors":[
				{"id":"gmail","kept_in":"keychain","secret_in":"","url":"https://mcp.example/mcp","token_endpoint":"https://id.example/token"},
				{"id":"notes","kept_in":"file","secret_in":"file","url":"https://notes.example/mcp","token_endpoint":"https://id.example/token"}]}`
			if mode == "file" {
				connectors = strings.ReplaceAll(connectors, "keychain", "file")
			}
			writeCleanupFixture(t, filepath.Join(data, "connectors.json"), connectors)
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
			if mode != "missing" && mode != "broken" {
				want = "apply skills\nstop Qdrant\n"
			}
			if mode == "delete" || mode == "refused" || mode == "crash" || mode == "slow-wsl" {
				want += "forget-keys " + project + " " + data + "\n"
			}
			if want != "" && mode != "keep" && mode != "file" {
				want += "forget sign-ins\n"
			}
			if string(calls) != want {
				t.Errorf("calls %q, want %q\n%s", calls, want, out)
			}
			failed := mode == "broken" || mode == "missing"
			for phrase, shown := range map[string]bool{
				"[!] Istaryo model connection ":                      failed || mode == "crash" || mode == "refused" || mode == "corrupt",
				"Python could not finish":                            failed || mode == "crash",
				"keychain did not confirm":                           mode == "refused",
				"first https://api.example.org:443":                  failed || mode == "refused",
				"second http://::1:8080":                             failed || mode == "crash",
				"[!] Istaryo connector ":                             failed || mode == "refused",
				`"gmail 046999a92fdaafd0"`:                           failed || mode == "refused",
				`"google client 123-abc.apps.googleusercontent.com"`: failed || mode == "refused",
				"notes ":        false,
				"local http://": false,
				"none https://": false,
				"secret-":       false,
			} {
				if strings.Contains(string(out), phrase) != shown {
					t.Errorf("expected %q shown=%t in:\n%s", phrase, shown, out)
				}
			}
		})
	}
}
