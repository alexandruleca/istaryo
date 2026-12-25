package cmd

import (
	"reflect"
	"testing"
)

func TestSyncArgsKeepsSubcommandsAndJoinsCodes(t *testing.T) {
	cases := map[string]struct{ in, want []string }{
		"no arguments":    {nil, []string{"--help"}},
		"forget":          {[]string{"forget", "abc"}, []string{"forget", "abc"}},
		"end":             {[]string{"end", "abc", "--here"}, []string{"end", "abc", "--here"}},
		"rename":          {[]string{"rename", "abc", "Study laptop"}, []string{"rename", "abc", "Study laptop"}},
		"remove":          {[]string{"remove", "abc"}, []string{"remove", "abc"}},
		"share code":      {[]string{"7f3a9c21-Ab3xY9Kq", "--two-way"}, []string{"join", "7f3a9c21-Ab3xY9Kq", "--two-way"}},
		"join subcommand": {[]string{"join", "7f3a9c21-Ab3xY9Kq", "--two-way"}, []string{"join", "7f3a9c21-Ab3xY9Kq", "--two-way"}},
		"join with flags": {[]string{"join", "7f3a9c21-Ab3xY9Kq", "--workspace", "team", "--fresh"}, []string{"join", "7f3a9c21-Ab3xY9Kq", "--workspace", "team", "--fresh"}},
		"code with relay": {[]string{"sync.example.com/7f3a9c21-Ab3xY9Kq"}, []string{"join", "sync.example.com/7f3a9c21-Ab3xY9Kq"}},
	}
	for name, c := range cases {
		if got := syncArgs(c.in); !reflect.DeepEqual(got, c.want) {
			t.Errorf("%s: syncArgs(%q) = %q, want %q", name, c.in, got, c.want)
		}
	}
}
