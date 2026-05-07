package api

type CatalogRequest struct {
	CategoryID int            `json:"categoryId"`
	Filters    CatalogFilters `json:"filters"`
	Sort       CatalogSort    `json:"sort"`
	Limit      int            `json:"limit"`
	Offset     int            `json:"offset"`
}

type CatalogFilters struct {
	Checkbox      []any `json:"checkbox"`
	MultiCheckbox []any `json:"multicheckbox"`
	Range         []any `json:"range"`
}

type CatalogSort struct {
	Type  string `json:"type"`
	Order string `json:"order"`
}

type CatalogResponse struct {
	Items      []Item    `json:"items"`
	Total      int       `json:"total"`
	Categories []SubCat  `json:"categories"`
}

type SubCat struct {
	ID       int    `json:"id"`
	Name     string `json:"name"`
	Slug     string `json:"slug"`
	ParentID int    `json:"parentId"`
	Level    int    `json:"level"`
}

type Item struct {
	ID      int     `json:"id"`
	Slug    string  `json:"slug"`
	Name    string  `json:"name"`
	StoreID int     `json:"storeId"`
	Prices  Prices  `json:"prices"`
}

type Prices struct {
	Price        int  `json:"price"`
	PriceRegular int  `json:"priceRegular"`
	Cost         int  `json:"cost"`
	CostRegular  int  `json:"costRegular"`
}

type NormalizedProduct struct {
	ID           int     `json:"id"`
	Name         string  `json:"name"`
	PriceRub     float64 `json:"price_rub"`
	PriceRegular float64 `json:"price_regular_rub"`
	URL          string  `json:"url"`
	StoreID      int     `json:"store_id"`
	CategoryID   int     `json:"category_id"`
}

func (i Item) Normalize(categoryID int, baseURL string) NormalizedProduct {
	return NormalizedProduct{
		ID:           i.ID,
		Name:         i.Name,
		PriceRub:     float64(i.Prices.Price) / 100.0,
		PriceRegular: float64(i.Prices.PriceRegular) / 100.0,
		URL:          buildProductURL(baseURL, i.Slug, i.ID),
		StoreID:      i.StoreID,
		CategoryID:   categoryID,
	}
}
