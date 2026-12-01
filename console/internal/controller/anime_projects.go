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
	colabOneAnimeProjectsDirName       = "anime-projects"
	colabOneShareAnimeProjectsDirName  = "share-anime-projects"
	colabOneAnimeProjectsIndexName     = "index.json"
	colabOneAnimeProjectsMaxCount      = 80
	colabOneShareAnimeProjectsMaxCount = 20
	colabOneAnimeProjectMaxJSONBytes   = 8 * 1024 * 1024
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
	if !isSafeCacheDir(c.directory) || !isSafeCacheDir(root) {
		return "", errors.New("漫剧项目目录状态异常")
	}
	target := filepath.Join(root, cleanID)
	if !isSafeCacheDir(target) {
		return "", errors.New("漫剧项目子目录不安全")
	}
	return target, nil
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
	raw, _, err := readRegularFileBounded(filepath.Join(projDir, "project.json"), colabOneAnimeProjectMaxJSONBytes)
	if err != nil {
		return nil, fmt.Errorf("读取漫剧项目失败：%w", err)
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
		projectID = fmt.Sprintf("ep_%d", time.Now().UnixNano()/1e6)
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

	c.animeProjectsMu.Lock()
	defer c.animeProjectsMu.Unlock()
	idx := c.ensureAnimeProjectsIndexForScopeLocked(shareID)
	existing := idx.Projects[projectID]
	if existing == nil && len(idx.Projects) >= animeProjectsMaxCountForScope(shareID) {
		return nil, fmt.Errorf("漫剧项目数量已达上限（最多 %d 个）", animeProjectsMaxCountForScope(shareID))
	}
	if err := os.MkdirAll(projDir, 0o700); err != nil {
		return nil, fmt.Errorf("创建漫剧项目目录失败：%w", err)
	}

	// Optional inline binary media attachments (e.g. shot keyframes saved right after review).
	savedAssets := map[string]string{}
	if assets := asAnySlice(payload["assets"]); len(assets) > 0 {
		for _, item := range assets {
			am := asMap(item)
			if am == nil {
				continue
			}
			fname := strings.TrimSpace(asString(am["filename"]))
			dataURL := strings.TrimSpace(asString(am["data_url"]))
			if !validAnimeAssetFilename(fname) || dataURL == "" {
				continue
			}
			var rawBytes []byte
			if strings.HasPrefix(strings.ToLower(dataURL), "data:audio/") {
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
			if err := atomicWriteBytes(filepath.Join(projDir, fname), rawBytes, 0o600); err != nil {
				return nil, fmt.Errorf("保存分镜素材 %s 失败：%w", fname, err)
			}
			sum := sha256.Sum256(rawBytes)
			savedAssets[fname] = hex.EncodeToString(sum[:])
		}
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
	if err := atomicWriteBytes(filepath.Join(projDir, "project.json"), append(rawJSON, '\n'), 0o600); err != nil {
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
	delete(idx.Deleted, projectID)
	idx.Projects[projectID] = summary
	if err := c.persistAnimeProjectsForScopeLocked(shareID); err != nil {
		return nil, err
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
	delete(idx.Projects, projectID)
	if idx.Deleted == nil {
		idx.Deleted = make(map[string]float64)
	}
	idx.Deleted[projectID] = float64(time.Now().UnixMilli()) / 1000.0
	_ = os.RemoveAll(projDir)
	if err := c.persistAnimeProjectsForScopeLocked(shareID); err != nil {
		return nil, err
	}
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
	raw, _, err := readRegularFileBounded(filepath.Join(projDir, filename), colabOneAnimeCastMaxAudioBytes)
	if err != nil {
		return nil, fmt.Errorf("读取分镜素材失败：%w", err)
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
