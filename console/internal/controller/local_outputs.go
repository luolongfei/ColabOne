package controller

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime/multipart"
	"net/http"
	"net/textproto"
	"net/url"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
)

const (
	colabOneLocalOutputsDirName          = "local-outputs"
	colabOneLocalOutputsIndexName        = "index.json"
	colabOneLocalOutputsMaxItems         = 240
	colabOneLocalOutputsMaxFileSize      = 64 * 1024 * 1024
	colabOneLocalOutputsMaxVideoFileSize = 2 * 1024 * 1024 * 1024
	colabOneDriveResumableThresholdBytes = 8 * 1024 * 1024
	colabOneDriveResumableChunkBytes     = 8 * 1024 * 1024
)

func colabOneLocalOutputMaxFileSizeForExt(ext string) int64 {
	clean := strings.ToLower(strings.TrimPrefix(strings.TrimSpace(ext), "."))
	if km, ok := allowedDriveOutputKindMIME[clean]; ok && (km[0] == "video" || km[0] == "audio") {
		return colabOneLocalOutputsMaxVideoFileSize
	}
	return colabOneLocalOutputsMaxFileSize
}

// ColabOneLocalAPIOutputRecord stores metadata for images generated locally via
// official third-party APIs (e.g., Seedream or OpenAI) without booting Colab GPU.
type ColabOneLocalAPIOutputRecord struct {
	ID              string  `json:"id"`
	WorkflowID      string  `json:"workflow_id"`
	WorkflowName    string  `json:"workflow_name"`
	Kind            string  `json:"kind"`
	Filename        string  `json:"filename"`
	Extension       string  `json:"extension"`
	Mime            string  `json:"mime"`
	Size            int64   `json:"size"`
	SHA256          string  `json:"sha256"`
	CreatedAt            float64 `json:"created_at"`
	Elapsed              float64 `json:"elapsed"`
	CUConsumed           float64 `json:"cu_consumed,omitempty"`
	CURate               float64 `json:"cu_rate,omitempty"`
	CUEstimated          bool    `json:"cu_estimated,omitempty"`
	GPUName              string  `json:"gpu_name,omitempty"`
	ProviderName         string  `json:"provider_name"`
	Engine               string  `json:"engine,omitempty"`
	EngineLabel          string  `json:"engine_label,omitempty"`
	ModelName            string  `json:"model_name,omitempty"`
	HandRefiner          string  `json:"hand_refiner,omitempty"`
	HandRefinerLabel     string  `json:"hand_refiner_label,omitempty"`
	TaskID               string  `json:"task_id,omitempty"`
	RefinedFromOutputID  string  `json:"refined_from_output_id,omitempty"`
	ReplacesSourceOutput bool    `json:"replaces_source_output,omitempty"`
	DriveExported        bool    `json:"drive_exported,omitempty"`
	DrivePath       string  `json:"drive_path,omitempty"`
	DriveFolder     string  `json:"drive_folder,omitempty"`
	DriveFileID          string  `json:"drive_file_id,omitempty"`
	DriveWebViewURL      string  `json:"drive_web_view_link,omitempty"`
	DriveAccountKey      string  `json:"drive_account_key,omitempty"`
	DramaSeries          string  `json:"drama_series,omitempty"`
	DramaEpisode         int     `json:"drama_episode,omitempty"`
	DramaEpisodeTitle    string  `json:"drama_episode_title,omitempty"`
	DramaArtifactRole    string  `json:"drama_artifact_role,omitempty"`
	DramaCutLabel        string  `json:"drama_cut_label,omitempty"`
	DramaStageLabel      string  `json:"drama_stage_label,omitempty"`
}

type colabOneLocalOutputsIndex struct {
	Version int                                      `json:"version"`
	Items   map[string]*ColabOneLocalAPIOutputRecord `json:"items"`
}

type colabOneLocalTaskLog struct {
	Seq     int64   `json:"seq"`
	Time    float64 `json:"time"`
	Message string  `json:"message"`
	Level   string  `json:"level"`
}

type colabOneLocalTask struct {
	ID             string
	Kind           string
	ModelID        string
	WorkflowName   string
	Summary        string
	State          string // "running" | "completed" | "failed" | "cancelled"
	Progress       float64
	Message        string
	Error          string
	CreatedAt      float64
	StartedAt      float64
	FinishedAt     *float64
	ElapsedSeconds float64
	Logs           []colabOneLocalTaskLog
	CancelFn       context.CancelFunc
}

func newRandomHex32ID() string {
	var b [16]byte
	if _, err := rand.Read(b[:]); err != nil {
		sum := sha256.Sum256([]byte(fmt.Sprintf("colabone-%d", time.Now().UnixNano())))
		return hex.EncodeToString(sum[:16])
	}
	return hex.EncodeToString(b[:])
}

func (r *ColabOneLocalAPIOutputRecord) toOutputMap() map[string]any {
	gpuLabel := strings.TrimSpace(r.ProviderName)
	if gpuLabel == "" {
		gpuLabel = "外部官方 API"
	}
	effectiveGPU := strings.TrimSpace(r.GPUName)
	if effectiveGPU == "" {
		effectiveGPU = gpuLabel
	}
	m := map[string]any{
		"id":                r.ID,
		"workflow_id":       r.WorkflowID,
		"workflow_name":     r.WorkflowName,
		"kind":              r.Kind,
		"filename":          r.Filename,
		"extension":         r.Extension,
		"mime":              r.Mime,
		"size":              r.Size,
		"sha256":            r.SHA256,
		"created_at":        r.CreatedAt,
		"elapsed":           r.Elapsed,
		"cu_consumed":       colabOneRoundCU(r.CUConsumed),
		"gpu_name":          effectiveGPU,
		"provider_name":     gpuLabel,
		"storage":           "local_api",
		"drive_previewable": true,
	}
	if r.CURate > 0 {
		m["cu_rate"] = colabOneRoundCU(r.CURate)
	}
	if r.CUEstimated {
		m["cu_estimated"] = true
	}
	if r.Engine != "" {
		m["engine"] = r.Engine
	}
	if r.EngineLabel != "" {
		m["engine_label"] = r.EngineLabel
	}
	if r.ModelName != "" {
		m["model_name"] = r.ModelName
	}
	if r.HandRefiner != "" {
		m["hand_refiner"] = r.HandRefiner
	}
	if r.HandRefinerLabel != "" {
		m["hand_refiner_label"] = r.HandRefinerLabel
	}
	if r.TaskID != "" {
		m["task_id"] = r.TaskID
	}
	if r.RefinedFromOutputID != "" {
		m["refined_from_output_id"] = r.RefinedFromOutputID
	}
	if r.ReplacesSourceOutput {
		m["replaces_source_output"] = true
	}
	if r.DriveExported {
		m["drive_exported"] = true
		if r.DrivePath != "" {
			m["drive_path"] = r.DrivePath
		}
		if r.DriveFolder != "" {
			m["drive_folder"] = r.DriveFolder
		}
		if r.DriveFileID != "" {
			m["drive_file_id"] = r.DriveFileID
		}
		if r.DriveWebViewURL != "" {
			m["drive_web_view_link"] = r.DriveWebViewURL
		}
	}
	if r.DramaSeries != "" {
		m["drama_series"] = r.DramaSeries
	}
	if r.DramaEpisode > 0 {
		m["drama_episode"] = r.DramaEpisode
	}
	if r.DramaEpisodeTitle != "" {
		m["drama_episode_title"] = r.DramaEpisodeTitle
	}
	if r.DramaArtifactRole != "" {
		m["drama_artifact_role"] = r.DramaArtifactRole
	}
	if r.DramaCutLabel != "" {
		m["drama_cut_label"] = r.DramaCutLabel
	}
	if r.DramaStageLabel != "" {
		m["drama_stage_label"] = r.DramaStageLabel
	}
	return m
}

func (c *ColabOneController) hasLocalRefinedOutputForSource(sourceOutputID string) bool {
	cleanID := strings.ToLower(strings.TrimSpace(sourceOutputID))
	if !reHex32ID.MatchString(cleanID) {
		return false
	}
	c.localOutputsMu.Lock()
	defer c.localOutputsMu.Unlock()
	if c.localOutputsIndex == nil {
		return false
	}
	for _, rec := range c.localOutputsIndex.Items {
		if rec != nil && strings.EqualFold(strings.TrimSpace(rec.RefinedFromOutputID), cleanID) {
			return true
		}
	}
	return false
}

func (c *ColabOneController) localOutputsDir() string {
	if strings.TrimSpace(c.directory) == "" {
		return ""
	}
	return filepath.Join(c.directory, colabOneLocalOutputsDirName)
}

func (c *ColabOneController) localOutputsIndexPath() string {
	dir := c.localOutputsDir()
	if dir == "" {
		return ""
	}
	return filepath.Join(dir, colabOneLocalOutputsIndexName)
}

func (c *ColabOneController) loadLocalAPIOutputs() {
	path := c.localOutputsIndexPath()
	c.localOutputsMu.Lock()
	defer c.localOutputsMu.Unlock()
	c.localOutputsIndex = &colabOneLocalOutputsIndex{
		Version: 1,
		Items:   make(map[string]*ColabOneLocalAPIOutputRecord),
	}
	if path == "" || !isSafeCacheDir(c.localOutputsDir()) {
		return
	}
	raw, _, err := readRegularFileBounded(path, 8*1024*1024)
	if err != nil || len(raw) == 0 {
		return
	}
	var parsed colabOneLocalOutputsIndex
	if json.Unmarshal(raw, &parsed) != nil || parsed.Items == nil {
		return
	}
	dir := c.localOutputsDir()
	for id, rec := range parsed.Items {
		cleanID := strings.ToLower(strings.TrimSpace(id))
		if !reHex32ID.MatchString(cleanID) || rec == nil {
			continue
		}
		ext := strings.ToLower(strings.TrimPrefix(strings.TrimSpace(rec.Extension), "."))
		if _, ok := allowedDriveOutputKindMIME[ext]; !ok {
			continue
		}
		filePath := filepath.Join(dir, cleanID+"."+ext)
		info, stErr := os.Lstat(filePath)
		maxSize := colabOneLocalOutputMaxFileSizeForExt(ext)
		if stErr != nil || info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() || info.Size() <= 0 || info.Size() > maxSize {
			continue
		}
		rec.ID = cleanID
		rec.Extension = ext
		c.localOutputsIndex.Items[cleanID] = rec
	}
}

func (c *ColabOneController) persistLocalOutputsIndexLocked() error {
	path := c.localOutputsIndexPath()
	if path == "" || c.localOutputsIndex == nil {
		return nil
	}
	return AtomicJSON(path, c.localOutputsIndex)
}

func (c *ColabOneController) saveLocalAPIOutput(rec ColabOneLocalAPIOutputRecord, data []byte) (*ColabOneLocalAPIOutputRecord, error) {
	if len(data) == 0 {
		return nil, errors.New("图像数据为空")
	}
	if len(data) > colabOneLocalOutputsMaxFileSize {
		return nil, errors.New("生成的图像超过 64 MB 上限")
	}
	dir := c.localOutputsDir()
	if dir == "" {
		return nil, errors.New("本地配置目录不可用")
	}
	if !isSafeCacheDir(dir) {
		return nil, errors.New("本地作品目录不安全")
	}
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return nil, err
	}

	ext := strings.ToLower(strings.TrimPrefix(strings.TrimSpace(rec.Extension), "."))
	if _, ok := allowedDriveOutputKindMIME[ext]; !ok {
		ext = "png"
	}
	km := allowedDriveOutputKindMIME[ext]

	id := strings.ToLower(strings.TrimSpace(rec.ID))
	if !reHex32ID.MatchString(id) {
		id = newRandomHex32ID()
	}
	sum := sha256.Sum256(data)
	shaHex := hex.EncodeToString(sum[:])

	fname := strings.TrimSpace(rec.Filename)
	if fname == "" {
		fname = fmt.Sprintf("ColabOne-API-%s.%s", id[:8], ext)
	}
	now := nowUnixFloat()
	if rec.CreatedAt <= 0 {
		rec.CreatedAt = now
	}
	rec.ID = id
	rec.Extension = ext
	rec.Kind = km[0]
	rec.Mime = km[1]
	rec.Filename = fname
	rec.Size = int64(len(data))
	rec.SHA256 = shaHex

	c.localOutputsMu.Lock()
	defer c.localOutputsMu.Unlock()
	if c.localOutputsIndex == nil {
		c.localOutputsIndex = &colabOneLocalOutputsIndex{Version: 1, Items: make(map[string]*ColabOneLocalAPIOutputRecord)}
	}
	if c.localOutputsIndex.Items[id] != nil {
		return nil, errors.New("本地作品编号已存在")
	}
	dstPath := filepath.Join(dir, id+"."+ext)
	// New immutable IDs let us create exclusively without replacing a previous
	// output. Publish the index only after the complete image has reached disk.
	f, err := os.OpenFile(dstPath, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
	if err != nil {
		return nil, err
	}
	committed := false
	defer func() {
		_ = f.Close()
		if !committed {
			_ = os.Remove(dstPath)
		}
	}()
	if _, err = f.Write(data); err != nil {
		return nil, err
	}
	if err = f.Sync(); err != nil {
		return nil, err
	}
	if err = f.Close(); err != nil {
		return nil, err
	}
	saved := rec
	c.localOutputsIndex.Items[id] = &saved

	// Evict oldest records if exceeding colabOneLocalOutputsMaxItems.
	var evicted []*ColabOneLocalAPIOutputRecord
	if len(c.localOutputsIndex.Items) > colabOneLocalOutputsMaxItems {
		all := make([]*ColabOneLocalAPIOutputRecord, 0, len(c.localOutputsIndex.Items))
		for _, item := range c.localOutputsIndex.Items {
			if item.ID != id {
				all = append(all, item)
			}
		}
		sort.Slice(all, func(i, j int) bool {
			return all[i].CreatedAt < all[j].CreatedAt
		})
		for len(c.localOutputsIndex.Items) > colabOneLocalOutputsMaxItems && len(all) > 0 {
			victim := all[0]
			all = all[1:]
			delete(c.localOutputsIndex.Items, victim.ID)
			evicted = append(evicted, victim)
		}
	}
	if err = c.persistLocalOutputsIndexLocked(); err != nil {
		delete(c.localOutputsIndex.Items, id)
		for _, victim := range evicted {
			c.localOutputsIndex.Items[victim.ID] = victim
		}
		return nil, err
	}
	committed = true
	for _, victim := range evicted {
		_ = os.Remove(filepath.Join(dir, victim.ID+"."+victim.Extension))
	}
	result := saved
	return &result, nil
}

func (c *ColabOneController) hasLocalAPIOutput(identity string) bool {
	cleanID := strings.ToLower(strings.TrimSpace(identity))
	if !reHex32ID.MatchString(cleanID) {
		return false
	}
	c.localOutputsMu.Lock()
	defer c.localOutputsMu.Unlock()
	if c.localOutputsIndex == nil {
		return false
	}
	_, ok := c.localOutputsIndex.Items[cleanID]
	return ok
}

func (c *ColabOneController) resolveLocalAPIOutputMediaMeta(identity string) *ColabOneOutputMediaMeta {
	cleanID := strings.ToLower(strings.TrimSpace(identity))
	if !reHex32ID.MatchString(cleanID) || !isSafeCacheDir(c.localOutputsDir()) {
		return nil
	}
	c.localOutputsMu.Lock()
	var rec ColabOneLocalAPIOutputRecord
	found := false
	if c.localOutputsIndex != nil {
		if item, ok := c.localOutputsIndex.Items[cleanID]; ok && item != nil {
			rec = *item
			found = true
		}
	}
	c.localOutputsMu.Unlock()
	if !found {
		return nil
	}
	ext := strings.ToLower(strings.TrimPrefix(strings.TrimSpace(rec.Extension), "."))
	km, ok := allowedDriveOutputKindMIME[ext]
	if !ok {
		return nil
	}
	filePath := filepath.Join(c.localOutputsDir(), rec.ID+"."+ext)
	info, err := os.Lstat(filePath)
	if err != nil || info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() || info.Size() <= 0 {
		return nil
	}
	fname := strings.TrimSpace(rec.Filename)
	if fname == "" {
		fname = fmt.Sprintf("ColabOne-API-%s.%s", cleanID[:8], ext)
	}
	return &ColabOneOutputMediaMeta{
		ID:        cleanID,
		Size:      info.Size(),
		SHA256:    sanitizeDriveSHA256(rec.SHA256),
		Mime:      km[1],
		Extension: ext,
		Filename:  fname,
		Source:    "local_api",
	}
}

func (c *ColabOneController) openLocalAPIOutputFile(identity string) (*os.File, int64, bool) {
	cleanID := strings.ToLower(strings.TrimSpace(identity))
	if !reHex32ID.MatchString(cleanID) || !isSafeCacheDir(c.localOutputsDir()) {
		return nil, 0, false
	}
	c.localOutputsMu.Lock()
	var ext string
	found := false
	if c.localOutputsIndex != nil {
		if item, ok := c.localOutputsIndex.Items[cleanID]; ok && item != nil {
			ext = strings.ToLower(strings.TrimPrefix(strings.TrimSpace(item.Extension), "."))
			found = true
		}
	}
	c.localOutputsMu.Unlock()
	if !found {
		return nil, 0, false
	}
	if _, ok := allowedDriveOutputKindMIME[ext]; !ok {
		return nil, 0, false
	}
	filePath := filepath.Join(c.localOutputsDir(), cleanID+"."+ext)
	info, err := os.Lstat(filePath)
	if err != nil || info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() || info.Size() <= 0 {
		return nil, 0, false
	}
	f, err := os.Open(filePath)
	if err != nil {
		return nil, 0, false
	}
	opened, err := f.Stat()
	maxSize := colabOneLocalOutputMaxFileSizeForExt(ext)
	if err != nil || !opened.Mode().IsRegular() || !os.SameFile(info, opened) || opened.Size() <= 0 || opened.Size() > maxSize {
		_ = f.Close()
		return nil, 0, false
	}
	return f, opened.Size(), true
}

func (c *ColabOneController) handleLocalAPIOutputCommand(ctx context.Context, action, identity string, payload map[string]any) (any, error) {
	switch action {
	case "comfyui.output.export_drive":
		return c.exportLocalAPIOutputToDrive(ctx, identity)
	case "comfyui.output.delete":
		deleted, err := c.deleteLocalAPIOutput(identity)
		if err != nil {
			return nil, err
		}
		if deleted {
			c.log("已删除本地官方 API 作品文件", "AI 换装", "info")
			return map[string]any{"ok": true, "id": identity, "deleted": true}, nil
		}
		return nil, errors.New("本地作品文件不存在")
	case "comfyui.output.asset":
		offset := 0
		if rawOffset, exists := payload["offset"]; exists {
			if _, isBool := isStrictBool(rawOffset); isBool {
				return nil, errors.New("读取范围不合法")
			}
			parsed, ok := asInt(rawOffset)
			if !ok {
				return nil, errors.New("读取范围不合法")
			}
			offset = parsed
		}
		if offset < 0 || offset > colabOneMaxOutputAssetOffset {
			return nil, errors.New("读取范围不合法")
		}
		if chunk, ok := c.readLocalAPIOutputAssetChunk(identity, offset); ok {
			return chunk, nil
		}
		return nil, errors.New("本地作品文件不存在或读取范围超出大小")
	default:
		return nil, errors.New("不支持的操作")
	}
}

func (c *ColabOneController) mergeLocalAPIOutputsForSnapshot(existing []any) []any {
	accountKey := c.currentDriveAccountKey()
	c.localOutputsMu.Lock()
	var locals []*ColabOneLocalAPIOutputRecord
	if c.localOutputsIndex != nil {
		locals = make([]*ColabOneLocalAPIOutputRecord, 0, len(c.localOutputsIndex.Items))
		for _, rec := range c.localOutputsIndex.Items {
			if rec == nil {
				continue
			}
			cp := *rec
			if accountKey == "" || cp.DriveAccountKey != accountKey {
				cp.DriveExported = false
			}
			locals = append(locals, &cp)
		}
	}
	c.localOutputsMu.Unlock()
	if len(locals) == 0 {
		return existing
	}

	seen := make(map[string]bool, len(existing))
	localIDs := make(map[string]bool, len(locals))
	localDriveIDs := make(map[string]bool, len(locals))
	supersededSourceIDs := make(map[string]bool)
	for _, rec := range locals {
		localIDs[rec.ID] = true
		if rec.DriveExported && rec.DriveFileID != "" {
			localDriveIDs[rec.DriveFileID] = true
		}
		if rec.ReplacesSourceOutput {
			if srcID := strings.ToLower(strings.TrimSpace(rec.RefinedFromOutputID)); reHex32ID.MatchString(srcID) && srcID != rec.ID {
				supersededSourceIDs[srcID] = true
			}
		}
	}
	out := make([]any, 0, len(existing)+len(locals))
	for _, raw := range existing {
		m := asMap(raw)
		if m != nil {
			id := strings.ToLower(strings.TrimSpace(asString(m["id"])))
			if localIDs[id] || supersededSourceIDs[id] || localDriveIDs[asString(m["drive_file_id"])] {
				continue
			}
			seen[id] = true
		}
		out = append(out, raw)
	}
	for _, rec := range locals {
		if seen[rec.ID] || supersededSourceIDs[rec.ID] {
			continue
		}
		out = append(out, rec.toOutputMap())
	}
	sort.SliceStable(out, func(i, j int) bool {
		mi := asMap(out[i])
		mj := asMap(out[j])
		ci, _ := asFloat(mi["created_at"])
		cj, _ := asFloat(mj["created_at"])
		if ci != cj {
			return ci > cj
		}
		return asString(mi["id"]) < asString(mj["id"])
	})
	return out
}

func (c *ColabOneController) readLocalAPIOutputAssetChunk(identity string, offset int) (map[string]any, bool) {
	cleanID := strings.ToLower(strings.TrimSpace(identity))
	if !reHex32ID.MatchString(cleanID) || offset < 0 {
		return nil, false
	}
	c.localOutputsMu.Lock()
	var rec ColabOneLocalAPIOutputRecord
	found := false
	if c.localOutputsIndex != nil {
		if item, ok := c.localOutputsIndex.Items[cleanID]; ok && item != nil {
			rec = *item
			found = true
		}
	}
	c.localOutputsMu.Unlock()
	if !found {
		return nil, false
	}

	f, size, ok := c.openLocalAPIOutputFile(cleanID)
	if !ok {
		return nil, false
	}
	defer f.Close()

	if size <= 0 || int64(offset) >= size {
		return nil, false
	}
	chunkLen := colabOneMediaRuntimeChunkBytes
	if int64(offset)+chunkLen > size {
		chunkLen = size - int64(offset)
	}
	buf := make([]byte, chunkLen)
	n, err := io.ReadFull(io.NewSectionReader(f, int64(offset), chunkLen), buf)
	if err != nil || int64(n) != chunkLen {
		return nil, false
	}

	out := map[string]any{
		"data":      base64.StdEncoding.EncodeToString(buf[:n]),
		"offset":    offset,
		"size":      size,
		"mime":      rec.Mime,
		"extension": rec.Extension,
		"filename":  rec.Filename,
		"source":    "local_api",
	}
	if rec.SHA256 != "" {
		out["sha256"] = rec.SHA256
	}
	return out, true
}

func (c *ColabOneController) deleteLocalAPIOutput(identity string) (bool, error) {
	cleanID := strings.ToLower(strings.TrimSpace(identity))
	if !reHex32ID.MatchString(cleanID) {
		return false, nil
	}
	c.localOutputsMu.Lock()
	defer c.localOutputsMu.Unlock()
	if c.localOutputsIndex == nil {
		return false, nil
	}
	rec, ok := c.localOutputsIndex.Items[cleanID]
	if !ok || rec == nil {
		return false, nil
	}
	delete(c.localOutputsIndex.Items, cleanID)
	filePath := filepath.Join(c.localOutputsDir(), rec.ID+"."+rec.Extension)
	if err := c.persistLocalOutputsIndexLocked(); err != nil {
		c.localOutputsIndex.Items[cleanID] = rec
		return false, err
	}
	if err := os.Remove(filePath); err != nil && !errors.Is(err, os.ErrNotExist) {
		c.localOutputsIndex.Items[cleanID] = rec
		if persistErr := c.persistLocalOutputsIndexLocked(); persistErr != nil {
			return false, errors.Join(err, persistErr)
		}
		return false, err
	}
	return true, nil
}

// ---------------------------------------------------------------------------
// Direct Google Drive folder creation & multipart upload (zero GPU needed)
// ---------------------------------------------------------------------------

func (c *ColabOneController) driveUploadBase() string {
	base := c.driveAPIBase()
	if strings.HasSuffix(base, "/drive/v3") {
		return strings.TrimSuffix(base, "/drive/v3") + "/upload/drive/v3"
	}
	return base + "/upload"
}

func (c *ColabOneController) driveEnsureChildFolder(ctx context.Context, token, quotaProject, parentID, name string) (string, error) {
	id, err := c.driveFindChildFolder(ctx, token, quotaProject, parentID, name)
	if err != nil {
		return "", err
	}
	if id != "" {
		return id, nil
	}
	meta := map[string]any{
		"name":     name,
		"mimeType": "application/vnd.google-apps.folder",
		"parents":  []string{parentID},
	}
	raw, _ := json.Marshal(meta)
	u := c.driveAPIBase() + "/files?fields=id,name"
	status, body, err := c.doDriveAPIRequest(ctx, http.MethodPost, u, token, quotaProject, bytes.NewReader(raw), map[string]string{
		"Content-Type": "application/json; charset=UTF-8",
	}, 1<<20)
	if err != nil {
		return "", err
	}
	if status < 200 || status >= 300 {
		return "", &ColabOneHTTPError{StatusCode: status, Message: fmt.Sprintf("创建 Google 云盘目录失败（HTTP %d）", status)}
	}
	var created driveAPIFile
	if err := json.Unmarshal(body, &created); err != nil {
		return "", err
	}
	created.ID = sanitizeDriveFileID(created.ID)
	if created.ID == "" {
		return "", errors.New("创建 Google 云盘目录未返回目录 ID")
	}
	return strings.TrimSpace(created.ID), nil
}

func (c *ColabOneController) driveUploadMultipartFile(
	ctx context.Context,
	token, quotaProject, parentID, filename, mimeType string,
	content []byte,
) (*driveAPIFile, error) {
	var bodyBuf bytes.Buffer
	mw := multipart.NewWriter(&bodyBuf)

	metaHeader := make(textproto.MIMEHeader)
	metaHeader.Set("Content-Type", "application/json; charset=UTF-8")
	metaPart, err := mw.CreatePart(metaHeader)
	if err != nil {
		return nil, err
	}
	metaJSON, _ := json.Marshal(map[string]any{
		"name":     filename,
		"parents":  []string{parentID},
		"mimeType": mimeType,
	})
	if _, err := metaPart.Write(metaJSON); err != nil {
		return nil, err
	}

	mediaHeader := make(textproto.MIMEHeader)
	mediaHeader.Set("Content-Type", mimeType)
	mediaPart, err := mw.CreatePart(mediaHeader)
	if err != nil {
		return nil, err
	}
	if _, err := mediaPart.Write(content); err != nil {
		return nil, err
	}
	if err := mw.Close(); err != nil {
		return nil, err
	}

	u := c.driveUploadBase() + "/files?uploadType=multipart&fields=id,name,mimeType,size,webViewLink"
	contentType := "multipart/related; boundary=" + mw.Boundary()
	status, respBody, err := c.doDriveAPIRequest(ctx, http.MethodPost, u, token, quotaProject, &bodyBuf, map[string]string{
		"Content-Type": contentType,
	}, 2<<20)
	if err != nil {
		return nil, err
	}
	if status < 200 || status >= 300 {
		return nil, &ColabOneHTTPError{StatusCode: status, Message: fmt.Sprintf("上传文件至 Google 云盘失败（HTTP %d）", status)}
	}
	var uploaded driveAPIFile
	if err := json.Unmarshal(respBody, &uploaded); err != nil {
		return nil, err
	}
	uploaded.ID = sanitizeDriveFileID(uploaded.ID)
	if uploaded.ID == "" {
		return nil, errors.New("上传至 Google 云盘未返回有效文件 ID")
	}
	return &uploaded, nil
}

func (c *ColabOneController) driveUploadResumableFile(
	ctx context.Context,
	token, quotaProject, parentID, filename, mimeType string,
	file *os.File,
	fileSize int64,
) (*driveAPIFile, error) {
	if file == nil || fileSize <= 0 {
		return nil, errors.New("待上传文件无效")
	}
	reqCtx, cancelReq := c.withRootContext(ctx)
	defer cancelReq()

	initURL := c.driveUploadBase() + "/files?uploadType=resumable&fields=id,name,mimeType,size,webViewLink"
	initParsed, err := url.Parse(initURL)
	if err != nil {
		return nil, err
	}
	metaJSON, err := json.Marshal(map[string]any{
		"name":     filename,
		"parents":  []string{parentID},
		"mimeType": mimeType,
	})
	if err != nil {
		return nil, err
	}
	initReq, err := http.NewRequestWithContext(reqCtx, http.MethodPost, initURL, bytes.NewReader(metaJSON))
	if err != nil {
		return nil, err
	}
	initReq.Header.Set("Authorization", "Bearer "+token)
	if quotaProject != "" {
		initReq.Header.Set("X-Goog-User-Project", quotaProject)
	}
	initReq.Header.Set("Content-Type", "application/json; charset=UTF-8")
	initReq.Header.Set("X-Upload-Content-Type", mimeType)
	initReq.Header.Set("X-Upload-Content-Length", strconv.FormatInt(fileSize, 10))

	initResp, err := c.driveClient().Do(initReq)
	if err != nil {
		return nil, err
	}
	_, _ = io.Copy(io.Discard, io.LimitReader(initResp.Body, 1<<20))
	_ = initResp.Body.Close()
	if initResp.StatusCode < 200 || initResp.StatusCode >= 300 {
		return nil, &ColabOneHTTPError{
			StatusCode: initResp.StatusCode,
			Message:    fmt.Sprintf("初始化 Google 云盘断点续传失败（HTTP %d）", initResp.StatusCode),
		}
	}
	rawLoc := strings.TrimSpace(initResp.Header.Get("Location"))
	if rawLoc == "" {
		return nil, errors.New("Google 云盘断点续传未返回上传会话地址")
	}
	locParsed, err := url.Parse(rawLoc)
	if err != nil {
		return nil, errors.New("Google 云盘断点续传会话地址无效")
	}
	resolvedLoc := initParsed.ResolveReference(locParsed)
	if !strings.EqualFold(resolvedLoc.Scheme, initParsed.Scheme) || !strings.EqualFold(resolvedLoc.Host, initParsed.Host) {
		return nil, errors.New("Google 云盘断点续传会话地址来源异常")
	}
	sessionURL := resolvedLoc.String()

	streamClient := c.driveStreamClient()
	for offset := int64(0); offset < fileSize; {
		if err := reqCtx.Err(); err != nil {
			return nil, err
		}
		chunkLen := int64(colabOneDriveResumableChunkBytes)
		if offset+chunkLen > fileSize {
			chunkLen = fileSize - offset
		}
		chunkEnd := offset + chunkLen - 1
		isFinal := offset+chunkLen >= fileSize

		sr := io.NewSectionReader(file, offset, chunkLen)
		putReq, err := http.NewRequestWithContext(reqCtx, http.MethodPut, sessionURL, sr)
		if err != nil {
			return nil, err
		}
		putReq.ContentLength = chunkLen
		putReq.Header.Set("Authorization", "Bearer "+token)
		if quotaProject != "" {
			putReq.Header.Set("X-Goog-User-Project", quotaProject)
		}
		putReq.Header.Set("Content-Type", mimeType)
		putReq.Header.Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", offset, chunkEnd, fileSize))

		putResp, err := streamClient.Do(putReq)
		if err != nil {
			return nil, err
		}
		respBody, readErr := io.ReadAll(io.LimitReader(putResp.Body, 2<<20))
		_ = putResp.Body.Close()
		if readErr != nil {
			return nil, readErr
		}
		if putResp.StatusCode == http.StatusPermanentRedirect {
			// HTTP 308 Resume Incomplete: chunk accepted, continue to next chunk.
			if isFinal {
				return nil, errors.New("Google 云盘断点续传在最后一片未完成提交")
			}
			offset += chunkLen
			continue
		}
		if putResp.StatusCode >= 200 && putResp.StatusCode < 300 {
			var uploaded driveAPIFile
			if err := json.Unmarshal(respBody, &uploaded); err != nil {
				return nil, err
			}
			uploaded.ID = sanitizeDriveFileID(uploaded.ID)
			if uploaded.ID == "" {
				return nil, errors.New("上传至 Google 云盘未返回有效文件 ID")
			}
			return &uploaded, nil
		}
		return nil, &ColabOneHTTPError{
			StatusCode: putResp.StatusCode,
			Message:    fmt.Sprintf("上传文件分片至 Google 云盘失败（HTTP %d）", putResp.StatusCode),
		}
	}
	return nil, errors.New("上传至 Google 云盘未完成")
}

func (c *ColabOneController) driveDownloadFileBytes(ctx context.Context, token, quotaProject, fileID string, maxBytes int64) ([]byte, error) {
	cleanID := sanitizeDriveFileID(fileID)
	if cleanID == "" {
		return nil, errors.New("云盘文件 ID 不合法")
	}
	u := c.driveAPIBase() + "/files/" + cleanID + "?alt=media"
	status, data, err := c.doDriveAPIRequest(ctx, http.MethodGet, u, token, quotaProject, nil, nil, maxBytes)
	if err != nil {
		return nil, err
	}
	if status < 200 || status >= 300 {
		return nil, &ColabOneHTTPError{StatusCode: status, Message: fmt.Sprintf("下载 Google 云盘文件失败（HTTP %d）", status)}
	}
	return data, nil
}

type colabOneLocalAutoExportItem struct {
	ID         string
	AccountKey string
	AccountGen uint64
}

var errLocalOutputAccountChanged = errors.New("Google 账号已变更，请重新导出作品")

func (c *ColabOneController) exportLocalAPIOutputToDrive(ctx context.Context, identity string) (map[string]any, error) {
	return c.exportLocalAPIOutputToDriveForAccount(ctx, identity, "", 0, false)
}

func (c *ColabOneController) exportLocalAPIOutputToDriveForAccount(
	ctx context.Context,
	identity string,
	expectedAccountKey string,
	expectedAccountGen uint64,
	enforceExpectedAccount bool,
) (map[string]any, error) {
	c.localOutputExportMu.Lock()
	defer c.localOutputExportMu.Unlock()
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	accountGen := c.accountGen.Load()
	accountKey := c.currentDriveAccountKey()
	if enforceExpectedAccount {
		if expectedAccountKey == "" || accountKey != expectedAccountKey || accountGen != expectedAccountGen {
			return nil, errLocalOutputAccountChanged
		}
	}
	checkAccount := func() error {
		if err := ctx.Err(); err != nil {
			return err
		}
		if c.currentDriveAccountKey() != accountKey {
			return errLocalOutputAccountChanged
		}
		if enforceExpectedAccount && c.accountGen.Load() != expectedAccountGen {
			return errLocalOutputAccountChanged
		}
		if !enforceExpectedAccount && c.accountGen.Load() != accountGen {
			return errLocalOutputAccountChanged
		}
		return nil
	}
	cleanID := strings.ToLower(strings.TrimSpace(identity))
	c.localOutputsMu.Lock()
	var rec ColabOneLocalAPIOutputRecord
	found := false
	if c.localOutputsIndex != nil {
		if item, ok := c.localOutputsIndex.Items[cleanID]; ok && item != nil {
			rec = *item
			found = true
		}
	}
	c.localOutputsMu.Unlock()
	if !found {
		return nil, errors.New("未找到本地 API 作品记录")
	}
	if accountKey != "" && rec.DriveAccountKey == accountKey && rec.DriveExported && sanitizeDriveFileID(rec.DriveFileID) != "" {
		return map[string]any{
			"ok":                  true,
			"id":                  rec.ID,
			"filename":            rec.Filename,
			"remote_folder":       rec.DriveFolder,
			"drive_path":          rec.DrivePath,
			"drive_file_id":       rec.DriveFileID,
			"drive_web_view_link": rec.DriveWebViewURL,
			"already_exists":      true,
			"size":                rec.Size,
		}, nil
	}

	canDirect, quotaProject := c.driveDirectReadReady()
	if !canDirect {
		return nil, errors.New("请先完成 Google 云盘授权后再直传导出作品")
	}
	token, err := c.driveAccessToken(ctx)
	if err != nil {
		return nil, err
	}
	if err := checkAccount(); err != nil {
		return nil, err
	}
	filePath := filepath.Join(c.localOutputsDir(), rec.ID+"."+rec.Extension)
	maxAllowedSize := colabOneLocalOutputMaxFileSizeForExt(rec.Extension)
	if !isSafeCacheDir(c.directory) || !isSafeCacheDir(c.localOutputsDir()) || !isSafeCacheFileTarget(filePath) {
		return nil, errors.New("读取本地作品文件失败")
	}
	lfi, lstatErr := os.Lstat(filePath)
	if lstatErr != nil || lfi.Mode()&os.ModeSymlink != 0 || !lfi.Mode().IsRegular() || lfi.Size() <= 0 || lfi.Size() > maxAllowedSize {
		return nil, errors.New("读取本地作品文件失败")
	}
	file, openErr := os.Open(filePath)
	if openErr != nil {
		return nil, errors.New("读取本地作品文件失败")
	}
	defer file.Close()
	ffi, fstatErr := file.Stat()
	if fstatErr != nil || !ffi.Mode().IsRegular() || !os.SameFile(lfi, ffi) || ffi.Size() <= 0 || ffi.Size() > maxAllowedSize {
		return nil, errors.New("读取本地作品文件失败")
	}
	fileSize := ffi.Size()

	rootID, err := c.driveEnsureChildFolder(ctx, token, quotaProject, "root", colabOneDriveFolderName)
	if err != nil {
		return nil, err
	}
	outputsID, err := c.driveEnsureChildFolder(ctx, token, quotaProject, rootID, "outputs")
	if err != nil {
		return nil, err
	}
	if err := checkAccount(); err != nil {
		return nil, err
	}
	var uploaded *driveAPIFile
	if fileSize > colabOneDriveResumableThresholdBytes {
		uploaded, err = c.driveUploadResumableFile(ctx, token, quotaProject, outputsID, rec.Filename, rec.Mime, file, fileSize)
	} else {
		rawBytes, readErr := io.ReadAll(io.LimitReader(file, fileSize+1))
		if readErr != nil || int64(len(rawBytes)) != fileSize {
			return nil, errors.New("读取本地作品文件失败")
		}
		uploaded, err = c.driveUploadMultipartFile(ctx, token, quotaProject, outputsID, rec.Filename, rec.Mime, rawBytes)
	}
	if err != nil {
		return nil, err
	}

	remoteFolder := colabOneDriveFolderName + "/outputs"
	drivePath := remoteFolder + "/" + rec.Filename

	c.localOutputsMu.Lock()
	var persistErr error
	stillExists := false
	if c.localOutputsIndex != nil {
		if item, ok := c.localOutputsIndex.Items[cleanID]; ok && item != nil {
			stillExists = true
			previous := *item
			item.DriveExported = true
			item.DriveAccountKey = accountKey
			item.DriveFolder = remoteFolder
			item.DrivePath = drivePath
			item.DriveFileID = strings.TrimSpace(uploaded.ID)
			item.DriveWebViewURL = sanitizeDriveWebViewLink(uploaded.WebViewLink)
			persistErr = c.persistLocalOutputsIndexLocked()
			if persistErr != nil {
				*item = previous
			}
		}
	}
	c.localOutputsMu.Unlock()
	if !stillExists {
		if strings.TrimSpace(uploaded.ID) != "" && c.currentDriveAccountKey() == accountKey {
			baseCtx := c.rootCtx
			if baseCtx == nil {
				baseCtx = context.Background()
			}
			trashCtx, cancel := context.WithTimeout(baseCtx, 15*time.Second)
			_, _ = c.trashDriveFileIDs(trashCtx, uploaded.ID)
			cancel()
		}
		return nil, errors.New("未找到本地 API 作品记录")
	}
	if persistErr != nil {
		return nil, fmt.Errorf("作品已上传至 Google 云盘，但保存本地导出记录失败：%w", persistErr)
	}

	res := map[string]any{
		"ok":                  true,
		"id":                  rec.ID,
		"filename":            rec.Filename,
		"remote_folder":       remoteFolder,
		"drive_path":          drivePath,
		"drive_file_id":       strings.TrimSpace(uploaded.ID),
		"drive_web_view_link": sanitizeDriveWebViewLink(uploaded.WebViewLink),
		"size":                rec.Size,
	}
	if c.activity != nil {
		c.log(fmt.Sprintf("已将本地 API 作品直传至 Google 云盘：My Drive / %s / %s", remoteFolder, rec.Filename), "云盘", "info")
	}
	return res, nil
}

func (c *ColabOneController) resetLocalAutoExportForAccountSwitch() {
	c.localAutoExportMu.Lock()
	c.localAutoExportQueue = nil
	c.localAutoExportQueued = nil
	cancel := c.localAutoExportCancel
	c.localAutoExportCancel = nil
	c.localAutoExportMu.Unlock()
	if cancel != nil {
		cancel()
	}
}

func (c *ColabOneController) triggerBackgroundLocalAPIOutputDriveExport(identity string) {
	cleanID := strings.ToLower(strings.TrimSpace(identity))
	if !reHex32ID.MatchString(cleanID) {
		return
	}
	if (c.stop != nil && c.stop.IsSet()) || (c.rootCtx != nil && c.rootCtx.Err() != nil) {
		return
	}
	if !c.background && c.driveAPIBaseURL == "" {
		return
	}
	canDirect, _ := c.driveDirectReadReady()
	if !canDirect {
		return
	}
	accountGen := c.accountGen.Load()
	accountKey := c.currentDriveAccountKey()
	if accountKey == "" || c.accountGen.Load() != accountGen {
		return
	}
	queueKey := fmt.Sprintf("%d|%s|%s", accountGen, accountKey, cleanID)
	entry := colabOneLocalAutoExportItem{
		ID:         cleanID,
		AccountKey: accountKey,
		AccountGen: accountGen,
	}
	c.localAutoExportMu.Lock()
	if c.accountGen.Load() != accountGen {
		c.localAutoExportMu.Unlock()
		return
	}
	if c.localAutoExportQueued == nil {
		c.localAutoExportQueued = make(map[string]bool)
	}
	if c.localAutoExportQueued[queueKey] {
		c.localAutoExportMu.Unlock()
		return
	}
	c.localAutoExportQueued[queueKey] = true
	c.localAutoExportQueue = append(c.localAutoExportQueue, entry)
	if c.localAutoExportActive {
		c.localAutoExportMu.Unlock()
		return
	}
	c.localAutoExportActive = true
	c.localAutoExportMu.Unlock()

	if !c.spawn(func() {
		c.runLocalAPIOutputDriveAutoExportWorker()
	}) {
		c.localAutoExportMu.Lock()
		c.localAutoExportActive = false
		delete(c.localAutoExportQueued, queueKey)
		for i, item := range c.localAutoExportQueue {
			if item == entry {
				c.localAutoExportQueue = append(c.localAutoExportQueue[:i], c.localAutoExportQueue[i+1:]...)
				break
			}
		}
		c.localAutoExportMu.Unlock()
	}
}

func (c *ColabOneController) runLocalAPIOutputDriveAutoExportWorker() {
	released := false
	defer func() {
		if !released {
			c.localAutoExportMu.Lock()
			c.localAutoExportCancel = nil
			c.localAutoExportActive = false
			c.localAutoExportMu.Unlock()
		}
	}()
	for {
		c.localAutoExportMu.Lock()
		if (c.stop != nil && c.stop.IsSet()) || (c.rootCtx != nil && c.rootCtx.Err() != nil) {
			c.localAutoExportQueue = nil
			c.localAutoExportQueued = nil
			c.localAutoExportCancel = nil
			c.localAutoExportActive = false
			released = true
			c.localAutoExportMu.Unlock()
			return
		}
		if len(c.localAutoExportQueue) == 0 {
			c.localAutoExportCancel = nil
			c.localAutoExportActive = false
			released = true
			c.localAutoExportMu.Unlock()
			return
		}
		item := c.localAutoExportQueue[0]
		c.localAutoExportQueue = c.localAutoExportQueue[1:]
		delete(c.localAutoExportQueued, fmt.Sprintf("%d|%s|%s", item.AccountGen, item.AccountKey, item.ID))
		c.localAutoExportMu.Unlock()

		if c.accountGen.Load() != item.AccountGen || c.currentDriveAccountKey() != item.AccountKey {
			continue
		}
		canDirect, _ := c.driveDirectReadReady()
		if !canDirect {
			continue
		}
		if !c.hasLocalAPIOutput(item.ID) {
			continue
		}
		baseCtx := c.rootCtx
		if baseCtx == nil {
			baseCtx = context.Background()
		}
		exportCtx, cancel := context.WithTimeout(baseCtx, 120*time.Second)
		c.localAutoExportMu.Lock()
		if c.accountGen.Load() != item.AccountGen {
			c.localAutoExportMu.Unlock()
			cancel()
			continue
		}
		c.localAutoExportCancel = cancel
		c.localAutoExportMu.Unlock()

		_, err := c.exportLocalAPIOutputToDriveForAccount(exportCtx, item.ID, item.AccountKey, item.AccountGen, true)

		c.localAutoExportMu.Lock()
		c.localAutoExportCancel = nil
		c.localAutoExportMu.Unlock()
		cancel()

		if err != nil {
			if errors.Is(err, context.Canceled) || errors.Is(err, errLocalOutputAccountChanged) ||
				(c.stop != nil && c.stop.IsSet()) || (c.rootCtx != nil && c.rootCtx.Err() != nil) ||
				!c.hasLocalAPIOutput(item.ID) {
				continue
			}
			if c.activity != nil {
				c.log(fmt.Sprintf("本地 API 作品自动同步至 Google 云盘失败（可在作品卡片手动重试）：%s", SafeMessage(err.Error())), "云盘", "warning")
			}
		}
	}
}

// ---------------------------------------------------------------------------
// Local async task tracking (merged into Snapshot().runtime.tasks)
// ---------------------------------------------------------------------------

func (t *colabOneLocalTask) toMap() map[string]any {
	elapsed := t.ElapsedSeconds
	if t.State == "running" && t.StartedAt > 0 {
		elapsed = nowUnixFloat() - t.StartedAt
		if elapsed < 0 {
			elapsed = 0
		}
	}
	logs := make([]map[string]any, 0, len(t.Logs))
	for _, entry := range t.Logs {
		logs = append(logs, map[string]any{
			"seq":     entry.Seq,
			"time":    entry.Time,
			"message": entry.Message,
			"level":   entry.Level,
		})
	}
	m := map[string]any{
		"id":              t.ID,
		"kind":            t.Kind,
		"model_id":        t.ModelID,
		"workflow_name":   t.WorkflowName,
		"summary":         t.Summary,
		"state":           t.State,
		"progress":        t.Progress,
		"message":         t.Message,
		"error":           t.Error,
		"created_at":      t.CreatedAt,
		"started_at":      t.StartedAt,
		"elapsed_seconds": elapsed,
		"logs":            logs,
		"local_api":       true,
	}
	if t.FinishedAt != nil {
		m["finished_at"] = *t.FinishedAt
	}
	return m
}

func (c *ColabOneController) startLocalTask(kind, modelID, workflowName, summary string) (*colabOneLocalTask, context.Context) {
	task, ctx, _ := c.startLocalTaskWithID("", kind, modelID, workflowName, summary)
	return task, ctx
}

// startLocalTaskWithID reserves a caller-assigned task identity before issuing
// the provider request. Existing tasks, including terminal tasks, are never replaced.
func (c *ColabOneController) startLocalTaskWithID(taskID, kind, modelID, workflowName, summary string) (*colabOneLocalTask, context.Context, error) {
	if taskID != "" && !reHex32ID.MatchString(taskID) {
		return nil, nil, errors.New("本地任务编号格式不合法")
	}
	now := nowUnixFloat()
	baseCtx := c.rootCtx
	if baseCtx == nil {
		baseCtx = context.Background()
	}
	taskCtx, cancel := context.WithCancel(baseCtx)
	t := &colabOneLocalTask{
		ID:           taskID,
		Kind:         kind,
		ModelID:      modelID,
		WorkflowName: workflowName,
		Summary:      summary,
		State:        "running",
		Progress:     0.05,
		Message:      "正在准备请求...",
		CreatedAt:    now,
		StartedAt:    now,
		CancelFn:     cancel,
		Logs: []colabOneLocalTaskLog{
			{Seq: 1, Time: now, Message: "已启动本地官方 API 任务：" + workflowName, Level: "info"},
		},
	}
	c.localTasksMu.Lock()
	if c.localTasks == nil {
		c.localTasks = make(map[string]*colabOneLocalTask)
	}
	if taskID == "" {
		for {
			t.ID = newRandomHex32ID()
			if _, exists := c.localTasks[t.ID]; !exists {
				break
			}
		}
	} else if _, exists := c.localTasks[taskID]; exists {
		c.localTasksMu.Unlock()
		cancel()
		return nil, nil, errors.New("本地任务编号已存在，请重新发起生成")
	}
	c.localTasks[t.ID] = t
	// Keep at most 24 finished local tasks in memory.
	if len(c.localTasks) > 24 {
		var doneList []*colabOneLocalTask
		for _, item := range c.localTasks {
			if item.State != "running" {
				doneList = append(doneList, item)
			}
		}
		sort.Slice(doneList, func(i, j int) bool {
			return doneList[i].CreatedAt < doneList[j].CreatedAt
		})
		for len(c.localTasks) > 24 && len(doneList) > 0 {
			delete(c.localTasks, doneList[0].ID)
			doneList = doneList[1:]
		}
	}
	// The registered task is mutable only under localTasksMu. Return a detached
	// initial snapshot so callers cannot race the worker while building an RPC reply.
	initial := *t
	initial.Logs = append([]colabOneLocalTaskLog(nil), t.Logs...)
	initial.CancelFn = nil
	c.localTasksMu.Unlock()
	return &initial, taskCtx, nil
}

func (c *ColabOneController) updateLocalTask(taskID string, progress float64, message, logLine, level string) {
	c.localTasksMu.Lock()
	defer c.localTasksMu.Unlock()
	t, ok := c.localTasks[taskID]
	if !ok || t == nil || t.State != "running" {
		return
	}
	if progress >= 0 && progress <= 1 {
		t.Progress = progress
	}
	if message != "" {
		t.Message = message
	}
	if logLine != "" {
		if level == "" {
			level = "info"
		}
		t.Logs = append(t.Logs, colabOneLocalTaskLog{
			Seq:     int64(len(t.Logs) + 1),
			Time:    nowUnixFloat(),
			Message: logLine,
			Level:   level,
		})
	}
}

func (c *ColabOneController) finishLocalTask(taskID, state, message, errMsg string) bool {
	return c.finishLocalTaskWithContext(nil, taskID, state, message, errMsg)
}

// Completion and cancellation share one lock so a cancelled synchronous task
// cannot publish a provider response that arrived after cancellation.
func (c *ColabOneController) finishLocalTaskWithContext(ctx context.Context, taskID, state, message, errMsg string) bool {
	c.localTasksMu.Lock()
	t, ok := c.localTasks[taskID]
	if !ok || t == nil || t.State != "running" || (ctx != nil && ctx.Err() != nil) {
		c.localTasksMu.Unlock()
		return false
	}
	c.finishLocalTaskLocked(t, state, message, errMsg)
	task := t.toMap()
	c.localTasksMu.Unlock()
	c.emitLocalTaskNotification(task)
	return true
}

func (c *ColabOneController) emitLocalTaskNotification(task map[string]any) {
	state := asString(task["state"])
	if c.notifier == nil || (state != "completed" && state != "failed") {
		return
	}
	locale := c.effectiveNotificationLocale()
	var outputs []any
	c.localOutputsMu.Lock()
	if c.localOutputsIndex != nil {
		for _, rec := range c.localOutputsIndex.Items {
			if rec != nil && rec.TaskID == asString(task["id"]) {
				outputs = append(outputs, rec.toOutputMap())
			}
		}
	}
	c.localOutputsMu.Unlock()
	c.mu.Lock()
	pending, ok := c.buildTaskNotificationLocked("", task, asString(task["kind"]), state,
		asString(task["message"]), asString(task["error"]), nowUnixFloat(), outputs, nil,
		asMapSlice(c.data["workflows"]), locale)
	c.mu.Unlock()
	if !ok {
		return
	}
	if state == "failed" {
		pending.event.Subtitle = notifyLocalePick(locale, "官方 API 图像生成异常，需要检查", "官方 API 圖像生成異常，需要檢查", "官方 API 圖像生成異常，需要檢查", "Image API generation encountered an error", "画像 API で生成エラーが発生しました", "이미지 API 생성 중 오류가 발생했습니다")
		pending.event.ActionHint = notifyLocalePick(locale, "请返回 ColabOne 查看任务日志、服务商配置和参考图片。", "請返回 ColabOne 查看任務日誌、服務商設定和參考圖片。", "請返回 ColabOne 查看任務日誌、服務商設定和參考圖片。", "Open ColabOne to inspect task logs, provider settings, and reference images.", "ColabOne でタスクログ、プロバイダー設定、参照画像をご確認ください。", "ColabOne에서 작업 로그, 제공업체 설정 및 참조 이미지를 확인하세요.")
	}
	c.emitPendingNotifications([]pendingControllerNotification{pending})
}

func (c *ColabOneController) finishLocalTaskLocked(t *colabOneLocalTask, state, message, errMsg string) {
	now := nowUnixFloat()
	t.State = state
	if state == "completed" {
		t.Progress = 1.0
	}
	if message != "" {
		t.Message = message
	}
	t.Error = errMsg
	t.FinishedAt = &now
	t.ElapsedSeconds = now - t.StartedAt
	if t.ElapsedSeconds < 0 {
		t.ElapsedSeconds = 0
	}
	if t.CancelFn != nil {
		t.CancelFn()
		t.CancelFn = nil
	}
	lvl := "info"
	logMsg := message
	if state == "failed" {
		lvl = "error"
		if errMsg != "" {
			logMsg = errMsg
		}
	} else if state == "cancelled" {
		lvl = "warning"
		logMsg = "任务已取消"
	}
	if logMsg != "" {
		t.Logs = append(t.Logs, colabOneLocalTaskLog{
			Seq:     int64(len(t.Logs) + 1),
			Time:    now,
			Message: logMsg,
			Level:   lvl,
		})
	}
}

func (c *ColabOneController) cancelLocalTask(taskID string) (map[string]any, bool) {
	c.localTasksMu.Lock()
	defer c.localTasksMu.Unlock()
	t, ok := c.localTasks[taskID]
	if !ok || t == nil {
		return nil, false
	}
	if t.State == "running" {
		c.finishLocalTaskLocked(t, "cancelled", "已取消", "")
	}
	return map[string]any{"ok": true, "id": taskID, "state": t.State}, true
}

// Serialize publication with cancellation so a cancelled task cannot publish a
// late provider response or revive its terminal state.
func (c *ColabOneController) saveLocalTaskOutput(ctx context.Context, taskID string, rec ColabOneLocalAPIOutputRecord, data []byte) (*ColabOneLocalAPIOutputRecord, error) {
	return c.saveLocalTaskOutputWithOptions(ctx, taskID, rec, data, false)
}

func (c *ColabOneController) saveLocalTaskOutputWithOptions(ctx context.Context, taskID string, rec ColabOneLocalAPIOutputRecord, data []byte, skipAutoDriveExport bool) (*ColabOneLocalAPIOutputRecord, error) {
	c.localTasksMu.Lock()
	if err := ctx.Err(); err != nil {
		c.localTasksMu.Unlock()
		return nil, err
	}
	t := c.localTasks[taskID]
	if t == nil || t.State != "running" {
		c.localTasksMu.Unlock()
		return nil, context.Canceled
	}
	saved, err := c.saveLocalAPIOutput(rec, data)
	c.localTasksMu.Unlock()
	if err == nil && saved != nil && !skipAutoDriveExport {
		c.triggerBackgroundLocalAPIOutputDriveExport(saved.ID)
	}
	return saved, err
}

func (c *ColabOneController) mergeLocalTasksIntoRuntime(rt map[string]any) {
	if rt == nil {
		return
	}
	c.localTasksMu.Lock()
	if len(c.localTasks) == 0 {
		c.localTasksMu.Unlock()
		return
	}
	locals := make([]map[string]any, 0, len(c.localTasks))
	for _, t := range c.localTasks {
		locals = append(locals, t.toMap())
	}
	c.localTasksMu.Unlock()

	existing := asMapSlice(rt["tasks"])
	combined := make([]map[string]any, 0, len(existing)+len(locals))
	combined = append(combined, existing...)
	combined = append(combined, locals...)
	sort.SliceStable(combined, func(i, j int) bool {
		ci, _ := asFloat(combined[i]["created_at"])
		cj, _ := asFloat(combined[j]["created_at"])
		return ci > cj
	})
	rt["tasks"] = combined
}
