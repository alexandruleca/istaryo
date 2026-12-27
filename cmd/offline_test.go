package cmd

import (
	"os"
	"path/filepath"
	"testing"
)

func TestNetworkOfflineReadsTheVariableThenTheConfig(t *testing.T) {
	for _, c := range []struct {
		name, config string
		env          []string
		want         bool
	}{
		{"nothing set", "", nil, false},
		{"set in the config", `{"network": {"offline": true}}`, nil, true},
		{"turned off in the config", `{"network": {"offline": false}}`, nil, false},
		{"written as text", `{"network": {"offline": "on"}}`, nil, true},
		{"the variable wins, off", `{"network": {"offline": true}}`, []string{"false"}, false},
		{"the variable wins, on", `{}`, []string{"1"}, true},
		{"a config that cannot be read", `{"network": {`, nil, true},
		{"a value that is no answer", `{"network": {"offline": 7}}`, nil, true},
		{"a section that is no object", `{"network": "x"}`, nil, true},
		{"an empty section", `{"network": {}}`, nil, false},
		{"no value", `{"network": {"offline": null}}`, nil, true},
		{"no section", `{"network": null}`, nil, true},
		{"a name with a dot, which the runtime does not read", `{"network.offline": true}`, nil, true},
	} {
		t.Run(c.name, func(t *testing.T) {
			dir := t.TempDir()
			if c.config != "" {
				if err := os.WriteFile(filepath.Join(dir, "config.json"), []byte(c.config), 0o600); err != nil {
					t.Fatal(err)
				}
			}
			t.Setenv(offlineEnv, "")
			os.Unsetenv(offlineEnv)
			for _, value := range c.env {
				t.Setenv(offlineEnv, value)
			}
			if got := networkOffline(dir); got != c.want {
				t.Fatalf("got %v, want %v", got, c.want)
			}
			if refusal := offlineRefusal(dir); (refusal != nil) != c.want {
				t.Fatalf("the update check is refused with %v, want refused %v", refusal, c.want)
			}
		})
	}
}
