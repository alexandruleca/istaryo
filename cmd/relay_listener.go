package cmd

import (
	"errors"
	"io"
	"net"
	"runtime"
	"syscall"
)

// windowsReadAborted is ERROR_OPERATION_ABORTED, which package syscall names
// only on Windows.
const windowsReadAborted = syscall.Errno(995)

// relayReadRetries is how often one Read starts again. The limit keeps a
// socket that only ever fails from spinning.
const relayReadRetries = 5

// relayListener returns the listener a relay serves its clients from.
//
// net/http ends its background read of a connection by a deadline when a
// handler takes the connection over, as for each WebSocket. On Windows the
// first read after that now and then fails with ERROR_OPERATION_ABORTED,
// though no deadline is set and nothing closed the connection. The WebSocket
// library ends a client on any read error, so the client would be dropped
// milliseconds after it joined (T-ptjrp).
func relayListener(l net.Listener) net.Listener {
	if runtime.GOOS != "windows" {
		return l
	}
	return retryListener{l}
}

type retryListener struct{ net.Listener }

func (l retryListener) Accept() (net.Conn, error) {
	conn, err := l.Listener.Accept()
	if err != nil {
		return nil, err
	}
	if socket, ok := conn.(relaySocket); ok {
		return &retrySocket{socket}, nil
	}
	return conn, nil
}

// relaySocket is what net/http uses of a TCP connection. It leaves out
// WriterTo, through which io.Copy would read past retrySocket.Read.
type relaySocket interface {
	net.Conn
	io.ReaderFrom
	CloseWrite() error
}

type retrySocket struct{ relaySocket }

// Read starts an aborted read again. A read that a deadline or Close ended
// reports that instead, so neither is retried.
func (s *retrySocket) Read(p []byte) (int, error) {
	n, err := s.relaySocket.Read(p)
	for range relayReadRetries {
		if n > 0 || !errors.Is(err, windowsReadAborted) {
			break
		}
		n, err = s.relaySocket.Read(p)
	}
	return n, err
}
