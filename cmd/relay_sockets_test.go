package cmd

import (
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"
)

// On the Windows CI runner a client's connection to the relay now and then
// ends within milliseconds of opening, with no close frame and nothing in the
// test that would end it (T-ptjrp, T-wz39n). The relay ends a client the same
// way whether the system failed its socket or the relay chose to, so a test
// that fails prints how each socket of its server ended.

// relayTestServer serves handler until the test ends, and logs its sockets'
// ends if the test fails.
func relayTestServer(t *testing.T, handler http.Handler) *httptest.Server {
	t.Helper()
	log := &socketLog{began: time.Now()}
	srv := httptest.NewUnstartedServer(handler)
	srv.Listener = socketLogListener{srv.Listener, log}
	srv.Start()
	t.Cleanup(func() {
		srv.Close()
		if t.Failed() {
			t.Logf("sockets of the relay at %s:\n%s", srv.URL, log)
		}
	})
	return srv
}

const socketLogLines = 200

type socketLog struct {
	began time.Time
	mu    sync.Mutex
	lines []string
}

func (l *socketLog) add(conn net.Conn, format string, args ...any) {
	l.mu.Lock()
	defer l.mu.Unlock()
	if len(l.lines) < socketLogLines {
		l.lines = append(l.lines, fmt.Sprintf("%9s %s ", time.Since(l.began).Round(10*time.Microsecond), conn.RemoteAddr())+
			fmt.Sprintf(format, args...))
	}
}

func (l *socketLog) String() string {
	l.mu.Lock()
	defer l.mu.Unlock()
	return strings.Join(l.lines, "\n")
}

type socketLogListener struct {
	net.Listener
	log *socketLog
}

func (l socketLogListener) Accept() (net.Conn, error) {
	conn, err := l.Listener.Accept()
	if err != nil {
		return nil, err
	}
	l.log.add(conn, "accepted")
	return &loggedSocket{conn.(*net.TCPConn), l.log}, nil
}

type loggedSocket struct {
	*net.TCPConn
	log *socketLog
}

func (s *loggedSocket) Read(p []byte) (int, error) {
	n, err := s.TCPConn.Read(p)
	if err != nil {
		s.log.add(s, "read %d bytes, then: %v", n, err)
	}
	return n, err
}

func (s *loggedSocket) Write(p []byte) (int, error) {
	n, err := s.TCPConn.Write(p)
	if err != nil {
		s.log.add(s, "wrote %d of %d bytes, then: %v", n, len(p), err)
	}
	return n, err
}

func (s *loggedSocket) Close() error {
	callers := make([]uintptr, 12)
	frames := runtime.CallersFrames(callers[:runtime.Callers(2, callers)])
	var by []string
	for {
		frame, more := frames.Next()
		by = append(by, frame.Function[strings.LastIndexByte(frame.Function, '/')+1:])
		if !more {
			break
		}
	}
	s.log.add(s, "closed by %s", strings.Join(by, " < "))
	return s.TCPConn.Close()
}
