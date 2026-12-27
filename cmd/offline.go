package cmd

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/hunter/imprint/internal/output"
	"github.com/hunter/imprint/internal/platform"
	"github.com/hunter/imprint/internal/runner"
)

const offlineEnv = "IMPRINT_NETWORK_OFFLINE"

// networkOffline reports whether this installation keeps off the internet
// (network.offline, ADR 0637). What cannot be read counts as offline.
func networkOffline(dataDir string) bool {
	if raw, set := os.LookupEnv(offlineEnv); set {
		return !isFalse(raw)
	}
	config, err := readInstallConfig(dataDir)
	if err != nil {
		return true
	}
	if _, dotted := config["network.offline"]; dotted {
		return true // the runtime reads no name with a dot and refuses it
	}
	section, set := config["network"]
	if !set {
		return false
	}
	network, _ := section.(map[string]any)
	offline, set := network["offline"]
	if network != nil && !set {
		return false
	}
	switch value := offline.(type) {
	case bool:
		return value
	case string:
		return !isFalse(value)
	default:
		return true
	}
}

// readInstallConfig is data/config.json, empty when it does not exist.
func readInstallConfig(dataDir string) (map[string]any, error) {
	path := filepath.Join(dataDir, "config.json")
	raw, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		return map[string]any{}, nil
	}
	if err != nil {
		return nil, err
	}
	decoder := json.NewDecoder(strings.NewReader(strings.TrimPrefix(string(raw), "\ufeff")))
	decoder.UseNumber() // a port stays 8430 when it is printed or written back
	var config map[string]any
	if err := decoder.Decode(&config); err != nil || config == nil {
		return nil, fmt.Errorf("%s does not hold a JSON object Istaryo can read", path)
	}
	return config, nil
}

// offlineRefusal is why this installation asks GitHub for no release, or nil.
func offlineRefusal(dataDir string) error {
	if !networkOffline(dataDir) {
		return nil
	}
	return errors.New("Istaryo is offline (network.offline), so it did not ask GitHub for a release. " +
		"To update, run `istaryo config set network.offline false` first")
}

func isFalse(raw string) bool {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case "", "0", "false", "off", "no":
		return true
	}
	return false
}

// Download fetches the search model and the database, whatever
// network.offline says: the person asked for exactly this.
func Download(args []string) {
	if len(args) > 0 {
		output.Fail("Use istaryo download: it takes no options")
	}
	projectDir := platform.FindProjectDir()
	venvPython := platform.VenvPython(projectDir)
	if !platform.FileExists(venvPython) {
		output.Fail("Run 'istaryo setup' first")
	}
	cmd := runner.Python(venvPython, []string{"-m", "imprint.cli_download"},
		"PYTHONPATH="+projectDir, "IMPRINT_DATA_DIR="+platform.DataDir(projectDir), offlineEnv+"=false")
	cmd.Stdout, cmd.Stderr = os.Stdout, os.Stderr
	if err := cmd.Run(); err != nil {
		output.Fail("The download did not finish: " + err.Error())
	}
	output.Success("The search model and the database are on this computer")
}
