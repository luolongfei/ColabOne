package controller

import (
	"context"
	"math"
	"sort"
	"strings"
)

const (
	colabOneHubRepoMetaTTLSeconds          = 15 * 60.0 // 15 minutes
	colabOneHubRepoMetaFailCooldownSeconds = 5 * 60.0  // 5 minutes cooldown for 404/private/offline repos
	colabOneHubRepoMetaMaxEntries          = 120
	colabOneHubRepoMetaMaxBatch            = 40
)

func colabOneIsValidRepoSlug(repo string) bool {
	if !reRepoSlug.MatchString(repo) {
		return false
	}
	owner, name, ok := strings.Cut(repo, "/")
	if !ok {
		return false
	}
	return owner != "." && owner != ".." && name != "." && name != ".."
}

func colabOneNormalizeHubRepoMeta(raw map[string]any, fallbackRepo string) map[string]any {
	if raw == nil {
		return nil
	}
	repo := strings.Trim(strings.TrimSpace(asString(raw["repo"])), "/")
	if !colabOneIsValidRepoSlug(repo) {
		repo = strings.Trim(strings.TrimSpace(fallbackRepo), "/")
	}
	if !colabOneIsValidRepoSlug(repo) {
		return nil
	}
	dl, _ := asInt(raw["downloads"])
	if dl < 0 {
		dl = 0
	}
	likes, _ := asInt(raw["likes"])
	if likes < 0 {
		likes = 0
	}
	entry := map[string]any{
		"repo":      repo,
		"downloads": dl,
		"likes":     likes,
	}
	if updated := truncateRunes(asTrimmedString(raw["updated"]), 40); updated != "" {
		entry["updated"] = updated
	}
	if asBool(raw["gated"]) {
		entry["gated"] = true
	}
	if params := truncateRunes(asTrimmedString(raw["params"]), 32); params != "" {
		entry["params"] = params
	}
	if family := truncateRunes(asTrimmedString(raw["family"]), 48); family != "" {
		entry["family"] = family
	}
	if license := truncateRunes(asTrimmedString(raw["license"]), 48); license != "" {
		entry["license"] = license
	}
	if fetchedAt, ok := asFloat(raw["fetched_at"]); ok && !math.IsNaN(fetchedAt) && !math.IsInf(fetchedAt, 0) && fetchedAt > 0 {
		entry["fetched_at"] = fetchedAt
	}
	return entry
}

func (c *ColabOneController) cacheHubRepoMetaLocked(raw map[string]any, requestedRepo string, stampNow bool, authoritative bool) bool {
	norm := colabOneNormalizeHubRepoMeta(raw, requestedRepo)
	if norm == nil {
		return false
	}
	if stampNow {
		norm["fetched_at"] = nowUnixFloat()
	} else if _, hasTS := norm["fetched_at"]; !hasTS {
		norm["fetched_at"] = nowUnixFloat()
	}
	canonicalKey := strings.ToLower(asString(norm["repo"]))
	reqKey := strings.ToLower(strings.Trim(strings.TrimSpace(requestedRepo), "/"))
	if !colabOneIsValidRepoSlug(reqKey) {
		reqKey = canonicalKey
	}

	prev := c.hubRepoMeta[canonicalKey]
	if prev == nil && reqKey != canonicalKey {
		prev = c.hubRepoMeta[reqKey]
	}
	if prev != nil {
		if !authoritative {
			if _, hasDownloads := raw["downloads"]; !hasDownloads {
				norm["downloads"] = asIntOrZero(prev["downloads"])
			}
			if _, hasLikes := raw["likes"]; !hasLikes {
				norm["likes"] = asIntOrZero(prev["likes"])
			}
		}
		for _, k := range []string{"updated", "params", "family", "license"} {
			if asTrimmedString(norm[k]) == "" && asTrimmedString(prev[k]) != "" {
				norm[k] = prev[k]
			}
		}
		if !asBool(norm["gated"]) && asBool(prev["gated"]) {
			if _, explicitlyPassed := raw["gated"]; !explicitlyPassed {
				norm["gated"] = true
			}
		}
	}

	c.hubRepoMeta[canonicalKey] = norm
	delete(c.hubRepoMetaFailedAt, canonicalKey)
	if reqKey != canonicalKey {
		// Mirror under the originally requested repo slug so redirected/renamed
		// Hugging Face repositories hit cache cleanly without refetch loops.
		c.hubRepoMeta[reqKey] = deepCopyMap(norm)
		delete(c.hubRepoMetaFailedAt, reqKey)
	}

	// Keep matching commonRepos entries synchronized with latest downloads/likes.
	dl, _ := asInt(norm["downloads"])
	likes, _ := asInt(norm["likes"])
	for _, bm := range c.commonRepos {
		bmLow := strings.ToLower(strings.Trim(strings.TrimSpace(asString(bm["repo"])), "/"))
		if bmLow == canonicalKey || bmLow == reqKey {
			if authoritative || dl > 0 || asIntOrZero(bm["downloads"]) == 0 {
				bm["downloads"] = dl
			}
			if authoritative || likes > 0 || asIntOrZero(bm["likes"]) == 0 {
				bm["likes"] = likes
			}
		}
	}
	return true
}

func asIntOrZero(v any) int {
	n, _ := asInt(v)
	return n
}

func (c *ColabOneController) pruneHubRepoMetaLocked(presets []map[string]any) {
	if len(c.hubRepoMeta) <= colabOneHubRepoMetaMaxEntries {
		return
	}
	pinned := make(map[string]bool)
	for _, bm := range c.commonRepos {
		if r := strings.ToLower(asTrimmedString(bm["repo"])); r != "" {
			pinned[r] = true
		}
	}
	for _, cm := range c.customModels {
		if r, _ := colabOnePrimaryModelFile(cm); r != "" {
			pinned[strings.ToLower(r)] = true
		}
	}
	for _, pm := range presets {
		if r, _ := colabOnePrimaryModelFile(pm); r != "" {
			pinned[strings.ToLower(r)] = true
		}
	}
	if c.lastModelDeploy != nil {
		if r := strings.ToLower(asTrimmedString(c.lastModelDeploy["repo"])); r != "" {
			pinned[r] = true
		}
	}

	type kv struct {
		key string
		ts  float64
	}
	evictable := make([]kv, 0, len(c.hubRepoMeta))
	for k, v := range c.hubRepoMeta {
		if pinned[k] {
			continue
		}
		ts, _ := asFloat(v["fetched_at"])
		evictable = append(evictable, kv{key: k, ts: ts})
	}
	sort.Slice(evictable, func(i, j int) bool {
		return evictable[i].ts < evictable[j].ts
	})
	overflow := len(c.hubRepoMeta) - colabOneHubRepoMetaMaxEntries
	for i := 0; i < len(evictable) && overflow > 0; i++ {
		delete(c.hubRepoMeta, evictable[i].key)
		overflow--
	}
}

func (c *ColabOneController) cacheHubSearchResults(res map[string]any) {
	if res == nil {
		return
	}
	items := asMapSlice(res["models"])
	if len(items) == 0 {
		return
	}
	presets := c.Presets()
	c.mu.Lock()
	knownRepos := make(map[string]bool)
	for _, bm := range c.commonRepos {
		if r := strings.ToLower(asTrimmedString(bm["repo"])); r != "" {
			knownRepos[r] = true
		}
	}
	for _, cm := range c.customModels {
		if r, _ := colabOnePrimaryModelFile(cm); r != "" {
			knownRepos[strings.ToLower(r)] = true
		}
	}
	for _, pm := range presets {
		if r, _ := colabOnePrimaryModelFile(pm); r != "" {
			knownRepos[strings.ToLower(r)] = true
		}
	}
	updatedKnown := false
	for _, item := range items {
		repoLow := strings.ToLower(strings.Trim(strings.TrimSpace(asString(item["repo"])), "/"))
		if repoLow == "" || !knownRepos[repoLow] {
			continue
		}
		if c.cacheHubRepoMetaLocked(item, repoLow, true, true) {
			updatedKnown = true
		}
	}
	corrupt := c.libraryCorrupt
	c.mu.Unlock()
	if updatedKnown && !corrupt {
		_ = c.saveLibrary()
	}
}

// FetchHubReposMeta returns cached + freshly fetched Hugging Face community metadata
// (downloads, likes, updated, gated, params, license) for the requested repositories.
func (c *ColabOneController) FetchHubReposMeta(ctx context.Context, payload map[string]any) (map[string]any, error) {
	rawList := asAnySlice(payload["repos"])
	force := asBool(payload["force"])

	requested := make([]string, 0, len(rawList))
	seen := make(map[string]bool, len(rawList))
	for _, item := range rawList {
		repo, _, _ := c.parseHFInput(asString(item), "", "main")
		if !colabOneIsValidRepoSlug(repo) {
			continue
		}
		low := strings.ToLower(repo)
		if seen[low] {
			continue
		}
		seen[low] = true
		requested = append(requested, repo)
		if len(requested) >= colabOneHubRepoMetaMaxBatch {
			break
		}
	}

	items := make(map[string]any, len(requested))
	stale := make([]string, 0, len(requested))
	now := nowUnixFloat()

	c.mu.Lock()
	for _, repo := range requested {
		low := strings.ToLower(repo)
		cached := c.hubRepoMeta[low]
		if cached != nil {
			items[low] = deepCopyMap(cached)
			fetchedAt, _ := asFloat(cached["fetched_at"])
			if !force && fetchedAt > 0 && now-fetchedAt < colabOneHubRepoMetaTTLSeconds {
				continue
			}
		}
		if !force {
			if failedAt := c.hubRepoMetaFailedAt[low]; failedAt > 0 && now-failedAt < colabOneHubRepoMetaFailCooldownSeconds {
				continue
			}
		}
		stale = append(stale, repo)
	}
	c.mu.Unlock()

	fetchedCount := 0
	if len(stale) > 0 && c.hub != nil {
		if fetcher, ok := c.hub.(HubRepoMetaFetcher); ok {
			hfTok := ""
			if c.vault != nil {
				if v, ok := c.vault.Get("hf"); ok {
					if s, ok := v.(string); ok {
						hfTok = s
					}
				}
			}
			fetched, err := fetcher.ReposMeta(ctx, stale, hfTok)
			failStamp := nowUnixFloat()
			presets := c.Presets()
			resolvedKeys := make(map[string]bool, len(fetched))

			c.mu.Lock()
			if err == nil && len(fetched) > 0 {
				for key, rawMeta := range fetched {
					reqLow := strings.ToLower(strings.Trim(strings.TrimSpace(key), "/"))
					if c.cacheHubRepoMetaLocked(rawMeta, key, true, true) {
						canonicalLow := strings.ToLower(strings.Trim(strings.TrimSpace(asString(rawMeta["repo"])), "/"))
						if canonicalLow == "" {
							canonicalLow = reqLow
						}
						if saved := c.hubRepoMeta[canonicalLow]; saved != nil {
							items[canonicalLow] = deepCopyMap(saved)
							resolvedKeys[canonicalLow] = true
							if reqLow != "" && reqLow != canonicalLow {
								items[reqLow] = deepCopyMap(saved)
								resolvedKeys[reqLow] = true
							}
							fetchedCount++
						}
					}
				}
			}
			if ctx.Err() == nil && !c.stop.IsSet() {
				for _, repo := range stale {
					low := strings.ToLower(repo)
					if !resolvedKeys[low] {
						c.hubRepoMetaFailedAt[low] = failStamp
					}
				}
			}
			if len(c.hubRepoMetaFailedAt) > colabOneHubRepoMetaMaxEntries*2 {
				for k, ts := range c.hubRepoMetaFailedAt {
					if failStamp-ts >= colabOneHubRepoMetaFailCooldownSeconds {
						delete(c.hubRepoMetaFailedAt, k)
					}
				}
			}
			if fetchedCount > 0 {
				c.pruneHubRepoMetaLocked(presets)
			}
			corrupt := c.libraryCorrupt
			c.mu.Unlock()
			if fetchedCount > 0 && !corrupt {
				_ = c.saveLibrary()
			}
		}
	}

	return map[string]any{
		"ok":      true,
		"items":   items,
		"fetched": fetchedCount,
	}, nil
}
