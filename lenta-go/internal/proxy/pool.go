// Простой round-robin пул прокси.
//
// Формат файла proxies.txt (по одному прокси на строку):
//
//	http://user:pass@host:port
//	socks5://host:port
//	host:port
package proxy

import (
	"bufio"
	"fmt"
	"os"
	"strings"
	"sync/atomic"
)

type Pool struct {
	urls []string
	idx  uint64
}

func LoadFromFile(path string) (*Pool, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()

	var urls []string
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		if !strings.Contains(line, "://") {
			line = "http://" + line
		}
		urls = append(urls, line)
	}
	if err := sc.Err(); err != nil {
		return nil, err
	}
	if len(urls) == 0 {
		return nil, fmt.Errorf("no proxies in %s", path)
	}
	return &Pool{urls: urls}, nil
}

// Next возвращает следующий прокси
func (p *Pool) Next() string {
	if p == nil || len(p.urls) == 0 {
		return ""
	}
	i := atomic.AddUint64(&p.idx, 1) - 1
	return p.urls[i%uint64(len(p.urls))]
}

func (p *Pool) Size() int {
	if p == nil {
		return 0
	}
	return len(p.urls)
}
