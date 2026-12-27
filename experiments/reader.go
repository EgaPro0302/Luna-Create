// Benchmark only. Loopback fixture is explicitly selected by the harness.
package main

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"os/signal"
	"regexp"
	"sync"
	"time"
)

type Request struct {
	Version int
	Origin  string
	Cancel  int
}
type Result struct {
	Index  int
	Status int
	Size   int
	Error  string
}

func main() {
	var req Request
	if json.NewDecoder(io.LimitReader(os.Stdin, 1024)).Decode(&req) != nil || req.Version != 1 ||
		!regexp.MustCompile("^http://127[.]0[.]0[.]1:[0-9]{4,5}$").MatchString(req.Origin) {
		os.Exit(2)
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	ctx, cancel := context.WithTimeout(ctx, 4*time.Second)
	defer cancel()
	if req.Cancel > 0 && req.Cancel < 4000 {
		time.AfterFunc(time.Duration(req.Cancel)*time.Millisecond, cancel)
	}
	client := &http.Client{Timeout: 2 * time.Second, Transport: &http.Transport{DisableCompression: true}, CheckRedirect: func(r *http.Request, via []*http.Request) error { return http.ErrUseLastResponse }}
	slots := make(chan bool, 2)
	var wg sync.WaitGroup
	var rows [5]Result
	for i := range rows {
		wg.Add(1)
		go func(n int) {
			defer wg.Done()
			slots <- true
			defer func() { <-slots }()
			row := &rows[n]
			row.Index = n
			url := req.Origin + "/page/" + string(rune('0'+n))
			r, err := http.NewRequestWithContext(ctx, "GET", url, nil)
			if err != nil {
				row.Error = "request"
				return
			}
			res, err := client.Do(r)
			if err != nil {
				row.Error = "transport"
				return
			}
			defer res.Body.Close()
			row.Status = res.StatusCode
			data, err := io.ReadAll(io.LimitReader(res.Body, 512001))
			if err != nil || len(data) > 512000 || res.StatusCode != 200 {
				row.Error = "response"
				return
			}
			row.Size = len(data)
		}(i)
	}
	wg.Wait()
	json.NewEncoder(os.Stdout).Encode(rows)
}
