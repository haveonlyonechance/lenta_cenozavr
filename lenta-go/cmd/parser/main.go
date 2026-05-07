// go run ./cmd/parser -categories=754,777 -max-items=50
// go run ./cmd/parser -categories=754 -proxies=proxies.txt -out-dir=./output
package main

import (
	"context"
	"flag"
	"fmt"
	"log/slog"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"github.com/lenta-cenozavr/parser/internal/api"
	"github.com/lenta-cenozavr/parser/internal/proxy"
	"github.com/lenta-cenozavr/parser/internal/solver"
	"github.com/lenta-cenozavr/parser/internal/store"
)

func main() {
	var (
		categoriesArg = flag.String("categories", "", "comma-separated category IDs (e.g. 754,777)")
		proxiesPath   = flag.String("proxies", "", "path to proxies.txt (REQUIRED for production)")
		outDir        = flag.String("out-dir", "output", "directory for JSON/CSV output")
		headless      = flag.Bool("headless", false, "run Chrome headless (less reliable against Qrator)")
		limit         = flag.Int("limit", 40, "items per page in catalog requests (40 matches real Chrome)")
		maxItems      = flag.Int("max-items", 0, "stop after N items per category (0 = no limit)")
		pythonExec    = flag.String("python", "", "path to python executable (default: auto-detect .venv)")
		solverScript  = flag.String("solver-script", "", "path to challenge_solver.py (default: auto-detect)")
		storeID       = flag.Int("store-id", 3149, "Lenta store ID (default 3149 = ТК124 в Москве)")
	)
	flag.Parse()

	logger := slog.New(slog.NewTextHandler(os.Stderr, &slog.HandlerOptions{Level: slog.LevelInfo}))

	if *categoriesArg == "" {
		logger.Error("--categories is required (comma-separated IDs, e.g. 754)")
		os.Exit(2)
	}
	categories, err := parseCategoryIDs(*categoriesArg)
	if err != nil {
		logger.Error("invalid --categories", "err", err)
		os.Exit(2)
	}

	var pool *proxy.Pool
	if *proxiesPath != "" {
		pool, err = proxy.LoadFromFile(*proxiesPath)
		if err != nil {
			logger.Error("load proxies", "err", err)
			os.Exit(1)
		}
		logger.Info("proxy pool loaded", "size", pool.Size())
	} else {
		logger.Warn("no --proxies file — running WITHOUT proxy (production must use proxies)")
	}

	if err := os.MkdirAll(*outDir, 0o755); err != nil {
		logger.Error("mkdir output", "err", err)
		os.Exit(1)
	}

	logger.Info("solving Qrator challenge via patchright (subprocess)", "headless", *headless)
	solveCtx, cancel := context.WithTimeout(context.Background(), 120*time.Second)
	defer cancel()
	solveProxy := pickProxy(pool)
	res, err := solver.SolveChallenge(solveCtx, solver.Options{
		Headless:     *headless,
		ProxyURL:     solveProxy,
		Timeout:      80 * time.Second,
		PythonExec:   *pythonExec,
		SolverScript: *solverScript,
	})
	if err != nil {
		logger.Error("challenge solve failed", "err", err)
		os.Exit(1)
	}
	logger.Info("challenge solved", "qrator_jsid_present", res.Cookies["qrator_jsid"] != "", "cookies_count", len(res.Cookies))

	apiProxy := pickProxy(pool)
	cli, err := api.NewClient(api.Options{
		ProxyURL: apiProxy,
		Cookies:  res.Cookies,
		Domain:   "moscow",
	})
	if err != nil {
		logger.Error("api client init", "err", err)
		os.Exit(1)
	}

	if err := cli.SetDeliveryMode(*storeID); err != nil {
		logger.Error("set delivery mode", "err", err)
		os.Exit(1)
	}
	logger.Info("delivery mode set", "store_id", *storeID)

	totalProducts := 0
	for _, catID := range categories {
		logger.Info("fetching category", "id", catID)
		resp, err := cli.FetchCategory(catID, *limit)
		if err != nil {
			logger.Error("fetch category", "id", catID, "err", err)
			continue
		}
		items := resp.Items
		if *maxItems > 0 && len(items) > *maxItems {
			items = items[:*maxItems]
		}

		if len(items) == 0 && len(resp.Categories) > 0 {
			subIDs := make([]string, 0, len(resp.Categories))
			for _, sc := range resp.Categories {
				subIDs = append(subIDs, fmt.Sprintf("%d=%s", sc.ID, sc.Slug))
			}
			logger.Warn("category has only subcategories, use one of them",
				"id", catID, "subcategories", strings.Join(subIDs, ", "))
			continue
		}

		products := make([]api.NormalizedProduct, 0, len(items))
		for _, it := range items {
			products = append(products, it.Normalize(catID, api.BaseURL))
		}

		ts := time.Now().Format("2006-01-02_15-04-05")
		jsonPath := filepath.Join(*outDir, fmt.Sprintf("lenta_cat%d_%s.json", catID, ts))
		csvPath := filepath.Join(*outDir, fmt.Sprintf("lenta_cat%d_%s.csv", catID, ts))
		if err := store.WriteJSON(jsonPath, products); err != nil {
			logger.Error("write json", "err", err)
		}
		if err := store.WriteCSV(csvPath, products); err != nil {
			logger.Error("write csv", "err", err)
		}
		logger.Info("category dumped", "id", catID, "items", len(products), "json", jsonPath, "csv", csvPath)
		totalProducts += len(products)
	}

	logger.Info("done", "categories", len(categories), "total_products", totalProducts)
}

func parseCategoryIDs(s string) ([]int, error) {
	parts := strings.Split(s, ",")
	out := make([]int, 0, len(parts))
	for _, p := range parts {
		p = strings.TrimSpace(p)
		if p == "" {
			continue
		}
		v, err := strconv.Atoi(p)
		if err != nil {
			return nil, fmt.Errorf("not an integer: %q", p)
		}
		out = append(out, v)
	}
	if len(out) == 0 {
		return nil, fmt.Errorf("empty list")
	}
	return out, nil
}

func pickProxy(p *proxy.Pool) string {
	if p == nil {
		return ""
	}
	return p.Next()
}
