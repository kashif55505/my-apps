// Temporary: measures how Google Drive behaves with different connection strategies.
package main

import (
	"context"
	"crypto/tls"
	"fmt"
	"io"
	"net/http"
	"os"
	"sync"
	"sync/atomic"
	"time"
)

const ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

func client(h2 bool) *http.Client {
	tr := &http.Transport{Proxy: http.ProxyFromEnvironment, MaxIdleConnsPerHost: 64, DisableCompression: true, ResponseHeaderTimeout: 30 * time.Second}
	if h2 {
		tr.ForceAttemptHTTP2 = true
	} else {
		tr.TLSNextProto = map[string]func(string, *tls.Conn) http.RoundTripper{}
	}
	return &http.Client{Transport: tr}
}

func probe(u string) (string, int64) {
	req, _ := http.NewRequest("GET", u, nil)
	req.Header.Set("User-Agent", ua)
	req.Header.Set("Range", "bytes=0-")
	resp, err := client(false).Do(req)
	if err != nil {
		fmt.Println("probe error:", err)
		return "", 0
	}
	defer resp.Body.Close()
	fmt.Printf("probe: %d %s\n  final: %s\n", resp.StatusCode, resp.Proto, resp.Request.URL.Host)
	for _, k := range []string{"Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Content-Disposition", "Etag", "Last-Modified", "Server"} {
		fmt.Printf("  %s: %s\n", k, resp.Header.Get(k))
	}
	return resp.Request.URL.String(), resp.ContentLength
}

func mode(name, u string, size int64, conns int, h2 bool, dur time.Duration) {
	c := client(h2)
	ctx, cancel := context.WithTimeout(context.Background(), dur)
	defer cancel()
	var total int64
	var mu sync.Mutex
	codes := map[string]int{}
	var wg sync.WaitGroup
	part := size / int64(conns)
	t0 := time.Now()
	for i := 0; i < conns; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			s := int64(i) * part
			for ctx.Err() == nil {
				req, _ := http.NewRequestWithContext(ctx, "GET", u, nil)
				req.Header.Set("User-Agent", ua)
				req.Header.Set("Range", fmt.Sprintf("bytes=%d-%d", s, s+part-1))
				resp, err := c.Do(req)
				key := ""
				if err != nil {
					key = "err"
				} else {
					key = fmt.Sprintf("%d/%s", resp.StatusCode, resp.Proto)
				}
				mu.Lock()
				codes[key]++
				mu.Unlock()
				if err != nil {
					time.Sleep(500 * time.Millisecond)
					continue
				}
				n, _ := io.Copy(io.Discard, resp.Body)
				resp.Body.Close()
				atomic.AddInt64(&total, n)
				s += n
				if resp.StatusCode != 206 {
					time.Sleep(500 * time.Millisecond)
				}
				if s >= int64(i+1)*part {
					return
				}
			}
		}(i)
	}
	wg.Wait()
	secs := time.Since(t0).Seconds()
	fmt.Printf("%-22s %6.1f MB in %4.1fs = %6.2f MB/s  responses %v\n", name, float64(total)/1048576, secs, float64(total)/1048576/secs, codes)
}

func main() {
	for _, id := range os.Args[1:] {
		u := "https://drive.usercontent.google.com/download?id=" + id + "&export=download&confirm=t"
		fmt.Println("==== file", id)
		final, size := probe(u)
		if size <= 0 {
			continue
		}
		fmt.Printf("  size %.1f MB\n", float64(size)/1048576)
		for round := 1; round <= 2; round++ {
			mode("1 conn  http/1.1", final, size, 1, false, 20*time.Second)
			mode("1 conn  http/2", final, size, 1, true, 20*time.Second)
			mode("4 conns http/1.1", final, size, 4, false, 20*time.Second)
			mode("8 conns http/1.1", final, size, 8, false, 20*time.Second)
			mode("16 conns http/1.1", final, size, 16, false, 20*time.Second)
			mode("16 streams http/2", final, size, 16, true, 20*time.Second)
		}
	}
}
