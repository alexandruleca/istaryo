package cmd

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"github.com/hunter/imprint/internal/output"
	"github.com/hunter/imprint/internal/platform"
	"github.com/hunter/imprint/internal/runner"
)

// The service in imprint.connections and the warning prefix Inno looks for.
const modelKeyService = "Istaryo model connection"

// Keep the list until Python has confirmed each deletion. Never echo the
// helper's output or errors: even a broken runtime can print credentials.
func forgetConnectionKeys(project, data string) {
	raw, err := os.ReadFile(filepath.Join(data, "connections.json"))
	if os.IsNotExist(err) {
		return
	}
	var list struct {
		Connections []struct {
			ID    string `json:"id"`
			URL   string `json:"url"`
			KeyIn string `json:"key_in"`
		} `json:"connections"`
	}
	if err != nil || json.Unmarshal(raw, &list) != nil {
		output.Warn(modelKeyService + " keys could not be listed. Check the system keychain for entries from this installation.")
		return
	}
	var removed map[string]bool
	var reason string
	for _, connection := range list.Connections {
		if connection.KeyIn != "keychain" {
			continue
		}
		if removed == nil {
			removed, reason = removeKeychainEntries(project, data)
		}
		if !removed[connection.ID] {
			name := connectionKeyName(connection.ID, connection.URL)
			output.Warn(fmt.Sprintf("%s %q may remain in the system keychain. %s Remove it manually if present.", modelKeyService, name, reason))
		}
	}
}

func removeKeychainEntries(project, data string) (map[string]bool, string) {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	child := runner.PythonContext(ctx, platform.VenvPython(project), []string{"-m", "imprint.connections", "forget-keys"},
		"PYTHONPATH="+project, "IMPRINT_DATA_DIR="+data)
	// One JSON id per line, flushed as each key is removed. Even on
	// timeout, only the unconfirmed entries need the person's attention.
	out, err := child.Output()
	reason := "The keychain did not confirm removal."
	if err != nil && ctx.Err() != nil {
		reason = "Key cleanup timed out."
		// On Windows the venv launcher may have left its Python running.
		if stopErr := stopOwnedProcesses(runtimeRoots(project), project); stopErr != nil {
			output.Warn("Could not stop the key cleanup process: " + stopErr.Error())
		}
	} else if err != nil {
		reason = "The installed Python could not finish key cleanup."
	}
	removed := make(map[string]bool)
	for line := range bytes.Lines(out) {
		var id string
		if json.Unmarshal(line, &id) == nil {
			removed[id] = true
		}
	}
	return removed, reason
}

// Match imprint.connections._key_name for the manual cleanup warning even
// when Python cannot start. Never include a path, query or user information.
func connectionKeyName(id, address string) string {
	u, err := url.Parse(address)
	if err != nil || u.Hostname() == "" || (u.Scheme != "https" && u.Scheme != "http") {
		return id
	}
	port, _ := strconv.Atoi(u.Port())
	if port == 0 {
		port = 80
		if u.Scheme == "https" {
			port = 443
		}
	}
	return fmt.Sprintf("%s %s://%s:%d", id, u.Scheme, strings.ToLower(u.Hostname()), port)
}
