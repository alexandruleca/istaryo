package cmd

import (
	"encoding/json"
	"net/http"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"
)

// An optional, public part of a provider's announcement. Its lifetime is
// bounded by both the link and the announcing connection.
type sharePreview struct {
	Title       string `json:"title"`
	Description string `json:"description"`
	Expires     int64  `json:"expires_at"`
}

func (p *sharePreview) valid() bool {
	field := func(text string, limit int) bool {
		return strings.TrimSpace(text) != "" && utf8.RuneCountInString(text) <= limit &&
			!strings.ContainsRune(text, utf8.RuneError) && strings.IndexFunc(text, unicode.IsControl) < 0
	}
	now := time.Now()
	return p.Expires > now.Unix() && p.Expires <= now.Add(7*24*time.Hour+5*time.Minute).Unix() &&
		field(p.Title, 100) && field(p.Description, 200)
}

// A crawler must never trigger a bundle request or increment a visit count.
func (s *shareRelay) preview(id string) *sharePreview {
	s.mu.Lock()
	defer s.mu.Unlock()
	now := time.Now().Unix()
	for provider := range s.announced[id] {
		if card := provider.links[id]; card != nil && card.Expires > now {
			return card
		}
	}
	return nil
}

func (s *shareRelay) servePreview(w http.ResponseWriter, id string) {
	if s.takenDown(id) {
		refuseTakenDown(w)
		return
	}
	card := s.preview(id)
	if card == nil {
		shareRefuse(w, http.StatusNotFound)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(card)
}
