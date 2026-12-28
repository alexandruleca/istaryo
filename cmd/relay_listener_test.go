package cmd

import (
	"context"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"slices"
	"strings"
	"sync/atomic"
	"testing"
	"testing/synctest"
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

func TestRelayKeepsAClientWhoseFirstReadsWereAborted(t *testing.T) {
	const burst = 8
	aborted := new(atomic.Int32)
	joined := make(chan struct{})
	srv := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		conn, err := websocket.Accept(w, r, nil)
		if err != nil {
			return
		}
		defer conn.CloseNow()
		close(joined)
		kind, data, err := conn.Read(r.Context())
		if err == nil {
			_ = conn.Write(r.Context(), kind, data)
		}
	}))
	srv.Listener = retryListener{abortingListener{srv.Listener, burst, aborted}}
	srv.Start()
	t.Cleanup(srv.Close)

	ctx, cancel := context.WithTimeout(context.Background(), testtime.Slack(10*time.Second))
	defer cancel()
	conn, _, err := websocket.Dial(ctx, "ws"+strings.TrimPrefix(srv.URL, "http"), nil)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.CloseNow()
	// The client has the 101 before net/http ends its background read. A
	// message sent in between ends that read instead, and no deadline does.
	select {
	case <-joined:
	case <-ctx.Done():
		t.Fatal(ctx.Err())
	}
	if err := conn.Write(ctx, websocket.MessageText, []byte("hello")); err != nil {
		t.Fatal(err)
	}
	if _, got, err := conn.Read(ctx); err != nil || string(got) != "hello" {
		t.Fatalf("the relay's answer was %q, %v", got, err)
	}
	if aborted.Load() != burst {
		t.Fatalf("%d reads were aborted, want %d: the test did not reach the fault", aborted.Load(), burst)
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
	burst := func(n int, after ...error) []error {
		return append(slices.Repeat([]error{aborted}, n), after...)
	}
	for name, c := range map[string]struct {
		errs  []error
		want  error
		reads int
	}{
		"data":            {nil, nil, 1},
		"aborted once":    {burst(1), nil, 2},
		"a burst":         {burst(20), nil, 21},
		"deadline":        {[]error{os.ErrDeadlineExceeded}, os.ErrDeadlineExceeded, 1},
		"closed":          {[]error{net.ErrClosed}, net.ErrClosed, 1},
		"end":             {[]error{io.EOF}, io.EOF, 1},
		"aborted, closed": {burst(1, net.ErrClosed), net.ErrClosed, 2},
		"burst, deadline": {burst(20, os.ErrDeadlineExceeded), os.ErrDeadlineExceeded, 21},
	} {
		t.Run(name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				inner := &readsSocket{errs: c.errs}
				n, err := (&retrySocket{inner}).Read(make([]byte, 8))
				if !errors.Is(err, c.want) || (err == nil) != (n == 4) || inner.reads != c.reads {
					t.Fatalf("read %d bytes, %v in %d reads; want %v in %d", n, err, inner.reads, c.want, c.reads)
				}
			})
		})
	}
}

func TestRelayGivesUpASocketWhoseReadsAreAlwaysAborted(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		inner := &readsSocket{errs: slices.Repeat([]error{windowsReadAborted}, 1000)}
		began := time.Now()
		_, err := (&retrySocket{inner}).Read(make([]byte, 8))
		took := time.Since(began)
		if !errors.Is(err, windowsReadAborted) {
			t.Fatalf("the read ended with %v, want the aborted read's error", err)
		}
		if took < relayRetryFor || took > relayRetryFor+relayRetryPause {
			t.Fatalf("gave up after %v, want about %v", took, relayRetryFor)
		}
		if most := int(relayRetryFor/relayRetryPause) + 10; inner.reads > most {
			t.Fatalf("read %d times in %v, want %d at most: it spins", inner.reads, took, most)
		}
	})
}
