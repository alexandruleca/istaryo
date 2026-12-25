package cmd

import (
	"context"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"nhooyr.io/websocket"

	"github.com/hunter/imprint/internal/testtime"
)

// abortingListener's connections fail reads as Windows does: the read after
// one that a deadline ended is aborted, aborts times over.
type abortingListener struct {
	net.Listener
	aborts  int32
	aborted *atomic.Int32
}

func (l abortingListener) Accept() (net.Conn, error) {
	conn, err := l.Listener.Accept()
	if err != nil {
		return nil, err
	}
	return &abortingSocket{TCPConn: conn.(*net.TCPConn), l: l}, nil
}

type abortingSocket struct {
	*net.TCPConn
	l    abortingListener
	left atomic.Int32
}

func (s *abortingSocket) Read(p []byte) (int, error) {
	if s.left.Load() > 0 {
		s.left.Add(-1)
		s.l.aborted.Add(1)
		return 0, &net.OpError{Op: "read", Net: "tcp", Err: os.NewSyscallError("wsarecv", windowsReadAborted)}
	}
	n, err := s.TCPConn.Read(p)
	if errors.Is(err, os.ErrDeadlineExceeded) {
		s.left.Store(s.l.aborts)
	}
	return n, err
}

func TestRelayKeepsAClientWhoseFirstReadWasAborted(t *testing.T) {
	aborted := new(atomic.Int32)
	srv := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		conn, err := websocket.Accept(w, r, nil)
		if err != nil {
			return
		}
		defer conn.CloseNow()
		kind, data, err := conn.Read(r.Context())
		if err == nil {
			_ = conn.Write(r.Context(), kind, data)
		}
	}))
	srv.Listener = retryListener{abortingListener{srv.Listener, 2, aborted}}
	srv.Start()
	t.Cleanup(srv.Close)

	ctx, cancel := context.WithTimeout(context.Background(), testtime.Slack(10*time.Second))
	defer cancel()
	conn, _, err := websocket.Dial(ctx, "ws"+strings.TrimPrefix(srv.URL, "http"), nil)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.CloseNow()
	if err := conn.Write(ctx, websocket.MessageText, []byte("hello")); err != nil {
		t.Fatal(err)
	}
	if _, got, err := conn.Read(ctx); err != nil || string(got) != "hello" {
		t.Fatalf("the relay's answer was %q, %v", got, err)
	}
	if aborted.Load() != 2 {
		t.Fatalf("%d reads were aborted, want 2: the test did not reach the fault", aborted.Load())
	}
}

// readsSocket answers each Read with the next of errs, then with data.
type readsSocket struct {
	relaySocket
	errs  []error
	reads int
}

func (s *readsSocket) Read(p []byte) (int, error) {
	s.reads++
	if len(s.errs) > 0 {
		err := s.errs[0]
		s.errs = s.errs[1:]
		return 0, err
	}
	return copy(p, "data"), nil
}

func TestRelayRetriesOnlyAbortedReads(t *testing.T) {
	aborted := &net.OpError{Op: "read", Err: os.NewSyscallError("wsarecv", windowsReadAborted)}
	always := make([]error, 100)
	for i := range always {
		always[i] = aborted
	}
	for name, c := range map[string]struct {
		errs  []error
		want  error
		reads int
	}{
		"data":            {nil, nil, 1},
		"aborted once":    {[]error{aborted}, nil, 2},
		"always aborted":  {always, windowsReadAborted, 1 + relayReadRetries},
		"deadline":        {[]error{os.ErrDeadlineExceeded}, os.ErrDeadlineExceeded, 1},
		"closed":          {[]error{net.ErrClosed}, net.ErrClosed, 1},
		"end":             {[]error{io.EOF}, io.EOF, 1},
		"aborted, closed": {[]error{aborted, net.ErrClosed}, net.ErrClosed, 2},
	} {
		t.Run(name, func(t *testing.T) {
			inner := &readsSocket{errs: c.errs}
			n, err := (&retrySocket{inner}).Read(make([]byte, 8))
			if !errors.Is(err, c.want) || (err == nil) != (n == 4) || inner.reads != c.reads {
				t.Fatalf("read %d bytes, %v in %d reads; want %v in %d", n, err, inner.reads, c.want, c.reads)
			}
		})
	}
}
