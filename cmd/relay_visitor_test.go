package cmd

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/hunter/imprint/internal/testtime"
	"nhooyr.io/websocket"
)

func TestExternalViewer(t *testing.T) {
	const api = "sync.example.com"
	st := newShareTestWith(t, shareTestHost, func(s *shareRelay) {
		if err := s.configureViewer("https://"+api, []string{"viewer.example.com:8443"}, false); err != nil {
			t.Fatal(err)
		}
	})
	_, id := testProof("external viewer")
	label := "v-" + id + "-" + strings.Repeat("a", 26)
	origin := "https://" + label + ".viewer.example.com:8443"
	path := "/api/public-links/v2/" + id + "/"
	visit := func(method, host, path string, headers http.Header, status int) http.Header {
		t.Helper()
		resp := st.request(method, host, path, headers)
		defer resp.Body.Close()
		if resp.StatusCode != status || strings.Contains(resp.Header.Get("Content-Type"), "html") {
			t.Fatalf("%s %s %d %v", method, path, resp.StatusCode, resp.Header)
		}
		return resp.Header
	}
	resp := st.request("GET", api, "/health", nil)
	defer resp.Body.Close()
	var health map[string]any
	if err := json.NewDecoder(resp.Body).Decode(&health); err != nil || health["public_links_api_version"] != float64(2) || health["public_links_embedded_viewer"] != false || health["public_links"] != nil || health["public_links_scope"] != shareTestHost {
		t.Fatal(health, err)
	}
	good := http.Header{"Origin": {origin}, "Sec-Fetch-Site": {"cross-site"}}
	h := visit("GET", api, path+"bundle", good, 503)
	if h.Get("Access-Control-Allow-Origin") != origin || h.Get("Vary") != "Origin" || h.Get("Access-Control-Allow-Credentials") != "" || !strings.Contains(h.Get("Access-Control-Expose-Headers"), shareEndedHeader) || h.Get("Cache-Control") != "no-store, no-transform" {
		t.Fatal(h)
	}
	visit("GET", id+"."+shareTestHost, "/", nil, 404)
	visit("GET", label+"."+shareTestHost, "/", nil, 404)
	visit("GET", "wrong.example.com", path+"bundle", good, 404)
	visit("GET", api, path+"viewer.js", good, 404)
	visit("GET", api, path+"bundle?extra=1", good, 404)
	visit("GET", api, path+"bundle", nil, 403)
	visit("POST", api, path+"comment", good, 415)
	pre := good.Clone()
	pre.Set("Access-Control-Request-Method", "POST")
	pre.Set("Access-Control-Request-Headers", "content-type")
	if visit("OPTIONS", api, path+"comment", pre, 204).Get("Access-Control-Allow-Methods") != "POST" {
		t.Fatal("preflight")
	}
	pre.Set("Access-Control-Request-Headers", "Authorization")
	visit("OPTIONS", api, path+"comment", pre, 403)
	for _, bad := range []string{"null", origin + "/", origin + ".evil", strings.Replace(origin, id, strings.Repeat("a", 24), 1), strings.Replace(origin, label, label+"-p", 1), "https://user@" + origin[8:], strings.TrimSuffix(origin, ":8443")} {
		for _, op := range []string{"bundle", "present"} {
			if got := visit("GET", api, path+op, http.Header{"Origin": {bad}}, 403); got.Get("Access-Control-Allow-Origin") != "" {
				t.Fatal(got)
			}
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), testtime.Slack(10*time.Second))
	defer cancel()
	conn, _, err := websocket.Dial(ctx, st.wsURL(path+"present"), &websocket.DialOptions{Host: api, HTTPHeader: good})
	if err != nil {
		t.Fatal(err)
	}
	defer conn.CloseNow()
	if _, msg, err := conn.Read(ctx); err != nil || !strings.Contains(string(msg), "welcome") {
		t.Fatal(string(msg), err)
	}
}

func TestPathViewerPreview(t *testing.T) {
	const domain = "viewer.example.com"
	const api = "sync." + domain
	const origin = "https://" + domain
	proof, id := testProof("path with a card")
	other, second := testProof("another path")
	blocked, third := testProof("blocked path")
	list := t.TempDir() + "/blocks"
	writeTokens(t, list, third+"\n")
	st := newShareTestWith(t, domain, func(s *shareRelay) {
		if err := s.configureViewer("https://"+api, []string{domain}, false); err != nil {
			t.Fatal(err)
		}
		s.pathViewer, s.namedPaths = true, true
		var err error
		if s.blocks, err = loadShareBlocks(list); err != nil {
			t.Fatal(err)
		}
	})
	resp := st.request("GET", api, "/health", nil)
	defer resp.Body.Close()
	var health map[string]any
	if err := json.NewDecoder(resp.Body).Decode(&health); err != nil || health["public_links_path_viewer"] != true || health["public_links_named_paths"] != true {
		t.Fatal(health, err)
	}
	card := sharePreview{"Știință <&>", "Public description", time.Now().Unix() + 3600}
	visit := func(link, action, viewer string, status int) {
		t.Helper()
		resp := st.request("GET", api, visitorPrefix+link+"/"+action, http.Header{"Origin": {viewer}})
		defer resp.Body.Close()
		if resp.StatusCode != status || resp.Header.Get("Cache-Control") != "no-store, no-transform" {
			t.Fatalf("%s %d %v", action, resp.StatusCode, resp.Header)
		}
		if status == 200 {
			var got sharePreview
			if err := json.NewDecoder(resp.Body).Decode(&got); err != nil || got != card {
				t.Fatal(got, err)
			}
		}
	}
	label := "https://s-" + id + "-" + strings.Repeat("b", 26) + "." + domain
	visit(id, "bundle", origin, 403)
	visit(id, "preview", label, 403)
	visit(id, "bundle", label, 503)
	visit(second, "bundle", label, 403)
	visit(id, "preview", origin, 404)
	p := st.provider()
	p.send(map[string]any{"type": "announce", "proofs": []string{proof, blocked},
		"previews": map[string]sharePreview{id: card, second: card, third: card}})
	st.waitAnnounced(id, 1)
	visit(id, "preview", origin, 200)
	visit(third, "preview", origin, 410)
	p.announce(other)
	st.waitAnnounced(second, 1)
	visit(second, "preview", origin, 404)
	// A second proof in the frame serves as a barrier for the update.
	p.send(map[string]any{"type": "withdraw", "proofs": []string{other}})
	st.waitAnnounced(second, 0)
	expired := card
	expired.Expires = time.Now().Unix() - 1
	p.send(map[string]any{"type": "announce", "proofs": []string{proof, other},
		"previews": map[string]sharePreview{second: expired}})
	st.waitAnnounced(second, 1)
	visit(id, "preview", origin, 404)
	visit(second, "preview", origin, 404)
	for _, title := range []string{" ", "hi\nthere", strings.Repeat("a", 101)} {
		bad := card
		bad.Title = title
		if bad.valid() {
			t.Fatal("accepted invalid title")
		}
	}
}
