package cmd

import (
	"bytes"
	"context"
	"crypto/sha256"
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

// keychainService is one of Istaryo's services in the system keychain: the
// list that says what it holds, and the Python that empties it.
type keychainService struct {
	name    string // also the warning prefix Inno looks for
	noun    string
	list    string
	command []string
	entries func(raw []byte) ([]keychainEntry, error)
}

// keychainEntry is one credential: what Python prints once it is gone, and
// what the person finds it by.
type keychainEntry struct{ id, name string }

var keychainServices = []keychainService{
	{"Istaryo model connection", "keys", "connections.json", []string{"-m", "imprint.connections", "forget-keys"}, connectionEntries},
	{"Istaryo connector", "sign-ins", "connectors.json", []string{"-m", "imprint.connectors.store", "forget"}, connectorEntries},
}

// forgetKeychain empties the services. Keep the lists until Python has
// confirmed each deletion. Never echo the helper's output or errors: even a
// broken runtime can print credentials.
func forgetKeychain(project, data string) {
	for _, service := range keychainServices {
		raw, err := os.ReadFile(filepath.Join(data, service.list))
		if os.IsNotExist(err) {
			continue
		}
		var entries []keychainEntry
		if err == nil {
			entries, err = service.entries(raw)
		}
		if err != nil {
			output.Warn(fmt.Sprintf("%s %s could not be listed. Check the system keychain for entries from this installation.", service.name, service.noun))
			continue
		}
		if len(entries) == 0 {
			continue
		}
		removed, reason := removeKeychainEntries(project, data, service.command)
		for _, entry := range entries {
			if !removed[entry.id] {
				output.Warn(fmt.Sprintf("%s %q may remain in the system keychain. %s Remove it manually if present.", service.name, entry.name, reason))
			}
		}
	}
}

func removeKeychainEntries(project, data string, command []string) (map[string]bool, string) {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	child := runner.PythonContext(ctx, platform.VenvPython(project), command, "PYTHONPATH="+project, "IMPRINT_DATA_DIR="+data)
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

const inKeychain = "keychain"

func connectionEntries(raw []byte) (entries []keychainEntry, err error) {
	var list struct {
		Connections []struct {
			ID    string `json:"id"`
			URL   string `json:"url"`
			KeyIn string `json:"key_in"`
		} `json:"connections"`
	}
	err = json.Unmarshal(raw, &list)
	for _, connection := range list.Connections {
		if connection.KeyIn == inKeychain {
			entries = append(entries, keychainEntry{connection.ID, connectionKeyName(connection.ID, connection.URL)})
		}
	}
	return entries, err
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

// connectorEntries matches the names in imprint.connectors.store.
func connectorEntries(raw []byte) (entries []keychainEntry, err error) {
	var list struct {
		Connectors []struct {
			ID            string `json:"id"`
			URL           string `json:"url"`
			TokenEndpoint string `json:"token_endpoint"`
			KeptIn        string `json:"kept_in"`
			SecretIn      string `json:"secret_in"`
		} `json:"connectors"`
		Google map[string]string `json:"google"` // client ID: where its secret is
	}
	err = json.Unmarshal(raw, &list)
	add := func(keptIn, name string) {
		if keptIn == inKeychain {
			entries = append(entries, keychainEntry{name, name})
		}
	}
	for _, connector := range list.Connectors {
		bound := sha256.Sum256([]byte(connector.URL + "\n" + connector.TokenEndpoint))
		name := fmt.Sprintf("%s %x", connector.ID, bound[:8])
		add(connector.KeptIn, name)
		add(connector.SecretIn, name+" client")
	}
	for client, keptIn := range list.Google {
		add(keptIn, "google client "+client)
	}
	return entries, err
}
