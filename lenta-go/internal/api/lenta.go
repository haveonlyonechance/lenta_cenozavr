package api

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/url"
	"strings"

	http "github.com/bogdanfinn/fhttp"
	http_client "github.com/bogdanfinn/tls-client"
	"github.com/bogdanfinn/tls-client/profiles"
	"github.com/google/uuid"
)

const (
	BaseURL              = "https://lenta.com"
	catalogPath          = "/api-gateway/v1/catalog/items"
	deliveryModeSetPath  = "/api-gateway/v1/delivery/mode/set"
	productPathFmt       = "/product/%s-%s/"
)

type Client struct {
	http      http_client.HttpClient
	deviceID  string
	sessionTk string
	userSess  string
	domain    string
}

type Options struct {
	ProxyURL string
	Cookies  map[string]string
	Domain   string //
}

func NewClient(opts Options) (*Client, error) {
	clientOpts := []http_client.HttpClientOption{
		http_client.WithTimeoutSeconds(30),
		http_client.WithClientProfile(profiles.Chrome_131),
		http_client.WithCookieJar(http_client.NewCookieJar()),
	}
	if opts.ProxyURL != "" {
		clientOpts = append(clientOpts, http_client.WithProxyUrl(opts.ProxyURL))
	}

	hc, err := http_client.NewHttpClient(http_client.NewNoopLogger(), clientOpts...)
	if err != nil {
		return nil, fmt.Errorf("tls-client init: %w", err)
	}

	domain := opts.Domain
	if domain == "" {
		domain = "moscow"
	}

	c := &Client{
		http:      hc,
		deviceID:  uuid.NewString(),
		sessionTk: randomHex(32),
		userSess:  uuid.NewString(),
		domain:    domain,
	}

	if v, ok := opts.Cookies["UserSessionId"]; ok && v != "" {
		c.userSess = v
	}
	if v, ok := opts.Cookies["Utk_DvcGuid"]; ok && v != "" {
		c.deviceID = v
	}
	if v, ok := opts.Cookies["Utk_SessionToken"]; ok && v != "" {
		c.sessionTk = v
	}

	if len(opts.Cookies) > 0 {
		u, _ := url.Parse(BaseURL)
		var cs []*http.Cookie
		for k, v := range opts.Cookies {
			cs = append(cs, &http.Cookie{Name: k, Value: v, Domain: ".lenta.com", Path: "/"})
		}
		c.http.SetCookies(u, cs)
	}

	return c, nil
}


func (c *Client) baseHeaders() http.Header {
	h := http.Header{}
	h.Set("accept", "application/json")
	h.Set("accept-language", "ru-RU,ru;q=0.9,en;q=0.8")
	h.Set("content-type", "application/json")
	h.Set("origin", BaseURL)
	h.Set("referer", BaseURL+"/")
	h.Set("user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")
	h.Set("sec-ch-ua", `"Google Chrome";v="147", "Not.A/Brand";v="8", "Chromium";v="147"`)
	h.Set("sec-ch-ua-mobile", "?0")
	h.Set("sec-ch-ua-platform", `"Windows"`)
	h.Set("sec-fetch-dest", "empty")
	h.Set("sec-fetch-mode", "cors")
	h.Set("sec-fetch-site", "same-origin")
	h.Set("client", "angular_web_0.0.2")
	h.Set("deviceid", c.deviceID)
	h.Set("sessiontoken", c.sessionTk)
	h.Set("x-device-id", c.deviceID)
	h.Set("x-device-brand", "")
	h.Set("x-device-name", "")
	h.Set("x-device-os", "Web")
	h.Set("x-device-os-version", "12.4.8")
	h.Set("x-device-web-platform", "desktop_web")
	h.Set("x-platform", "omniweb")
	h.Set("x-retail-brand", "lo")
	h.Set("x-domain", c.domain)
	h.Set("x-delivery-mode", "pickup")
	h.Set("x-organization-id", "")
	h.Set("x-user-session-id", c.userSess)
	return h
}

func (c *Client) doJSON(method, path string, body any, out any) (int, error) {
	var bodyReader io.Reader
	if body != nil {
		b, err := json.Marshal(body)
		if err != nil {
			return 0, err
		}
		bodyReader = bytes.NewReader(b)
	}

	req, err := http.NewRequest(method, BaseURL+path, bodyReader)
	if err != nil {
		return 0, err
	}
	req.Header = c.baseHeaders()

	resp, err := c.http.Do(req)
	if err != nil {
		return 0, err
	}
	defer resp.Body.Close()

	respBody, _ := io.ReadAll(resp.Body)
	if resp.StatusCode >= 400 {
		preview := string(respBody)
		if len(preview) > 300 {
			preview = preview[:300] + "..."
		}
		return resp.StatusCode, fmt.Errorf("HTTP %d: %s", resp.StatusCode, preview)
	}
	if out != nil && len(respBody) > 0 {
		if err := json.Unmarshal(respBody, out); err != nil {
			return resp.StatusCode, fmt.Errorf("decode JSON: %w (body=%s)", err, truncate(string(respBody), 200))
		}
	}
	return resp.StatusCode, nil
}

func (c *Client) SetDeliveryMode(storeID int) error {
	body := map[string]any{"type": "pickup", "storeId": storeID}
	if _, err := c.doJSON("POST", deliveryModeSetPath, body, nil); err != nil {
		return fmt.Errorf("set delivery mode store=%d: %w", storeID, err)
	}
	return nil
}

// FetchCategory собирает все товары категории через пагинацию.
// Если у категории есть подкатегории (response.categories not empty), а items пуст,
// нужно идти по child id'шкам - это отражено в caller
func (c *Client) FetchCategory(categoryID int, limit int) (*CatalogResponse, error) {
	if limit <= 0 {
		limit = 40
	}
	var combined CatalogResponse
	offset := 0
	for {
		req := CatalogRequest{
			CategoryID: categoryID,
			Filters:    CatalogFilters{Checkbox: []any{}, MultiCheckbox: []any{}, Range: []any{}},
			Sort:       CatalogSort{Type: "popular", Order: "desc"},
			Limit:      limit,
			Offset:     offset,
		}
		var resp CatalogResponse
		if _, err := c.doJSON("POST", catalogPath, req, &resp); err != nil {
			return nil, fmt.Errorf("category=%d offset=%d: %w", categoryID, offset, err)
		}
		if offset == 0 {
			combined.Total = resp.Total
			combined.Categories = resp.Categories
		}
		combined.Items = append(combined.Items, resp.Items...)
		if len(resp.Items) == 0 || len(combined.Items) >= resp.Total {
			break
		}
		offset += limit
	}
	return &combined, nil
}

func buildProductURL(baseURL, slug string, id int) string {
	if slug == "" {
		return ""
	}
	idStr := fmt.Sprintf("%d", id)
	if len(idStr) < 6 {
		idStr = strings.Repeat("0", 6-len(idStr)) + idStr
	}
	return fmt.Sprintf(baseURL+productPathFmt, slug, idStr)
}

func randomHex(n int) string {
	b := make([]byte, n/2)
	_, _ = rand.Read(b)
	return strings.ToUpper(hex.EncodeToString(b))
}

func truncate(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n] + "..."
}
