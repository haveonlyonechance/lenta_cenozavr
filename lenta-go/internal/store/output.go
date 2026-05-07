package store

import (
	"encoding/csv"
	"encoding/json"
	"fmt"
	"os"
	"strconv"

	"github.com/lenta-cenozavr/parser/internal/api"
)

func WriteJSON(path string, products []api.NormalizedProduct) error {
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	defer f.Close()
	enc := json.NewEncoder(f)
	enc.SetIndent("", "  ")
	enc.SetEscapeHTML(false)
	return enc.Encode(products)
}

func WriteCSV(path string, products []api.NormalizedProduct) error {
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	defer f.Close()

	if _, err := f.Write([]byte{0xEF, 0xBB, 0xBF}); err != nil {
		return err
	}

	w := csv.NewWriter(f)
	defer w.Flush()

	if err := w.Write([]string{"id", "name", "price_rub", "price_regular_rub", "url", "store_id", "category_id"}); err != nil {
		return err
	}
	for _, p := range products {
		row := []string{
			strconv.Itoa(p.ID),
			p.Name,
			strconv.FormatFloat(p.PriceRub, 'f', 2, 64),
			strconv.FormatFloat(p.PriceRegular, 'f', 2, 64),
			p.URL,
			strconv.Itoa(p.StoreID),
			strconv.Itoa(p.CategoryID),
		}
		if err := w.Write(row); err != nil {
			return fmt.Errorf("csv write: %w", err)
		}
	}
	return w.Error()
}
