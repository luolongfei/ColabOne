package controller

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"
	"unicode/utf8"
)

const (
	colabOneAnimeProjectsDirName           = "anime-projects"
	colabOneShareAnimeProjectsDirName      = "share-anime-projects"
	colabOneAnimeProjectsIndexName         = "index.json"
	colabOneAnimeProjectsMaxCount          = 80
	colabOneShareAnimeProjectsMaxCount     = 20
	colabOneAnimeProjectMaxJSONBytes       = 8 * 1024 * 1024
	colabOneAnimeProjectMaxAssetsPerSave   = 64
	colabOneAnimeProjectMaxTotalAssets     = 128
	colabOneAnimeProjectMaxTotalAssetBytes = 256 * 1024 * 1024
)

var reAnimeProjectID = regexp.MustCompile(`^[a-z0-9_-]{4,64}$`)

// ColabOneAnimeProjectSummary holds lightweight index metadata for listing projects quickly.
type ColabOneAnimeProjectSummary struct {
	ID           string  `json:"id"`
	Title        string  `json:"title"`
	AnimeStyle   string  `json:"anime_style"`
	AspectRatio  string  `json:"aspect_ratio"`
	ShotCount    int     `json:"shot_count"`
	SceneCount   int     `json:"scene_count"`
	SubtitleMode string  `json:"subtitle_mode,omitempty"`
	VideoEngine  string  `json:"video_engine,omitempty"`
	CreatedAt    float64 `json:"created_at"`
	UpdatedAt    float64 `json:"updated_at"`
}

type colabOneAnimeProjectsIndex struct {
	Version  int                                       `json:"version"`
	Projects map[string]*ColabOneAnimeProjectSummary   `json:"projects"`
	Deleted  map[string]float64                        `json:"deleted,omitempty"`
}

func (c *ColabOneController) animeProjectsDirForScope(shareID string) string {
	if strings.TrimSpace(c.directory) == "" {
		return ""
	}
	if shareID == "" {
		return filepath.Join(c.directory, colabOneAnimeProjectsDirName)
	}
	if !reColabOneShareScopeID.MatchString(shareID) {
		return ""
	}
	return filepath.Join(c.directory, colabOneShareAnimeProjectsDirName, shareID)
}

func (c *ColabOneController) animeProjectsIndexPathForScope(shareID string) string {
	dir := c.animeProjectsDirForScope(shareID)
	if dir == "" {
		return ""
	}
	return filepath.Join(dir, colabOneAnimeProjectsIndexName)
}

func animeProjectsMaxCountForScope(shareID string) int {
	if shareID != "" {
		return colabOneShareAnimeProjectsMaxCount
	}
	return colabOneAnimeProjectsMaxCount
}

func (c *ColabOneController) safeAnimeProjectDirForScope(shareID, projectID string) (string, error) {
	cleanID := strings.ToLower(strings.TrimSpace(projectID))
	if !reAnimeProjectID.MatchString(cleanID) {
		return "", errors.New("漫剧项目编号不合法")
	}
	root := c.animeProjectsDirForScope(shareID)
	if root == "" {
		return "", errors.New("本地配置目录未初始化")
	}
	if !isSafeCacheDir(c.directory) {
		return "", errors.New("漫剧项目目录状态异常")
	}
	if shareID != "" && !isSafeCacheDir(filepath.Join(c.directory, colabOneShareAnimeProjectsDirName)) {
		return "", errors.New("分享漫剧项目目录状态异常")
	}
	if !isSafeCacheDir(root) {
		return "", errors.New("漫剧项目目录状态异常")
	}
	target := filepath.Join(root, cleanID)
	if !isSafeCacheDir(target) {
		return "", errors.New("漫剧项目子目录不安全")
	}
	return target, nil
}

func (c *ColabOneController) cleanupShareAnimeProjects(shareID string) error {
	if !reColabOneShareScopeID.MatchString(shareID) {
		return errors.New("分享编号无效")
	}
	dir := c.animeProjectsDirForScope(shareID)
	c.animeProjectsMu.Lock()
	defer c.animeProjectsMu.Unlock()
	if dir == "" || !isSafeCacheDir(c.directory) || !isSafeCacheDir(filepath.Join(c.directory, colabOneShareAnimeProjectsDirName)) || !isSafeCacheDir(dir) {
		return errors.New("分享漫剧项目目录状态异常，无法安全清理")
	}
	if err := os.RemoveAll(dir); err != nil {
		return fmt.Errorf("清理分享漫剧项目文件失败：%w", err)
	}
	if c.shareAnimeProjects != nil {
		delete(c.shareAnimeProjects, shareID)
	}
	return nil
}

func collectReferencedAnimeProjectAssets(v any, keep map[string]bool) {
	switch cur := v.(type) {
	case string:
		trimmed := strings.TrimSpace(cur)
		if strings.HasPrefix(trimmed, "project_asset:") {
			fname := strings.TrimSpace(strings.TrimPrefix(trimmed, "project_asset:"))
			if validAnimeAssetFilename(fname) {
				keep[fname] = true
			}
		} else if validAnimeAssetFilename(trimmed) {
			keep[trimmed] = true
		}
	case []any:
		for _, item := range cur {
			collectReferencedAnimeProjectAssets(item, keep)
		}
	case []map[string]any:
		for _, item := range cur {
			collectReferencedAnimeProjectAssets(item, keep)
		}
	case map[string]any:
		for _, val := range cur {
			collectReferencedAnimeProjectAssets(val, keep)
		}
	}
}

func (c *ColabOneController) loadAnimeProjectsIndexFromDisk(shareID string) *colabOneAnimeProjectsIndex {
	idx := &colabOneAnimeProjectsIndex{
		Version:  1,
		Projects: make(map[string]*ColabOneAnimeProjectSummary),
		Deleted:  make(map[string]float64),
	}
	path := c.animeProjectsIndexPathForScope(shareID)
	if path == "" {
		return idx
	}
	raw, _, err := readRegularFileBounded(path, 8*1024*1024)
	if err != nil || len(raw) == 0 {
		return idx
	}
	var parsed colabOneAnimeProjectsIndex
	if json.Unmarshal(raw, &parsed) != nil || parsed.Projects == nil {
		return idx
	}
	for id, delAt := range parsed.Deleted {
		if reAnimeProjectID.MatchString(id) && delAt > 0 {
			idx.Deleted[id] = delAt
		}
	}
	root := c.animeProjectsDirForScope(shareID)
	maxCount := animeProjectsMaxCountForScope(shareID)
	for id, sum := range parsed.Projects {
		cleanID := strings.ToLower(strings.TrimSpace(id))
		if idx.Deleted[cleanID] > 0 || !reAnimeProjectID.MatchString(cleanID) || sum == nil || len(idx.Projects) >= maxCount {
			continue
		}
		if info, err := os.Lstat(filepath.Join(root, cleanID, "project.json")); err != nil || !info.Mode().IsRegular() {
			continue
		}
		sum.ID = cleanID
		idx.Projects[cleanID] = sum
	}
	return idx
}

func (c *ColabOneController) ensureAnimeProjectsIndexForScopeLocked(shareID string) *colabOneAnimeProjectsIndex {
	if shareID == "" {
		if c.animeProjectsIndex == nil {
			c.animeProjectsIndex = c.loadAnimeProjectsIndexFromDisk("")
		}
		return c.animeProjectsIndex
	}
	if c.shareAnimeProjects == nil {
		c.shareAnimeProjects = make(map[string]*colabOneAnimeProjectsIndex)
	}
	if idx, ok := c.shareAnimeProjects[shareID]; ok && idx != nil {
		return idx
	}
	idx := c.loadAnimeProjectsIndexFromDisk(shareID)
	c.shareAnimeProjects[shareID] = idx
	return idx
}

func (c *ColabOneController) persistAnimeProjectsForScopeLocked(shareID string) error {
	path := c.animeProjectsIndexPathForScope(shareID)
	idx := c.ensureAnimeProjectsIndexForScopeLocked(shareID)
	if path == "" || idx == nil {
		return nil
	}
	return AtomicJSON(path, idx)
}

func (c *ColabOneController) handleAnimeProjectsList(_ context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	c.animeProjectsMu.Lock()
	idx := c.ensureAnimeProjectsIndexForScopeLocked(shareID)
	list := make([]*ColabOneAnimeProjectSummary, 0, len(idx.Projects))
	for _, s := range idx.Projects {
		cp := *s
		list = append(list, &cp)
	}
	c.animeProjectsMu.Unlock()

	sort.Slice(list, func(i, j int) bool {
		if list[i].UpdatedAt != list[j].UpdatedAt {
			return list[i].UpdatedAt > list[j].UpdatedAt
		}
		return list[i].ID < list[j].ID
	})
	return map[string]any{"projects": list}, nil
}

func (c *ColabOneController) handleAnimeProjectsGet(_ context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	projectID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	projDir, err := c.safeAnimeProjectDirForScope(shareID, projectID)
	if err != nil {
		return nil, err
	}
	raw, exists, err := readRegularFileBounded(filepath.Join(projDir, "project.json"), colabOneAnimeProjectMaxJSONBytes)
	if err != nil {
		return nil, fmt.Errorf("读取漫剧项目失败：%w", err)
	}
	if !exists {
		return nil, errors.New("未找到指定的漫剧项目")
	}
	var proj map[string]any
	if err := json.Unmarshal(raw, &proj); err != nil {
		return nil, fmt.Errorf("解析漫剧项目数据失败：%w", err)
	}
	return map[string]any{"project": proj}, nil
}

func (c *ColabOneController) handleAnimeProjectsSave(_ context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	proj := asMap(payload["project"])
	if proj == nil {
		proj = payload
	}
	projectID := strings.ToLower(strings.TrimSpace(asString(proj["id"])))
	if projectID == "" {
		projectID = "ep_" + newRandomHex32ID()[:12]
	}
	if !reAnimeProjectID.MatchString(projectID) {
		return nil, errors.New("漫剧项目 ID 仅允许小写字母、数字、下划线或连字符（4-64 位）")
	}
	title := strings.TrimSpace(asString(proj["title"]))
	if title == "" {
		title = "未命名 2D 漫剧项目"
	}
	if utf8.RuneCountInString(title) > 120 {
		return nil, errors.New("项目标题不能超过 120 字")
	}
	shots := asAnySlice(proj["shots"])
	if len(shots) > 64 {
		return nil, errors.New("单个漫剧项目最多包含 64 个分镜")
	}
	scenes := asAnySlice(proj["scenes"])
	if len(scenes) > 32 {
		return nil, errors.New("单个漫剧项目最多包含 32 个场次")
	}

	projDir, err := c.safeAnimeProjectDirForScope(shareID, projectID)
	if err != nil {
		return nil, err
	}
	now := float64(time.Now().UnixMilli()) / 1000.0

	// Decode and validate inline binary media attachments OUTSIDE animeProjectsMu.
	type pendingProjectAsset struct {
		fname string
		data  []byte
		sha   string
	}
	rawAssets := asAnySlice(payload["assets"])
	if len(rawAssets) > colabOneAnimeProjectMaxAssetsPerSave {
		return nil, fmt.Errorf("单次保存最多上传 %d 个项目素材文件", colabOneAnimeProjectMaxAssetsPerSave)
	}
	decodedAssets := make([]pendingProjectAsset, 0, len(rawAssets))
	decodedByName := make(map[string]int, len(rawAssets))
	var decodedBytes int64
	for _, item := range rawAssets {
		am := asMap(item)
		if am == nil {
			continue
		}
		fname := strings.TrimSpace(asString(am["filename"]))
		dataURL := strings.TrimSpace(asString(am["data_url"]))
		if !validAnimeAssetFilename(fname) || dataURL == "" {
			continue
		}
		ext := strings.ToLower(filepath.Ext(fname))
		_, isAudioExt := validAnimeAudioExts[ext]
		var rawBytes []byte
		if isAudioExt || strings.HasPrefix(strings.ToLower(dataURL), "data:audio/") {
			if !isAudioExt {
				return nil, fmt.Errorf("素材文件名 %s 与音频内容类型不匹配", fname)
			}
			b, _, _, derr := decodeBase64AudioInput(dataURL)
			if derr != nil {
				return nil, derr
			}
			rawBytes = b
		} else {
			b, _, derr := decodeBase64ImageInput(dataURL)
			if derr != nil {
				return nil, derr
			}
			rawBytes = b
		}
		sum := sha256.Sum256(rawBytes)
		entry := pendingProjectAsset{
			fname: fname,
			data:  rawBytes,
			sha:   hex.EncodeToString(sum[:]),
		}
		if prevIdx, dup := decodedByName[fname]; dup {
			decodedBytes -= int64(len(decodedAssets[prevIdx].data))
			decodedAssets[prevIdx] = entry
		} else {
			decodedByName[fname] = len(decodedAssets)
			decodedAssets = append(decodedAssets, entry)
		}
		decodedBytes += int64(len(rawBytes))
		if decodedBytes > colabOneAnimeProjectMaxTotalAssetBytes {
			return nil, errors.New("单个漫剧项目素材总大小不能超过 256 MiB")
		}
	}

	c.animeProjectsMu.Lock()
	defer c.animeProjectsMu.Unlock()
	idx := c.ensureAnimeProjectsIndexForScopeLocked(shareID)
	existing := idx.Projects[projectID]
	if existing == nil && len(idx.Projects) >= animeProjectsMaxCountForScope(shareID) {
		return nil, fmt.Errorf("漫剧项目数量已达上限（最多 %d 个）", animeProjectsMaxCountForScope(shareID))
	}

	createdAt := now
	if existing != nil && existing.CreatedAt > 0 {
		createdAt = existing.CreatedAt
	}
	cleanProj := make(map[string]any, len(proj)+4)
	for k, v := range proj {
		if strings.HasPrefix(k, "_") {
			continue
		}
		cleanProj[k] = v
	}
	cleanProj["id"] = projectID
	cleanProj["title"] = title
	cleanProj["created_at"] = createdAt
	cleanProj["updated_at"] = now

	rawJSON, err := json.MarshalIndent(cleanProj, "", "  ")
	if err != nil {
		return nil, err
	}
	if len(rawJSON) > colabOneAnimeProjectMaxJSONBytes {
		return nil, errors.New("漫剧项目 JSON 超过 8 MiB 上限")
	}

	// Build referenced keep set before writing so total surviving asset count & bytes stay bounded.
	keepFiles := map[string]bool{"project.json": true}
	collectReferencedAnimeProjectAssets(cleanProj, keepFiles)
	for _, pa := range decodedAssets {
		keepFiles[pa.fname] = true
	}

	survivingCount := len(decodedAssets)
	survivingBytes := decodedBytes
	existingDirFiles := make(map[string]bool)
	if entries, readErr := os.ReadDir(projDir); readErr == nil {
		for _, ent := range entries {
			name := ent.Name()
			if ent.IsDir() || name == "project.json" || strings.HasPrefix(name, ".save-") {
				continue
			}
			existingDirFiles[name] = true
			if !keepFiles[name] {
				continue
			}
			if _, overwritten := decodedByName[name]; overwritten {
				continue
			}
			survivingCount++
			if info, infoErr := ent.Info(); infoErr == nil && info.Mode().IsRegular() {
				survivingBytes += info.Size()
			}
		}
	}
	if survivingCount > colabOneAnimeProjectMaxTotalAssets {
		return nil, fmt.Errorf("单个漫剧项目最多保留 %d 个素材文件", colabOneAnimeProjectMaxTotalAssets)
	}
	if survivingBytes > colabOneAnimeProjectMaxTotalAssetBytes {
		return nil, errors.New("单个漫剧项目素材总大小不能超过 256 MiB")
	}

	if err := os.MkdirAll(projDir, 0o700); err != nil {
		return nil, fmt.Errorf("创建漫剧项目目录失败：%w", err)
	}

	savedAssets := map[string]string{}
	newlyCreatedAssets := make([]string, 0, len(decodedAssets))
	cleanupCreatedAssets := func() {
		for _, fn := range newlyCreatedAssets {
			_ = os.Remove(filepath.Join(projDir, fn))
		}
	}
	for _, pa := range decodedAssets {
		if err := atomicWriteBytes(filepath.Join(projDir, pa.fname), pa.data, 0o600); err != nil {
			cleanupCreatedAssets()
			return nil, fmt.Errorf("保存分镜素材 %s 失败：%w", pa.fname, err)
		}
		if !existingDirFiles[pa.fname] {
			newlyCreatedAssets = append(newlyCreatedAssets, pa.fname)
		}
		savedAssets[pa.fname] = pa.sha
	}

	if err := atomicWriteBytes(filepath.Join(projDir, "project.json"), append(rawJSON, '\n'), 0o600); err != nil {
		cleanupCreatedAssets()
		return nil, fmt.Errorf("保存漫剧项目文件失败：%w", err)
	}

	summary := &ColabOneAnimeProjectSummary{
		ID:           projectID,
		Title:        title,
		AnimeStyle:   strings.TrimSpace(asString(cleanProj["anime_style"])),
		AspectRatio:  strings.TrimSpace(asString(cleanProj["aspect_ratio"])),
		ShotCount:    len(shots),
		SceneCount:   len(scenes),
		SubtitleMode: strings.TrimSpace(asString(cleanProj["subtitle_mode"])),
		VideoEngine:  strings.TrimSpace(asString(cleanProj["video_engine"])),
		CreatedAt:    createdAt,
		UpdatedAt:    now,
	}
	if summary.AnimeStyle == "" {
		summary.AnimeStyle = "jp_cel"
	}
	if summary.AspectRatio == "" {
		summary.AspectRatio = "16:9"
	}
	prevDel, hadDel := idx.Deleted[projectID]
	delete(idx.Deleted, projectID)
	idx.Projects[projectID] = summary
	if err := c.persistAnimeProjectsForScopeLocked(shareID); err != nil {
		if existing != nil {
			idx.Projects[projectID] = existing
		} else {
			delete(idx.Projects, projectID)
		}
		if hadDel {
			idx.Deleted[projectID] = prevDel
		}
		cleanupCreatedAssets()
		return nil, err
	}

	// Prune orphaned asset files ONLY after project.json and index persist succeed.
	if entries, readErr := os.ReadDir(projDir); readErr == nil {
		for _, ent := range entries {
			name := ent.Name()
			if !ent.IsDir() && !keepFiles[name] && !strings.HasPrefix(name, ".save-") {
				_ = os.Remove(filepath.Join(projDir, name))
			}
		}
	}

	return map[string]any{
		"project":      cleanProj,
		"summary":      summary,
		"saved_assets": savedAssets,
	}, nil
}

func (c *ColabOneController) handleAnimeProjectsDelete(_ context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	projectID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	projDir, err := c.safeAnimeProjectDirForScope(shareID, projectID)
	if err != nil {
		return nil, err
	}
	c.animeProjectsMu.Lock()
	defer c.animeProjectsMu.Unlock()
	idx := c.ensureAnimeProjectsIndexForScopeLocked(shareID)
	prevSummary, hadPrev := idx.Projects[projectID]
	prevDel, hadDel := idx.Deleted[projectID]
	delete(idx.Projects, projectID)
	if idx.Deleted == nil {
		idx.Deleted = make(map[string]float64)
	}
	idx.Deleted[projectID] = float64(time.Now().UnixMilli()) / 1000.0
	if err := c.persistAnimeProjectsForScopeLocked(shareID); err != nil {
		if hadPrev {
			idx.Projects[projectID] = prevSummary
		}
		if hadDel {
			idx.Deleted[projectID] = prevDel
		} else {
			delete(idx.Deleted, projectID)
		}
		return nil, err
	}
	_ = os.RemoveAll(projDir)
	return map[string]any{"deleted": true, "id": projectID}, nil
}

func (c *ColabOneController) handleAnimeProjectsAsset(_ context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	projectID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	filename := strings.TrimSpace(asString(payload["filename"]))
	if !validAnimeAssetFilename(filename) {
		return nil, errors.New("分镜素材文件名不合法")
	}
	projDir, err := c.safeAnimeProjectDirForScope(shareID, projectID)
	if err != nil {
		return nil, err
	}
	raw, exists, err := readRegularFileBounded(filepath.Join(projDir, filename), colabOneAnimeCastMaxAudioBytes)
	if err != nil {
		return nil, fmt.Errorf("读取分镜素材失败：%w", err)
	}
	if !exists {
		return nil, errors.New("分镜素材不存在")
	}
	mime := "application/octet-stream"
	ext := strings.ToLower(filepath.Ext(filename))
	switch ext {
	case ".png":
		mime = "image/png"
	case ".jpg", ".jpeg":
		mime = "image/jpeg"
	case ".webp":
		mime = "image/webp"
	default:
		if am, ok := validAnimeAudioExts[ext]; ok {
			mime = am
		}
	}
	sum := sha256.Sum256(raw)
	return map[string]any{
		"id":       projectID,
		"filename": filename,
		"mime":     mime,
		"size":     len(raw),
		"sha256":   hex.EncodeToString(sum[:]),
		"data_url": "data:" + mime + ";base64," + base64.StdEncoding.EncodeToString(raw),
	}, nil
}
