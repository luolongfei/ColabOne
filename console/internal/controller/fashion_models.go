package controller

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"image"
	_ "image/jpeg"
	_ "image/png"
	"math"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"
	"unicode/utf8"

	_ "golang.org/x/image/webp"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
)

const (
	colabOneFashionModelsDirName       = "fashion-models"
	colabOneShareFashionModelsDirName  = "share-fashion-models"
	colabOneFashionModelsIndexName     = "index.json"
	colabOneFashionModelsDriveFolder   = "fashion-models"
	colabOneFashionModelGenCapability  = "comfyui_fashion_model_gen"
	colabOneFashionModelTaskCapability = "comfyui_fashion_model_gen_task_id"
	colabOneFashionModelGenUpgradeHint = "当前远端服务版本暂不支持开源 AI 模特生成引擎（Qwen-Image-2.1 / FLUX.2），请先点击顶部「立即热更新」升级远端服务后再试"
	colabOneFashionModelsMaxCount      = 120
	colabOneShareFashionModelsMaxCount = 30
	colabOneFashionModelMaxImageBytes  = 24 * 1024 * 1024
)

var (
	reFashionModelID  = regexp.MustCompile(`^[a-z0-9_-]{4,64}$`)
	validFashionRoles = map[string]bool{"front": true, "side": true, "back": true, "closeup": true, "full_body": true, "auto": true}
)

// ColabOneFashionModelView stores a single angle image belonging to a saved AI model.
type ColabOneFashionModelView struct {
	Role        string  `json:"role"`
	Filename    string  `json:"filename"`
	MIME        string  `json:"mime"`
	Size        int64   `json:"size"`
	SHA256      string  `json:"sha256"`
	CreatedAt   float64 `json:"created_at"`
	DriveFileID string  `json:"drive_file_id,omitempty"`
}

// ColabOneFashionModelRecord represents a reusable multi-view AI model persona saved
// locally under <configDir>/fashion-models/ and optionally synced with Google Drive.
type ColabOneFashionModelRecord struct {
	ID              string                     `json:"id"`
	Name            string                     `json:"name"`
	Audience        string                     `json:"audience"`
	Style           string                     `json:"style,omitempty"`
	Engine          string                     `json:"engine"`
	PromptZh        string                     `json:"prompt_zh,omitempty"`
	PromptEn        string                     `json:"prompt_en,omitempty"`
	Notes           string                     `json:"notes,omitempty"`
	Views           []ColabOneFashionModelView `json:"views"`
	CreatedAt       float64                    `json:"created_at"`
	UpdatedAt       float64                    `json:"updated_at"`
	DriveSynced     bool                       `json:"drive_synced,omitempty"`
	DriveFolderID   string                     `json:"drive_folder_id,omitempty"`
	DriveAccountKey string                     `json:"drive_account_key,omitempty"`
}

type colabOneFashionModelsIndex struct {
	Version int                                    `json:"version"`
	Models  map[string]*ColabOneFashionModelRecord `json:"models"`
	Deleted map[string]float64                     `json:"deleted,omitempty"`
}

func (c *ColabOneController) fashionModelsDir() string {
	return c.fashionModelsDirForScope("")
}

func (c *ColabOneController) fashionModelsDirForScope(shareID string) string {
	if strings.TrimSpace(c.directory) == "" {
		return ""
	}
	if shareID == "" {
		return filepath.Join(c.directory, colabOneFashionModelsDirName)
	}
	if !reColabOneShareScopeID.MatchString(shareID) {
		return ""
	}
	return filepath.Join(c.directory, colabOneShareFashionModelsDirName, shareID)
}

func (c *ColabOneController) fashionModelsIndexPath() string {
	return c.fashionModelsIndexPathForScope("")
}

func (c *ColabOneController) fashionModelsIndexPathForScope(shareID string) string {
	dir := c.fashionModelsDirForScope(shareID)
	if dir == "" {
		return ""
	}
	return filepath.Join(dir, colabOneFashionModelsIndexName)
}

func (c *ColabOneController) fashionModelsMaxCountForScope(shareID string) int {
	if shareID != "" {
		return colabOneShareFashionModelsMaxCount
	}
	return colabOneFashionModelsMaxCount
}

func (c *ColabOneController) loadFashionModelsIndexFromDisk(shareID string) *colabOneFashionModelsIndex {
	idx := &colabOneFashionModelsIndex{
		Version: 1,
		Models:  make(map[string]*ColabOneFashionModelRecord),
	}
	path := c.fashionModelsIndexPathForScope(shareID)
	if path == "" {
		return idx
	}
	raw, _, err := readRegularFileBounded(path, 16*1024*1024)
	if err != nil || len(raw) == 0 {
		return idx
	}
	var parsed colabOneFashionModelsIndex
	if json.Unmarshal(raw, &parsed) != nil || parsed.Models == nil {
		return idx
	}
	idx.Deleted = make(map[string]float64)
	for id, deletedAt := range parsed.Deleted {
		if reFashionModelID.MatchString(id) && deletedAt > 0 {
			idx.Deleted[id] = deletedAt
		}
	}
	dir := c.fashionModelsDirForScope(shareID)
	maxCount := c.fashionModelsMaxCountForScope(shareID)
	for id, rec := range parsed.Models {
		cleanID := strings.ToLower(strings.TrimSpace(id))
		if idx.Deleted[cleanID] > 0 || !reFashionModelID.MatchString(cleanID) || rec == nil || len(rec.Views) > 6 || len(idx.Models) >= maxCount {
			continue
		}
		if _, err := c.safeFashionModelDirForScope(shareID, cleanID); err != nil || validateFashionModelMetadata(rec) != nil {
			continue
		}
		validViews := make([]ColabOneFashionModelView, 0, len(rec.Views))
		for _, v := range rec.Views {
			fname := strings.TrimSpace(v.Filename)
			if !validFashionViewFilename(fname) || !validFashionRoles[v.Role] {
				continue
			}
			fpath := filepath.Join(dir, cleanID, fname)
			info, stErr := os.Lstat(fpath)
			if stErr != nil || info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() {
				continue
			}
			v.Filename = fname
			validViews = append(validViews, v)
		}
		if len(validViews) == 0 {
			continue
		}
		rec.ID = cleanID
		rec.Views = validViews
		idx.Models[cleanID] = rec
	}
	return idx
}

func (c *ColabOneController) loadFashionModels() {
	c.fashionModelsMu.Lock()
	defer c.fashionModelsMu.Unlock()
	c.fashionModelsIndex = c.loadFashionModelsIndexFromDisk("")
}

func (c *ColabOneController) ensureFashionModelsIndexForScopeLocked(shareID string) *colabOneFashionModelsIndex {
	if shareID == "" {
		if c.fashionModelsIndex == nil {
			c.fashionModelsIndex = &colabOneFashionModelsIndex{
				Version: 1,
				Models:  make(map[string]*ColabOneFashionModelRecord),
			}
		}
		return c.fashionModelsIndex
	}
	if c.shareFashionModels == nil {
		c.shareFashionModels = make(map[string]*colabOneFashionModelsIndex)
	}
	if idx := c.shareFashionModels[shareID]; idx != nil {
		return idx
	}
	idx := c.loadFashionModelsIndexFromDisk(shareID)
	c.shareFashionModels[shareID] = idx
	return idx
}

func (c *ColabOneController) persistFashionModelsLocked() error {
	return c.persistFashionModelsForScopeLocked("")
}

func (c *ColabOneController) persistFashionModelsForScopeLocked(shareID string) error {
	path := c.fashionModelsIndexPathForScope(shareID)
	idx := c.ensureFashionModelsIndexForScopeLocked(shareID)
	if path == "" || idx == nil {
		return nil
	}
	return AtomicJSON(path, idx)
}

func (c *ColabOneController) cleanupShareFashionModels(shareID string) error {
	if !reColabOneShareScopeID.MatchString(shareID) {
		return errors.New("分享编号无效")
	}
	dir := c.fashionModelsDirForScope(shareID)
	c.fashionModelsMu.Lock()
	defer c.fashionModelsMu.Unlock()
	if dir == "" || !isSafeCacheDir(c.directory) || !isSafeCacheDir(filepath.Join(c.directory, colabOneShareFashionModelsDirName)) || !isSafeCacheDir(dir) {
		return errors.New("分享模特目录状态异常，无法安全清理")
	}
	if err := os.RemoveAll(dir); err != nil {
		return fmt.Errorf("清理分享模特文件失败：%w", err)
	}
	// Preserve the in-memory index on any failure so the deleted share remains
	// retryable until its isolated files have actually been removed.
	if c.shareFashionModels != nil {
		delete(c.shareFashionModels, shareID)
	}
	return nil
}

func (c *ColabOneController) countFashionModelsForScope(shareID string) int {
	if shareID != "" && !reColabOneShareScopeID.MatchString(shareID) {
		return 0
	}
	c.fashionModelsMu.Lock()
	defer c.fashionModelsMu.Unlock()
	idx := c.ensureFashionModelsIndexForScopeLocked(shareID)
	if idx == nil {
		return 0
	}
	return len(idx.Models)
}

func cloneFashionModelRecord(src *ColabOneFashionModelRecord) *ColabOneFashionModelRecord {
	if src == nil {
		return nil
	}
	cp := *src
	cp.Views = append([]ColabOneFashionModelView(nil), src.Views...)
	return &cp
}

func (r *ColabOneFashionModelRecord) toMap() map[string]any {
	if r == nil {
		return nil
	}
	views := make([]map[string]any, 0, len(r.Views))
	for _, v := range r.Views {
		vm := map[string]any{
			"role":       v.Role,
			"filename":   v.Filename,
			"mime":       v.MIME,
			"size":       v.Size,
			"sha256":     v.SHA256,
			"created_at": v.CreatedAt,
		}
		if v.DriveFileID != "" {
			vm["drive_file_id"] = v.DriveFileID
		}
		views = append(views, vm)
	}
	m := map[string]any{
		"id":           r.ID,
		"name":         r.Name,
		"audience":     r.Audience,
		"style":        r.Style,
		"engine":       r.Engine,
		"prompt_zh":    r.PromptZh,
		"prompt_en":    r.PromptEn,
		"notes":        r.Notes,
		"views":        views,
		"created_at":   r.CreatedAt,
		"updated_at":   r.UpdatedAt,
		"drive_synced": r.DriveSynced,
	}
	if r.DriveFolderID != "" {
		m["drive_folder_id"] = r.DriveFolderID
	}
	return m
}

func decodeBase64ImageInput(raw string) ([]byte, string, error) {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return nil, "", errors.New("图像内容为空")
	}
	b64Part := trimmed
	if strings.HasPrefix(trimmed, "data:") {
		comma := strings.IndexByte(trimmed, ',')
		if comma <= 5 || !strings.HasSuffix(strings.ToLower(trimmed[5:comma]), ";base64") {
			return nil, "", errors.New("Data URL 格式不合法")
		}
		b64Part = strings.TrimSpace(trimmed[comma+1:])
	}
	if len(b64Part) > base64.StdEncoding.EncodedLen(colabOneFashionModelMaxImageBytes) {
		return nil, "", errors.New("单张图像大小超过 24 MB 上限")
	}
	data, err := base64.StdEncoding.DecodeString(b64Part)
	if err != nil {
		data, err = base64.RawStdEncoding.DecodeString(b64Part)
		if err != nil {
			return nil, "", fmt.Errorf("解码图像 Base64 失败：%w", err)
		}
	}
	mimeType, err := validateFashionImageBytes(data)
	if err != nil {
		return nil, "", err
	}
	return data, mimeType, nil
}

func validateFashionImageBytes(data []byte) (string, error) {
	if len(data) == 0 || len(data) > colabOneFashionModelMaxImageBytes {
		return "", errors.New("图像为空或超过 24 MB 上限")
	}
	mimeType := detectImageBytesMIME(data)
	if mimeType == "" {
		return "", errors.New("仅支持有效的 PNG、JPEG 或 WebP 图像")
	}
	cfg, _, err := image.DecodeConfig(bytes.NewReader(data))
	if err != nil || cfg.Width <= 0 || cfg.Height <= 0 ||
		cfg.Width > 16384 || cfg.Height > 16384 || int64(cfg.Width)*int64(cfg.Height) > 64*1024*1024 {
		return "", errors.New("图像格式损坏或分辨率超过限制")
	}
	return mimeType, nil
}

func validFashionViewFilename(name string) bool {
	return name != "" && name != "." && name != ".." && len(name) <= 255 &&
		!strings.ContainsAny(name, "/:") && !strings.ContainsRune(name, 92) &&
		!strings.ContainsRune(name, 0) && filepath.Base(name) == name
}

// Only real directories may contain library assets. Check each app-controlled
// ancestor as well as the model directory so a symlink cannot escape the library.
func (c *ColabOneController) safeFashionModelDir(id string) (string, error) {
	return c.safeFashionModelDirForScope("", id)
}

func (c *ColabOneController) safeFashionModelDirForScope(shareID, id string) (string, error) {
	dir := c.fashionModelsDirForScope(shareID)
	if dir == "" || !reFashionModelID.MatchString(id) || !isSafeCacheDir(c.directory) {
		return "", errors.New("本地模特目录状态异常")
	}
	if shareID != "" {
		if !isSafeCacheDir(filepath.Join(c.directory, colabOneShareFashionModelsDirName)) {
			return "", errors.New("本地模特目录状态异常")
		}
	}
	if !isSafeCacheDir(dir) {
		return "", errors.New("本地模特目录状态异常")
	}
	modelDir := filepath.Join(dir, id)
	if !isSafeCacheDir(modelDir) {
		return "", errors.New("本地模特目录状态异常，已拒绝访问")
	}
	return modelDir, nil
}

func detectImageBytesMIME(data []byte) string {
	if len(data) >= 8 && bytes.Equal(data[:8], []byte{0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'}) {
		return "image/png"
	}
	if len(data) >= 3 && data[0] == 0xff && data[1] == 0xd8 && data[2] == 0xff {
		return "image/jpeg"
	}
	if len(data) >= 12 && string(data[:4]) == "RIFF" && string(data[8:12]) == "WEBP" {
		return "image/webp"
	}
	return ""
}

func extFromImageMIME(mimeType string) string {
	switch strings.ToLower(strings.TrimSpace(mimeType)) {
	case "image/jpeg", "image/jpg":
		return "jpg"
	case "image/webp":
		return "webp"
	default:
		return "png"
	}
}

func normalizeFashionRole(raw string) string {
	r := strings.ToLower(strings.TrimSpace(raw))
	if validFashionRoles[r] {
		return r
	}
	return "front"
}

func (c *ColabOneController) readFashionModelViewBytes(modelID, roleOrFilename string) ([]byte, *ColabOneFashionModelView, error) {
	return c.readFashionModelViewBytesForScope("", modelID, roleOrFilename)
}

func (c *ColabOneController) readFashionModelViewBytesForScope(shareID, modelID, roleOrFilename string) ([]byte, *ColabOneFashionModelView, error) {
	cleanID := strings.ToLower(strings.TrimSpace(modelID))
	modelDir, err := c.safeFashionModelDirForScope(shareID, cleanID)
	if err != nil {
		return nil, nil, err
	}
	// Hold the index lock through the bounded read so committed replacements or
	// deletions cannot remove the selected immutable asset before it is read.
	c.fashionModelsMu.Lock()
	defer c.fashionModelsMu.Unlock()
	idx := c.ensureFashionModelsIndexForScopeLocked(shareID)
	var rec *ColabOneFashionModelRecord
	if idx != nil {
		rec = idx.Models[cleanID]
	}
	if rec == nil || len(rec.Views) == 0 {
		return nil, nil, errors.New("未找到该模特记录")
	}
	target := strings.TrimSpace(roleOrFilename)
	for _, view := range rec.Views {
		if target != "" && !strings.EqualFold(view.Role, target) && !strings.EqualFold(view.Filename, target) {
			continue
		}
		if !validFashionViewFilename(view.Filename) {
			return nil, nil, errors.New("本地模特图像文件名不合法")
		}
		data, _, readErr := readRegularFileBounded(filepath.Join(modelDir, view.Filename), colabOneFashionModelMaxImageBytes)
		if readErr != nil || len(data) == 0 {
			return nil, nil, errors.New("读取本地模特图像失败")
		}
		mimeType, imageErr := validateFashionImageBytes(data)
		sum := sha256.Sum256(data)
		if imageErr != nil || (view.SHA256 != "" && !strings.EqualFold(view.SHA256, hex.EncodeToString(sum[:]))) {
			return nil, nil, errors.New("本地模特图像损坏或校验失败")
		}
		view.MIME = mimeType
		view.Size = int64(len(data))
		return data, &view, nil
	}
	return nil, nil, errors.New("未找到指定的模特视角")
}

func (c *ColabOneController) resolveFashionImagePayload(item map[string]any) ([]byte, string, string, error) {
	return c.resolveFashionImagePayloadForScope("", item)
}

func (c *ColabOneController) resolveFashionImagePayloadForScope(shareID string, item map[string]any) ([]byte, string, string, error) {
	if item == nil {
		return nil, "", "", errors.New("图像参数为空")
	}
	if dataURL := asTrimmedString(item["data_url"]); dataURL != "" {
		data, mimeType, err := decodeBase64ImageInput(dataURL)
		if err != nil {
			return nil, "", "", err
		}
		fname := asTrimmedString(item["filename"])
		if fname == "" {
			fname = "image." + extFromImageMIME(mimeType)
		}
		return data, fname, mimeType, nil
	}
	if b64 := asTrimmedString(item["data"]); b64 != "" {
		data, mimeType, err := decodeBase64ImageInput(b64)
		if err != nil {
			return nil, "", "", err
		}
		fname := asTrimmedString(item["filename"])
		if fname == "" {
			fname = "image." + extFromImageMIME(mimeType)
		}
		return data, fname, mimeType, nil
	}
	if mid := asTrimmedString(item["model_id"]); mid != "" {
		role := asTrimmedString(item["role"])
		if role == "" {
			role = asTrimmedString(item["filename"])
		}
		data, view, err := c.readFashionModelViewBytesForScope(shareID, mid, role)
		if err != nil {
			return nil, "", "", err
		}
		return data, view.Filename, view.MIME, nil
	}
	return nil, "", "", errors.New("缺少有效的图像内容或引用")
}

// ---------------------------------------------------------------------------
// AI Model Library CRUD + Google Drive Backup/Sync
// ---------------------------------------------------------------------------

func (c *ColabOneController) handleFashionModelsList(payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	c.fashionModelsMu.Lock()
	idx := c.ensureFashionModelsIndexForScopeLocked(shareID)
	models := make([]*ColabOneFashionModelRecord, 0)
	if idx != nil {
		for _, rec := range idx.Models {
			models = append(models, cloneFashionModelRecord(rec))
		}
	}
	c.fashionModelsMu.Unlock()

	sort.Slice(models, func(i, j int) bool {
		if models[i].UpdatedAt != models[j].UpdatedAt {
			return models[i].UpdatedAt > models[j].UpdatedAt
		}
		return models[i].ID < models[j].ID
	})

	outModels := make([]map[string]any, 0, len(models))
	for _, rec := range models {
		outModels = append(outModels, rec.toMap())
	}
	canDrive := false
	driveFolder := ""
	if shareID == "" {
		canDrive, _ = c.driveDirectReadReady()
		driveFolder = colabOneDriveFolderName + "/" + colabOneFashionModelsDriveFolder
	}
	return map[string]any{
		"ok":             true,
		"models":         outModels,
		"can_drive_sync": canDrive,
		"drive_folder":   driveFolder,
	}, nil
}

func (c *ColabOneController) lockFashionModelsMutation(ctx context.Context) (func(), error) {
	c.fashionModelsMu.Lock()
	if c.fashionModelsOpSem == nil {
		c.fashionModelsOpSem = make(chan struct{}, 1)
	}
	sem := c.fashionModelsOpSem
	c.fashionModelsMu.Unlock()
	select {
	case sem <- struct{}{}:
		if err := ctx.Err(); err != nil {
			<-sem
			return nil, err
		}
		return func() { <-sem }, nil
	case <-ctx.Done():
		return nil, ctx.Err()
	}
}

// replaceFashionModelLocked rolls back the in-memory index if its durable commit
// fails. Callers hold fashionModelsMu and serialize mutations with fashionModelsOpSem.
func (c *ColabOneController) replaceFashionModelLocked(id string, rec *ColabOneFashionModelRecord) error {
	return c.replaceFashionModelForScopeLocked("", id, rec)
}

func (c *ColabOneController) replaceFashionModelForScopeLocked(shareID, id string, rec *ColabOneFashionModelRecord) error {
	idx := c.ensureFashionModelsIndexForScopeLocked(shareID)
	previous := idx.Models[id]
	if idx.Deleted == nil {
		idx.Deleted = make(map[string]float64)
	}
	previousDeleted, wasDeleted := idx.Deleted[id]
	if rec == nil {
		delete(idx.Models, id)
		idx.Deleted[id] = nowUnixFloat()
	} else {
		idx.Models[id] = rec
		delete(idx.Deleted, id)
	}
	if err := c.persistFashionModelsForScopeLocked(shareID); err != nil {
		if wasDeleted {
			idx.Deleted[id] = previousDeleted
		} else {
			delete(idx.Deleted, id)
		}
		if previous == nil {
			delete(idx.Models, id)
		} else {
			idx.Models[id] = previous
		}
		return err
	}
	return nil
}

func validateFashionModelMetadata(rec *ColabOneFashionModelRecord) error {
	fields := []struct {
		name  string
		value string
		max   int
	}{
		{"名称", rec.Name, 80}, {"适用人群", rec.Audience, 64}, {"风格", rec.Style, 256},
		{"引擎", rec.Engine, 64}, {"中文提示词", rec.PromptZh, 8000},
		{"英文提示词", rec.PromptEn, 8000}, {"备注", rec.Notes, 4000},
	}
	for _, field := range fields {
		if utf8.RuneCountInString(field.value) > field.max {
			return fmt.Errorf("模特%s不能超过 %d 字符", field.name, field.max)
		}
	}
	return nil
}

// commitFashionModel writes content-addressed assets first and commits the index
// last. Old assets remain intact until the index is durable; failed saves only
// remove newly created files, preserving the previous usable model.
func (c *ColabOneController) commitFashionModel(ctx context.Context, rec *ColabOneFashionModelRecord, images map[string][]byte) error {
	return c.commitFashionModelForScope(ctx, "", rec, images)
}

func (c *ColabOneController) commitFashionModelForScope(ctx context.Context, shareID string, rec *ColabOneFashionModelRecord, images map[string][]byte) error {
	if err := validateFashionModelMetadata(rec); err != nil {
		return err
	}
	c.fashionModelsMu.Lock()
	defer c.fashionModelsMu.Unlock()
	modelDir, err := c.safeFashionModelDirForScope(shareID, rec.ID)
	if err != nil {
		return err
	}
	idx := c.ensureFashionModelsIndexForScopeLocked(shareID)
	maxCount := c.fashionModelsMaxCountForScope(shareID)
	var previous *ColabOneFashionModelRecord
	if idx != nil {
		previous = idx.Models[rec.ID]
		if previous == nil && len(idx.Models) >= maxCount {
			return fmt.Errorf("本地模特库最多保存 %d 位模特，请先清理不常用的旧模特", maxCount)
		}
	}
	if err := os.MkdirAll(modelDir, 0o700); err != nil {
		return err
	}
	if _, err := c.safeFashionModelDirForScope(shareID, rec.ID); err != nil {
		return err
	}
	created := []string{}
	committed := false
	defer func() {
		if !committed {
			for _, path := range created {
				_ = os.Remove(path)
			}
			if previous == nil {
				_ = os.Remove(modelDir)
			}
		}
	}()
	keep := make(map[string]bool, len(rec.Views))
	for _, view := range rec.Views {
		if !validFashionViewFilename(view.Filename) {
			return errors.New("模特图像文件名不合法")
		}
		data, ok := images[view.Filename]
		if !ok {
			return errors.New("模特图像内容缺失")
		}
		dst := filepath.Join(modelDir, view.Filename)
		if !isSafeCacheFileTarget(dst) {
			return errors.New("本地模特图像路径不安全")
		}
		existing, exists, readErr := readRegularFileBounded(dst, colabOneFashionModelMaxImageBytes)
		if readErr != nil {
			return readErr
		}
		if exists {
			if !bytes.Equal(existing, data) {
				return errors.New("本地模特图像校验冲突")
			}
		} else {
			tmp, err := os.CreateTemp(modelDir, ".model-*.tmp")
			if err != nil {
				return err
			}
			tmpName := tmp.Name()
			if _, err = tmp.Write(data); err == nil {
				err = tmp.Sync()
			}
			closeErr := tmp.Close()
			if err == nil {
				err = closeErr
			}
			if err == nil {
				err = colabOneRenameReplace(tmpName, dst)
			}
			if err != nil {
				_ = os.Remove(tmpName)
				return err
			}
			created = append(created, dst)
		}
		keep[view.Filename] = true
	}
	if err := ctx.Err(); err != nil {
		return err
	}
	if err := c.replaceFashionModelForScopeLocked(shareID, rec.ID, rec); err != nil {
		return err
	}
	committed = true
	if entries, err := os.ReadDir(modelDir); err == nil {
		for _, entry := range entries {
			if !entry.IsDir() && !keep[entry.Name()] {
				_ = os.Remove(filepath.Join(modelDir, entry.Name()))
			}
		}
	}
	return nil
}

func (c *ColabOneController) handleFashionModelsSave(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	ctx, cancel := c.withRootContext(ctx)
	defer cancel()
	unlock, lockErr := c.lockFashionModelsMutation(ctx)
	if lockErr != nil {
		return nil, lockErr
	}
	defer unlock()
	name := strings.TrimSpace(asString(payload["name"]))
	if name == "" {
		name = "AI 专属模特 " + time.Now().Format("0102-1504")
	}
	if len([]rune(name)) > 80 {
		name = string([]rune(name)[:80])
	}
	modelID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	if modelID == "" {
		modelID = "m_" + newRandomHex32ID()[:12]
	}
	if _, err := c.safeFashionModelDirForScope(shareID, modelID); err != nil {
		return nil, err
	}
	rawViews := asAnySlice(payload["views"])
	if len(rawViews) == 0 || len(rawViews) > 6 {
		return nil, errors.New("请提供 1 至 6 张模特照片")
	}
	now := nowUnixFloat()
	views := make([]ColabOneFashionModelView, 0, len(rawViews))
	images := make(map[string][]byte, len(rawViews))
	for i, rv := range rawViews {
		vm := asMap(rv)
		if vm == nil {
			return nil, fmt.Errorf("第 %d 张模特图无效", i+1)
		}
		role := normalizeFashionRole(asString(vm["role"]))
		data, _, mimeType, err := c.resolveFashionImagePayloadForScope(shareID, vm)
		if err != nil {
			return nil, fmt.Errorf("第 %d 张模特图无效：%w", i+1, err)
		}
		sum := sha256.Sum256(data)
		shaHex := hex.EncodeToString(sum[:])
		fname := fmt.Sprintf("%s_%s.%s", role, shaHex, extFromImageMIME(mimeType))
		if _, exists := images[fname]; exists {
			continue
		}
		images[fname] = data
		views = append(views, ColabOneFashionModelView{Role: role, Filename: fname, MIME: mimeType,
			Size: int64(len(data)), SHA256: shaHex, CreatedAt: now})
	}
	rec := &ColabOneFashionModelRecord{
		ID: modelID, Name: name, Audience: asTrimmedString(payload["audience"]),
		Style: asTrimmedString(payload["style"]), Engine: asTrimmedString(payload["engine"]),
		PromptZh: asTrimmedString(payload["prompt_zh"]), PromptEn: asTrimmedString(payload["prompt_en"]),
		Notes: asTrimmedString(payload["notes"]), Views: views, CreatedAt: now, UpdatedAt: now,
	}
	c.fashionModelsMu.Lock()
	idx := c.ensureFashionModelsIndexForScopeLocked(shareID)
	if idx != nil {
		if previous := idx.Models[modelID]; previous != nil {
			rec.CreatedAt = previous.CreatedAt
			if shareID == "" {
				rec.DriveFolderID = previous.DriveFolderID
				rec.DriveAccountKey = previous.DriveAccountKey
			}
		}
	}
	c.fashionModelsMu.Unlock()
	if err := c.commitFashionModelForScope(ctx, shareID, rec, images); err != nil {
		return nil, err
	}
	if shareID != "" {
		c.log(fmt.Sprintf("已为工作流分享 %s 保存独立 AI 模特「%s」（%d 个视角）", shareID, rec.Name, len(rec.Views)), "AI 模特库", "info")
	} else {
		c.log(fmt.Sprintf("已将 AI 模特「%s」（%d 个视角）保存至本地模特库", rec.Name, len(rec.Views)), "AI 模特库", "info")
	}
	return map[string]any{"ok": true, "model": rec.toMap()}, nil
}

func (c *ColabOneController) handleFashionModelsDelete(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	ctx, cancel := c.withRootContext(ctx)
	defer cancel()
	unlock, lockErr := c.lockFashionModelsMutation(ctx)
	if lockErr != nil {
		return nil, lockErr
	}
	defer unlock()
	modelID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	modelDir, err := c.safeFashionModelDirForScope(shareID, modelID)
	if err != nil {
		return nil, err
	}
	c.fashionModelsMu.Lock()
	var previous *ColabOneFashionModelRecord
	idx := c.ensureFashionModelsIndexForScopeLocked(shareID)
	if idx != nil {
		previous = cloneFashionModelRecord(idx.Models[modelID])
	}
	c.fashionModelsMu.Unlock()
	driveTrashed := false
	if shareID == "" && asBool(payload["delete_drive"]) && previous != nil && sanitizeDriveFileID(previous.DriveFolderID) != "" {
		if previous.DriveAccountKey != c.currentDriveAccountKey() {
			return nil, errors.New("请切换到同步该模特时使用的 Google 账户后再删除云端副本")
		}
		ok, err := c.trashDriveFileIDs(ctx, previous.DriveFolderID)
		if err != nil {
			return nil, err
		}
		if !ok {
			return nil, errors.New("请先完成 Google 云盘授权后再删除云端模特")
		}
		driveTrashed = true
	}
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	c.fashionModelsMu.Lock()
	if previous != nil {
		err = c.replaceFashionModelForScopeLocked(shareID, modelID, nil)
		if err == nil {
			err = os.RemoveAll(modelDir)
		}
	}
	c.fashionModelsMu.Unlock()
	if err != nil {
		return nil, err
	}
	if previous != nil {
		c.log(fmt.Sprintf("已从模特库移除 AI 模特「%s」", previous.Name), "AI 模特库", "info")
	}
	return map[string]any{"ok": true, "id": modelID, "drive_trashed": driveTrashed}, nil
}

func (c *ColabOneController) handleFashionModelsAsset(payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	modelID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	role := asTrimmedString(payload["role"])
	if role == "" {
		role = asTrimmedString(payload["filename"])
	}
	data, view, err := c.readFashionModelViewBytesForScope(shareID, modelID, role)
	if err != nil {
		return nil, err
	}
	b64 := base64.StdEncoding.EncodeToString(data)
	return map[string]any{
		"ok":       true,
		"id":       modelID,
		"role":     view.Role,
		"filename": view.Filename,
		"mime":     view.MIME,
		"size":     len(data),
		"data":     b64,
		"data_url": "data:" + view.MIME + ";base64," + b64,
	}, nil
}

func (c *ColabOneController) driveListChildFolders(ctx context.Context, token, quotaProject, parentID string) ([]driveAPIFile, error) {
	q := fmt.Sprintf("'%s' in parents and mimeType = 'application/vnd.google-apps.folder' and trashed = false", escapeDriveQueryLiteral(parentID))
	var all []driveAPIFile
	pageToken := ""
	seen := map[string]bool{}
	for page := 0; page < 10; page++ {
		u := c.driveAPIBase() + "/files?q=" + url.QueryEscape(q) + "&fields=nextPageToken,files(id,name,modifiedTime)&pageSize=200&spaces=drive"
		if pageToken != "" {
			u += "&pageToken=" + url.QueryEscape(pageToken)
		}
		status, body, err := c.doDriveAPIRequest(ctx, http.MethodGet, u, token, quotaProject, nil, nil, colabOneDriveMaxListBodyBytes)
		if err != nil {
			return nil, err
		}
		if status != http.StatusOK {
			return nil, &ColabOneHTTPError{StatusCode: status, Message: fmt.Sprintf("读取 Google 云盘模特库目录失败（HTTP %d）", status)}
		}
		var parsed struct {
			NextPageToken string
			Files         []driveAPIFile
		}
		if err := json.Unmarshal(body, &parsed); err != nil {
			return nil, err
		}
		all = append(all, parsed.Files...)
		pageToken = strings.TrimSpace(parsed.NextPageToken)
		if pageToken == "" {
			return all, nil
		}
		if seen[pageToken] {
			return nil, errors.New("Google 云盘返回重复的分页标识")
		}
		seen[pageToken] = true
	}
	return nil, errors.New("Google 云盘模特库目录超出读取上限")
}

// Update existing metadata in place. Trashing it before uploading its replacement
// would destroy the only restorable manifest whenever an upload fails.
func (c *ColabOneController) writeFashionDriveMetadata(ctx context.Context, token, quotaProject, folderID, fileID string, data []byte) error {
	if fileID == "" {
		_, err := c.driveUploadMultipartFile(ctx, token, quotaProject, folderID, "meta.json", "application/json", data)
		return err
	}
	u := c.driveUploadBase() + "/files/" + url.PathEscape(fileID) + "?uploadType=media&fields=id"
	status, _, err := c.doDriveAPIRequest(ctx, http.MethodPatch, u, token, quotaProject, bytes.NewReader(data),
		map[string]string{"Content-Type": "application/json"}, 64*1024)
	if err != nil {
		return err
	}
	if status != http.StatusOK {
		return &ColabOneHTTPError{StatusCode: status, Message: fmt.Sprintf("更新 Google 云盘模特元数据失败（HTTP %d）", status)}
	}
	return nil
}

func (c *ColabOneController) handleFashionModelsDriveSync(ctx context.Context) (any, error) {
	// Network work only holds the mutation lock; local reads and snapshots remain
	// available while save/delete/sync cannot overwrite each other's state.
	ctx, cancel := c.withRootContext(ctx)
	defer cancel()
	unlock, lockErr := c.lockFashionModelsMutation(ctx)
	if lockErr != nil {
		return nil, lockErr
	}
	defer unlock()
	canDirect, quotaProject := c.driveDirectReadReady()
	if !canDirect {
		return nil, errors.New("请先完成 Google 云盘授权后再同步 AI 模特库")
	}
	accountKey := c.currentDriveAccountKey()
	checkAccount := func() error {
		if err := ctx.Err(); err != nil {
			return err
		}
		if c.currentDriveAccountKey() != accountKey {
			return errors.New("Google 账户已切换，请重新同步模特库")
		}
		return nil
	}
	token, err := c.driveAccessToken(ctx)
	if err != nil {
		return nil, err
	}
	rootID, err := c.driveEnsureChildFolder(ctx, token, quotaProject, "root", colabOneDriveFolderName)
	if err != nil {
		return nil, err
	}
	libFolderID, err := c.driveEnsureChildFolder(ctx, token, quotaProject, rootID, colabOneFashionModelsDriveFolder)
	if err != nil {
		return nil, err
	}
	remoteFolders, err := c.driveListChildFolders(ctx, token, quotaProject, libFolderID)
	if err != nil {
		return nil, err
	}
	remoteByName := make(map[string]driveAPIFile, len(remoteFolders))
	for _, f := range remoteFolders {
		name := strings.ToLower(strings.TrimSpace(f.Name))
		if reFashionModelID.MatchString(name) && sanitizeDriveFileID(f.ID) != "" {
			remoteByName[name] = f
		}
	}
	c.fashionModelsMu.Lock()
	localSnap := make(map[string]*ColabOneFashionModelRecord)
	deleted := make(map[string]bool)
	if c.fashionModelsIndex != nil {
		for id := range c.fashionModelsIndex.Deleted {
			deleted[id] = true
		}
		for id, rec := range c.fashionModelsIndex.Models {
			localSnap[id] = cloneFashionModelRecord(rec)
		}
	}
	c.fashionModelsMu.Unlock()
	uploaded, downloaded := 0, 0
	for id, rec := range localSnap {
		if err := checkAccount(); err != nil {
			return nil, err
		}
		rf, existsRemote := remoteByName[id]
		// A saved folder ID can belong to a prior account or a deleted backup.
		// Only reuse folders discovered beneath the current account's library.
		folderID := ""
		if existsRemote {
			folderID = rf.ID
		} else {
			folderID, err = c.driveEnsureChildFolder(ctx, token, quotaProject, libFolderID, id)
			if err != nil {
				return nil, err
			}
		}
		existingFiles, err := c.driveListChildFiles(ctx, token, quotaProject, folderID)
		if err != nil {
			return nil, err
		}
		existingMap := make(map[string]driveAPIFile, len(existingFiles))
		for _, ef := range existingFiles {
			existingMap[ef.Name] = ef
		}
		complete := sanitizeDriveFileID(existingMap["meta.json"].ID) != ""
		for _, view := range rec.Views {
			if sanitizeDriveFileID(existingMap[view.Filename].ID) == "" {
				complete = false
			}
		}
		if complete && rec.DriveSynced && rec.DriveFolderID == folderID && rec.DriveAccountKey == accountKey {
			continue
		}
		updated := cloneFashionModelRecord(rec)
		for i := range updated.Views {
			v := &updated.Views[i]
			imgBytes, _, err := c.readFashionModelViewBytes(id, v.Filename)
			if err != nil {
				return nil, fmt.Errorf("同步模特「%s」失败：%w", rec.Name, err)
			}
			if ef, ok := existingMap[v.Filename]; ok && sanitizeDriveFileID(ef.ID) != "" {
				v.DriveFileID = ef.ID
				continue
			}
			up, err := c.driveUploadMultipartFile(ctx, token, quotaProject, folderID, v.Filename, v.MIME, imgBytes)
			if err != nil {
				return nil, err
			}
			v.DriveFileID = up.ID
		}
		updated.DriveSynced = true
		updated.DriveFolderID = folderID
		updated.DriveAccountKey = accountKey
		metaBytes, err := json.MarshalIndent(updated, "", "  ")
		if err != nil {
			return nil, err
		}
		if err := checkAccount(); err != nil {
			return nil, err
		}
		if err := c.writeFashionDriveMetadata(ctx, token, quotaProject, folderID, sanitizeDriveFileID(existingMap["meta.json"].ID), metaBytes); err != nil {
			return nil, err
		}
		if err := checkAccount(); err != nil {
			return nil, err
		}
		c.fashionModelsMu.Lock()
		err = c.replaceFashionModelLocked(id, updated)
		c.fashionModelsMu.Unlock()
		if err != nil {
			return nil, err
		}
		uploaded++
	}
	for id, rf := range remoteByName {
		if deleted[id] {
			continue
		}
		if _, existsLocal := localSnap[id]; existsLocal {
			continue
		}
		if err := checkAccount(); err != nil {
			return nil, err
		}
		childFiles, err := c.driveListChildFiles(ctx, token, quotaProject, rf.ID)
		if err != nil {
			return nil, err
		}
		fileMap := make(map[string]driveAPIFile, len(childFiles))
		for _, cf := range childFiles {
			fileMap[cf.Name] = cf
		}
		metaFile, hasMeta := fileMap["meta.json"]
		if !hasMeta {
			continue // A prior upload may have stopped before its first manifest.
		}
		metaBytes, err := c.driveDownloadFileBytes(ctx, token, quotaProject, metaFile.ID, 2<<20)
		if err != nil {
			return nil, err
		}
		var rec ColabOneFashionModelRecord
		if err := json.Unmarshal(metaBytes, &rec); err != nil || len(rec.Views) == 0 || len(rec.Views) > 6 ||
			math.IsNaN(rec.CreatedAt) || math.IsInf(rec.CreatedAt, 0) || math.IsNaN(rec.UpdatedAt) || math.IsInf(rec.UpdatedAt, 0) {
			return nil, fmt.Errorf("Google 云盘模特 %s 的元数据无效", id)
		}
		if _, err := c.safeFashionModelDir(id); err != nil {
			return nil, err
		}
		images := make(map[string][]byte, len(rec.Views))
		for i := range rec.Views {
			v := &rec.Views[i]
			if !validFashionViewFilename(v.Filename) || !validFashionRoles[v.Role] {
				return nil, fmt.Errorf("Google 云盘模特 %s 的视角信息无效", id)
			}
			cf, hasFile := fileMap[v.Filename]
			if !hasFile {
				return nil, fmt.Errorf("Google 云盘模特 %s 缺少视角图像 %s", id, v.Role)
			}
			imgBytes, err := c.driveDownloadFileBytes(ctx, token, quotaProject, cf.ID, colabOneFashionModelMaxImageBytes)
			if err != nil {
				return nil, err
			}
			mimeType, err := validateFashionImageBytes(imgBytes)
			if err != nil {
				return nil, err
			}
			sum := sha256.Sum256(imgBytes)
			shaHex := hex.EncodeToString(sum[:])
			if v.SHA256 != "" && !strings.EqualFold(v.SHA256, shaHex) {
				return nil, fmt.Errorf("Google 云盘模特 %s 的图像校验失败", id)
			}
			// Keep valid existing filenames for compatibility with saved library refs.
			v.MIME, v.Size, v.SHA256, v.DriveFileID = mimeType, int64(len(imgBytes)), shaHex, cf.ID
			images[v.Filename] = imgBytes
		}
		rec.ID, rec.DriveSynced, rec.DriveFolderID, rec.DriveAccountKey = id, true, rf.ID, accountKey
		if err := checkAccount(); err != nil {
			return nil, err
		}
		if err := c.commitFashionModel(ctx, &rec, images); err != nil {
			return nil, err
		}
		downloaded++
	}
	c.log(fmt.Sprintf("AI 模特库已完成 Google 云盘同步：上传 %d 位，恢复 %d 位", uploaded, downloaded), "AI 模特库", "info")
	listRes, err := c.handleFashionModelsList(nil)
	if err != nil {
		return nil, err
	}
	res := asMap(listRes)
	res["uploaded"], res["downloaded"] = uploaded, downloaded
	return res, nil
}

// ---------------------------------------------------------------------------
// Two-Step AI Model Studio Generation (Dual-Track: Official API or Remote Colab)
// ---------------------------------------------------------------------------

func fashionAspectDimensions(aspect string) (int, int) {
	switch strings.TrimSpace(aspect) {
	case "1:1":
		return 1024, 1024
	case "4:5":
		return 1024, 1280
	case "2:3":
		return 1024, 1536
	case "9:16":
		return 864, 1536
	default: // "3:4"
		return 1008, 1344
	}
}

// fashionDimensionsForEngine returns optimal studio resolution per generation engine
// while preserving exact aspect ratios and each backend's divisibility constraints
// (native 2K for Seedream 5.5, high-detail studio tier for OpenAI GPT Image 2.6,
// and multiple-of-32 ~1.8MP tier for Qwen-Image-2.1 and FLUX.2 [dev]).
func fashionDimensionsForEngine(engine, aspect string) (int, int) {
	eng := strings.ToLower(strings.TrimSpace(engine))
	switch eng {
	case "api_volcengine":
		switch strings.TrimSpace(aspect) {
		case "1:1":
			return 2048, 2048
		case "4:5":
			return 1728, 2160
		case "2:3":
			return 1600, 2400
		case "9:16":
			return 1440, 2560
		default: // "3:4"
			return 1728, 2304
		}
	case "api_openai":
		switch strings.TrimSpace(aspect) {
		case "1:1":
			return 1536, 1536
		case "4:5":
			return 1280, 1600
		case "2:3":
			return 1280, 1920
		case "9:16":
			return 1152, 2048
		default: // "3:4"
			return 1344, 1792
		}
	default: // colab_qwen21, colab_flux2 — strictly divisible by 32
		switch strings.TrimSpace(aspect) {
		case "1:1":
			return 1344, 1344
		case "4:5":
			return 1152, 1440
		case "2:3":
			return 1088, 1632
		case "9:16":
			return 864, 1536
		default: // "3:4"
			return 1152, 1536
		}
	}
}

func fashionCloseupDimensionsForEngine(engine string) (int, int) {
	switch strings.ToLower(strings.TrimSpace(engine)) {
	case "api_volcengine":
		return 1728, 2160
	case "api_openai":
		return 1280, 1600
	default:
		return 1152, 1440
	}
}

func containsCJKRunes(s string) bool {
	for _, r := range s {
		if (r >= 0x4e00 && r <= 0x9fff) || (r >= 0x3400 && r <= 0x4dbf) {
			return true
		}
	}
	return false
}

func fashionViewRoleLabelZh(role string) string {
	switch strings.ToLower(strings.TrimSpace(role)) {
	case "front":
		return "正面全身"
	case "side":
		return "45° 侧面全身"
	case "back":
		return "背面全身"
	case "closeup":
		return "面部与发型特写"
	case "full_body":
		return "全身自然姿态"
	default:
		return role
	}
}

func fashionModelHandGuardrail(audience string, useZh bool) string {
	switch strings.ToLower(strings.TrimSpace(audience)) {
	case "kids_toddler":
		if useZh {
			return "幼童细腻柔嫩肤质、小巧圆润幼童小手与短圆自然五指（绝不出现成人化骨感大手）"
		}
		return "smooth baby-soft toddler skin, tiny softly rounded toddler hands with short chubby natural five fingers (never adult-sized or bony hands)"
	case "kids_young":
		if useZh {
			return "儿童细嫩柔和肤质、符合年龄比例的小巧圆润童手与短柔自然五指（绝不出现粗糙或骨感成人手）"
		}
		return "delicate smooth child skin, petite softly rounded child hands with short natural five fingers proportional to a young child (never bony or rough adult hands)"
	case "kids_older":
		if useZh {
			return "少年清新柔润肤质、纤细小巧的儿童手部比例与自然五指（无粗糙成人手纹）"
		}
		return "smooth youthful child skin, petite age-accurate child hands with natural five fingers free of rough adult veins or knuckles"
	default:
		if useZh {
			return "真实自然肌肤纹理、五官清晰、人体比例准确、与年龄相符的自然五指"
		}
		return "realistic natural age-appropriate skin finish, crisp facial features, accurate anatomy, age-accurate five natural fingers"
	}
}

func buildFashionHeroModelPrompt(promptText, audience, style string) string {
	base := strings.TrimSpace(promptText)
	if containsCJKRunes(base) {
		audPrefix := ""
		switch strings.ToLower(strings.TrimSpace(audience)) {
		case "kids_toddler":
			audPrefix = "正规商业童装电商目录棚拍画册，2-3岁东亚幼童模特："
		case "kids_young":
			audPrefix = "正规商业童装电商目录棚拍画册，4-6岁东亚小童模特："
		case "kids_older":
			audPrefix = "正规商业童装电商目录棚拍画册，7-10岁东亚中大童模特："
		case "kids_teen":
			audPrefix = "正规商业少年服装电商目录棚拍画册，11-14岁东亚大童模特："
		case "adult_female":
			audPrefix = "高端商业女装电商目录棚拍画册，成年时尚女装模特："
		case "adult_male":
			audPrefix = "高端商业男装电商目录棚拍画册，成年时尚男装模特："
		}
		styleClause := ""
		if s := strings.TrimSpace(style); s != "" {
			styleClause = " 风格基调：" + s + "。"
		}
		handClause := fashionModelHandGuardrail(audience, true)
		guardrails := " 全身正面站立定妆照，自然端正面向镜头，双臂自然垂放，穿着干净得体、极简纯浅灰无标修身纯棉圆领打底衫、同色系简约直筒纯棉长裤和纯白运动鞋（无Logo、无花哨印花、无外套）。置于极简无缝浅灰摄影棚弧形背景，45度柔和自然窗光，85mm全画幅人像镜头，" + handClause + "、五官清晰、人体比例准确、超清商业目录画质，无文字无水印。"
		return strings.TrimSpace(audPrefix + base + styleClause + guardrails)
	}
	audPrefix := ""
	switch strings.ToLower(strings.TrimSpace(audience)) {
	case "kids_toddler":
		audPrefix = "Wholesome commercial children's apparel catalog lookbook photography of a 2-3 year old East Asian toddler model, "
	case "kids_young":
		audPrefix = "Wholesome commercial children's apparel catalog lookbook photography of a 4-6 year old East Asian child model, "
	case "kids_older":
		audPrefix = "Wholesome commercial children's apparel catalog lookbook photography of a 7-10 year old East Asian child model, "
	case "kids_teen":
		audPrefix = "Wholesome commercial youth apparel catalog lookbook photography of an 11-14 year old East Asian teen model, "
	case "adult_female":
		audPrefix = "High-end commercial fashion e-commerce lookbook photography of a young adult female fashion model, "
	case "adult_male":
		audPrefix = "High-end commercial fashion e-commerce lookbook photography of a young adult male fashion model, "
	}
	styleClause := ""
	if s := strings.TrimSpace(style); s != "" {
		styleClause = " Aesthetic direction: " + s + "."
	}
	handClause := fashionModelHandGuardrail(audience, false)
	guardrails := " Full-body front-facing standing pose looking naturally at the camera, arms relaxed at sides, wearing clean modest plain light-gray fitted cotton crew-neck t-shirt, simple plain matching straight-leg cotton trousers, and clean plain white sneakers (zero logos, zero busy prints, zero outerwear). Clean minimalist seamless light-gray photography studio cyclorama background, soft diffused 45-degree studio daylight, " + handClause + ", crisp facial features, accurate anatomy, shot on 85mm full-frame portrait lens, ultra-sharp commercial catalog quality, zero text or watermarks."
	return strings.TrimSpace(audPrefix + base + styleClause + guardrails)
}

func buildFashionMultiViewPrompt(role, basePrompt, customViewPrompt string) string {
	viewSpec := strings.TrimSpace(customViewPrompt)
	useZh := containsCJKRunes(viewSpec) || containsCJKRunes(basePrompt)
	if useZh {
		if viewSpec == "" {
			switch role {
			case "side":
				viewSpec = "全身45度四分之三微侧站姿定妆照，头部微微转向镜头带自然温柔神情，清晰呈现侧面轮廓、发型侧面与自然站姿。"
			case "back":
				viewSpec = "完整全身背面定妆照，完全背对镜头从头到脚完整入画，清晰呈现后脑发型细节、肩颈线条、挺拔自然站姿与完整背影比例。"
			case "closeup":
				viewSpec = "肩部以上高清中近景面部与发型棚拍特写，正面看向镜头，五官立体清晰、肌肤纹理真实自然、发丝层次分明、神情温和自然。"
			case "full_body":
				viewSpec = "全身宽松构图自然棚拍站姿，重心轻微放松，头脚完整入画并留出干净地面余白。"
			default:
				viewSpec = "全身正面棚拍站立定妆照，自然端正看向镜头。"
			}
		}
		identityLock := "严格保持与参考正面定妆照完全一致的同一人物、五官面容、年龄感、肤色、发型、身高头身比例、与年龄相符的手掌大小与自然五指、所穿极简纯色无标打底服装与鞋履、以及极简无缝浅灰摄影棚柔光背景，柔和细腻自然肌肤质感，无文字无水印。"
		if strings.TrimSpace(basePrompt) != "" {
			return strings.TrimSpace(identityLock + " " + viewSpec + " 人物设定参考：" + strings.TrimSpace(basePrompt))
		}
		return strings.TrimSpace(identityLock + " " + viewSpec)
	}
	if viewSpec == "" {
		switch role {
		case "side":
			viewSpec = "Full-body 45-degree three-quarter side profile standing view, head turned slightly toward the camera with a gentle natural expression, showing clean side silhouette and posture."
		case "back":
			viewSpec = "Complete full-body rear back view facing away from the camera, clearly showing the exact back hairstyle, shoulders, back posture, and full silhouette from head to sneakers."
		case "closeup":
			viewSpec = "High-detail chest-up close-up studio portrait facing the camera, crisp facial identity, natural skin texture, clear hairstyle strands, warm authentic expression."
		case "full_body":
			viewSpec = "Full-body wide-framed relaxed studio walking stance with subtle weight shift, complete head-to-toe visibility with clean floor margin."
		default:
			viewSpec = "Full-body front-facing studio standing view looking directly at the camera."
		}
	}
	identityLock := "Strictly preserve the EXACT same person, facial features, age, ethnicity, hairstyle, skin tone, body height/proportions, age-accurate hand size and natural five fingers, soft age-appropriate skin finish, minimalist solid-color plain basewear outfit and shoes, and seamless light-gray studio backdrop from the reference photo."
	if strings.TrimSpace(basePrompt) != "" {
		return strings.TrimSpace(identityLock + " " + viewSpec + " Subject context: " + strings.TrimSpace(basePrompt))
	}
	return strings.TrimSpace(identityLock + " " + viewSpec)
}

func colabOneMergeCancelContext(parent, cancelSrc context.Context) (context.Context, context.CancelFunc) {
	ctx, cancel := context.WithCancel(parent)
	if cancelSrc != nil {
		go func() {
			select {
			case <-cancelSrc.Done():
				cancel()
			case <-ctx.Done():
			}
		}()
	}
	return ctx, cancel
}

// buildFashionExpandedHeroModelPrompt preserves an already AI-expanded prompt's
// specific wardrobe/lighting details without injecting conflicting basewear colors,
// while still enforcing pediatric hand/skin age proportion lock on child models.
func buildFashionExpandedHeroModelPrompt(expandedPrompt, style string, audience ...string) string {
	base := strings.TrimSpace(expandedPrompt)
	if base == "" {
		return ""
	}
	aud := ""
	if len(audience) > 0 {
		aud = strings.ToLower(strings.TrimSpace(audience[0]))
	}
	isPediatric := aud == "kids_toddler" || aud == "kids_young" || aud == "kids_older"
	if containsCJKRunes(base) {
		var parts []string
		parts = append(parts, base)
		if s := strings.TrimSpace(style); s != "" && !strings.Contains(base, s) {
			parts = append(parts, "风格基调："+s+"。")
		}
		if isPediatric {
			parts = append(parts, "手部与肤质比例锁定："+fashionModelHandGuardrail(aud, true)+"。")
		}
		if !strings.Contains(base, "无水印") {
			parts = append(parts, "商业棚拍超清定妆画质，自然五指，无文字无水印。")
		}
		return strings.TrimSpace(strings.Join(parts, " "))
	}
	var parts []string
	parts = append(parts, base)
	if s := strings.TrimSpace(style); s != "" && !strings.Contains(base, s) {
		parts = append(parts, "Aesthetic direction: "+s+".")
	}
	if isPediatric {
		parts = append(parts, "Hand & skin age proportion lock: "+fashionModelHandGuardrail(aud, false)+".")
	}
	if !strings.Contains(strings.ToLower(base), "watermark") {
		parts = append(parts, "Ultra-sharp commercial studio catalog quality, five natural fingers, zero text or watermarks.")
	}
	return strings.TrimSpace(strings.Join(parts, " "))
}

func (c *ColabOneController) handleFashionModelGenerateHero(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	shareTaskID, err := colabOneFashionShareTaskID(shareID, payload)
	if err != nil {
		return nil, err
	}
	allowLoopback := !asBool(payload["_forbid_loopback"])
	engine := strings.ToLower(strings.TrimSpace(asString(payload["engine"])))
	if engine == "" {
		engine = "colab_qwen21"
	}
	promptExpanded := asTrimmedString(payload["prompt_expanded"])
	if promptExpanded == "" {
		promptExpanded = asTrimmedString(payload["prompt_en"])
	}
	promptZh := asTrimmedString(payload["prompt_zh"])
	audience := asTrimmedString(payload["audience"])
	style := asTrimmedString(payload["style"])
	var fullPrompt string
	if promptExpanded != "" {
		fullPrompt = buildFashionExpandedHeroModelPrompt(promptExpanded, style, audience)
	} else if promptZh != "" {
		fullPrompt = buildFashionHeroModelPrompt(promptZh, audience, style)
	} else {
		return nil, errors.New("请先输入模特描述或点击「AI 扩写」生成提示词")
	}
	aspect := asTrimmedString(payload["aspect_preset"])
	count := 2
	if v, ok := asInt(payload["count"]); ok && v >= 1 && v <= 4 {
		count = v
	}

	if utf8.RuneCountInString(fullPrompt) > 8000 {
		return nil, errors.New("模特提示词过长，请缩短到 8000 字符以内（含生成约束）")
	}
	w, h := fashionDimensionsForEngine(engine, aspect)

	// Official Third-Party API track (zero Colab GPU required!)
	if engine == "api_volcengine" || engine == "api_openai" {
		pid := aiprovider.ColabOneProviderVolcengine
		if engine == "api_openai" {
			pid = aiprovider.ColabOneProviderOpenAI
		}
		allowHostKeys := parseColabOneAllowHostAPIKeys(shareID, payload)
		resolved := c.resolveAIProviderForScope(shareID, pid, allowHostKeys)
		prof := resolved.Profile
		if !allowLoopback && !resolved.UsingHostKey {
			if _, urlErr := aiprovider.ValidateColabOneProviderBaseURLWithOptions(prof.BaseURL, false); urlErr != nil {
				return nil, urlErr
			}
		}
		modelName := strings.TrimSpace(prof.ImageModel)
		if modelName == "" {
			modelName = aiprovider.DefaultColabOneAIProviderProfile(pid).ImageModel
		}
		providerLabel := fashionTryonProviderLabel(pid)
		task, taskCtx, err := c.startLocalTaskWithID(
			shareTaskID,
			colabOneFashionModelGenCapability,
			engine,
			"AI 模特生成 · "+providerLabel,
			fmt.Sprintf("正面定妆照 ×%d · %s · %dx%d", count, modelName, w, h),
		)
		if err != nil {
			return nil, err
		}
		callCtx, cancelCall := colabOneMergeCancelContext(ctx, taskCtx)
		defer cancelCall()
		finished := false
		defer func() {
			if !finished {
				c.finishLocalTask(task.ID, "failed", "正面定妆照生成中断", "")
			}
		}()
		startMsg := fmt.Sprintf("正在调用 %s（%s · %dx%d 高保真）生成 %d 张正面定妆照...", providerLabel, modelName, w, h, count)
		c.updateLocalTask(task.ID, 0.2, startMsg, startMsg, "info")
		c.log(fmt.Sprintf("正在通过官方 API（%s / %s · %dx%d）生成 %d 张 AI 模特定妆候选图（零 GPU 消耗）", pid, modelName, w, h, count), "AI 模特工坊", "info")
		imgs, err := c.aiProviderClient().GenerateOrEditImages(callCtx, prof, aiprovider.ColabOneImageGenRequest{
			Prompt:  fullPrompt,
			Width:   w,
			Height:  h,
			Count:   count,
			Quality: "high",
		})
		if err != nil {
			if errors.Is(err, context.Canceled) || callCtx.Err() != nil {
				c.finishLocalTask(task.ID, "cancelled", "正面定妆照生成已取消", "")
				finished = true
				return nil, errors.New("正面定妆照生成已取消")
			}
			if resolved.UsingHostKey {
				err = sanitizeShareHostProviderError(err, prof)
			}
			c.finishLocalTask(task.ID, "failed", "正面定妆照生成失败", err.Error())
			finished = true
			return nil, err
		}
		if err := callCtx.Err(); err != nil {
			c.finishLocalTask(task.ID, "cancelled", "正面定妆照生成已取消", "")
			finished = true
			return nil, errors.New("正面定妆照生成已取消")
		}
		c.updateLocalTask(task.ID, 0.9, fmt.Sprintf("正在解码并校验 %d 张正面定妆候选图...", len(imgs)), "", "info")
		candidates := make([]map[string]any, 0, len(imgs))
		for i, img := range imgs {
			b64 := base64.StdEncoding.EncodeToString(img.Data)
			candidates = append(candidates, map[string]any{
				"id":             newRandomHex32ID()[:12],
				"role":           "front",
				"filename":       fmt.Sprintf("model_hero_%d.%s", i+1, img.Ext),
				"mime":           img.MIME,
				"data_url":       "data:" + img.MIME + ";base64," + b64,
				"revised_prompt": img.Revised,
			})
		}
		doneMsg := fmt.Sprintf("已通过 %s 生成 %d 张高清正面定妆照", modelName, len(candidates))
		if !c.finishLocalTaskWithContext(callCtx, task.ID, "completed", doneMsg, "") {
			c.finishLocalTask(task.ID, "cancelled", "正面定妆照生成已取消", "")
			finished = true
			return nil, errors.New("正面定妆照生成已取消")
		}
		finished = true
		c.log(fmt.Sprintf("官方 API 已生成 %d 张 AI 模特候选定妆照", len(candidates)), "AI 模特工坊", "info")
		return map[string]any{
			"ok":              true,
			"task_id":         task.ID,
			"engine":          engine,
			"model":           modelName,
			"prompt_expanded": fullPrompt,
			"prompt_en":       fullPrompt,
			"candidates":      candidates,
		}, nil
	}

	// Open-source Colab ComfyUI dual-engine track (Qwen-Image-2.1 default | FLUX.2 [dev] optional)
	if engine != "colab_qwen21" && engine != "colab_flux2" {
		return nil, fmt.Errorf("不支持的模特生成引擎：%s", engine)
	}
	taskID, endpoint, err := c.shareFashionModelTaskTarget(shareID, payload)
	if err != nil {
		return nil, err
	}
	if err := c.ensureColabModelGenReadyForEndpoint(endpoint); err != nil {
		return nil, err
	}
	steps := 32
	if engine == "colab_flux2" {
		steps = 28
	}
	reqBody := map[string]any{
		"step":           "hero",
		"engine":         engine,
		"precision_mode": "auto",
		"steps":          steps,
		"prompt":         fullPrompt,
		"aspect_preset":  aspect,
		"width":          w,
		"height":         h,
		"count":          count,
		"audience":       audience,
	}
	if err := c.hydrateVaultHFToken(reqBody); err != nil {
		return nil, err
	}
	if taskID != "" {
		reqBody["task_id"] = taskID
	}
	c.log(fmt.Sprintf("正在通过 Colab 开源引擎（%s · %dx%d · %d步）生成 %d 张 AI 模特定妆候选图", engine, w, h, steps, count), "AI 模特工坊", "info")
	res, err := c.remote(ctx, "POST", "comfyui/fashion/model-generate", reqBody, endpoint, 30*time.Minute)
	if err != nil {
		if isMissingRemoteRoute404(err) {
			return nil, errors.New(colabOneFashionModelGenUpgradeHint)
		}
		return nil, err
	}
	return res, nil
}

func (c *ColabOneController) handleFashionModelGenerateViews(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	shareTaskID, err := colabOneFashionShareTaskID(shareID, payload)
	if err != nil {
		return nil, err
	}
	allowLoopback := !asBool(payload["_forbid_loopback"])
	engine := strings.ToLower(strings.TrimSpace(asString(payload["engine"])))
	if engine == "" {
		engine = "colab_qwen21"
	}
	heroBytes, heroFilename, heroMIME, err := c.resolveFashionImagePayloadForScope(shareID, map[string]any{
		"data_url": payload["hero_data_url"],
		"data":     payload["hero_data"],
		"model_id": payload["hero_model_id"],
		"role":     payload["hero_role"],
		"filename": payload["hero_filename"],
	})
	if err != nil {
		return nil, fmt.Errorf("请先选定一张正面定妆照：%w", err)
	}

	var roles []string
	seenRoles := map[string]bool{}
	for _, item := range asAnySlice(payload["views"]) {
		r := strings.ToLower(asTrimmedString(item))
		if !validFashionRoles[r] {
			return nil, fmt.Errorf("不支持的模特视角：%s", r)
		}
		if !seenRoles[r] {
			roles = append(roles, r)
			seenRoles[r] = true
		}
	}
	if len(roles) == 0 {
		roles = []string{"side", "back", "closeup"}
	}
	if len(roles) > 6 {
		return nil, errors.New("一次最多生成 6 个模特视角")
	}

	basePrompt := asTrimmedString(payload["prompt_expanded"])
	if basePrompt == "" {
		basePrompt = asTrimmedString(payload["prompt_en"])
	}
	if basePrompt == "" {
		basePrompt = asTrimmedString(payload["prompt_zh"])
	}
	viewPromptsMap := asMap(payload["view_prompts"])
	aspect := asTrimmedString(payload["aspect_preset"])
	w, h := fashionDimensionsForEngine(engine, aspect)
	closeupW, closeupH := fashionCloseupDimensionsForEngine(engine)
	if utf8.RuneCountInString(basePrompt) > 8000 {
		return nil, errors.New("模特提示词不能超过 8000 字符")
	}
	viewPromptStrings := make(map[string]string, len(roles))
	for _, role := range roles {
		prompt := buildFashionMultiViewPrompt(role, basePrompt, asTrimmedString(viewPromptsMap[role]))
		if utf8.RuneCountInString(prompt) > 8000 {
			return nil, errors.New("视角提示词过长，请缩短到 8000 字符以内（含生成约束）")
		}
		viewPromptStrings[role] = prompt
	}

	// Official Third-Party API track
	if engine == "api_volcengine" || engine == "api_openai" {
		pid := aiprovider.ColabOneProviderVolcengine
		if engine == "api_openai" {
			pid = aiprovider.ColabOneProviderOpenAI
		}
		allowHostKeys := parseColabOneAllowHostAPIKeys(shareID, payload)
		resolved := c.resolveAIProviderForScope(shareID, pid, allowHostKeys)
		prof := resolved.Profile
		if !allowLoopback && !resolved.UsingHostKey {
			if _, urlErr := aiprovider.ValidateColabOneProviderBaseURLWithOptions(prof.BaseURL, false); urlErr != nil {
				return nil, urlErr
			}
		}
		modelName := strings.TrimSpace(prof.ImageModel)
		if modelName == "" {
			modelName = aiprovider.DefaultColabOneAIProviderProfile(pid).ImageModel
		}
		providerLabel := fashionTryonProviderLabel(pid)
		task, taskCtx, err := c.startLocalTaskWithID(
			shareTaskID,
			colabOneFashionModelGenCapability,
			engine,
			"AI 模特多视角生成 · "+providerLabel,
			fmt.Sprintf("多视角 ×%d · %s · %dx%d", len(roles), modelName, w, h),
		)
		if err != nil {
			return nil, err
		}
		callCtx, cancelCall := colabOneMergeCancelContext(ctx, taskCtx)
		defer cancelCall()
		finished := false
		defer func() {
			if !finished {
				c.finishLocalTask(task.ID, "failed", "多视角生成中断", "")
			}
		}()
		c.log(fmt.Sprintf("正在通过官方 API（%s / %s）锚定生成 %d 个多视角定妆照", pid, modelName, len(roles)), "AI 模特工坊", "info")

		results := make([]map[string]any, 0, len(roles))
		for idx, role := range roles {
			if callCtx.Err() != nil {
				c.finishLocalTask(task.ID, "cancelled", "多视角生成已取消", "")
				finished = true
				return nil, errors.New("多视角生成已取消")
			}
			if resolved.UsingHostKey && !c.isShareHostAPIKeyStillAuthorized(shareID) {
				const deniedMsg = "管理员已关闭分享工作流使用管理员 API 密钥的权限"
				c.finishLocalTask(task.ID, "failed", "多视角生成已中止", deniedMsg)
				finished = true
				return nil, errors.New(deniedMsg)
			}
			roleLabel := fashionViewRoleLabelZh(role)
			stepProgress := 0.1 + 0.85*(float64(idx)/float64(len(roles)))
			stepMsg := fmt.Sprintf("正在调用 %s 锚定生成第 %d/%d 视角：%s...", modelName, idx+1, len(roles), roleLabel)
			c.updateLocalTask(task.ID, stepProgress, stepMsg, stepMsg, "info")

			vp := viewPromptStrings[role]
			vw, vh := w, h
			if role == "closeup" {
				vw, vh = closeupW, closeupH
			}
			imgs, err := c.aiProviderClient().GenerateOrEditImages(callCtx, prof, aiprovider.ColabOneImageGenRequest{
				Prompt:  vp,
				Width:   vw,
				Height:  vh,
				Count:   1,
				Quality: "high",
				References: []aiprovider.ColabOneReferenceImage{
					{
						Filename: heroFilename,
						MIME:     heroMIME,
						Data:     heroBytes,
						Role:     "front",
					},
				},
			})
			if err != nil {
				if errors.Is(err, context.Canceled) || callCtx.Err() != nil {
					c.finishLocalTask(task.ID, "cancelled", "多视角生成已取消", "")
					finished = true
					return nil, errors.New("多视角生成已取消")
				}
				if resolved.UsingHostKey {
					err = sanitizeShareHostProviderError(err, prof)
				}
				c.finishLocalTask(task.ID, "failed", fmt.Sprintf("生成「%s」视角失败", roleLabel), err.Error())
				finished = true
				return nil, fmt.Errorf("生成「%s」视角失败：%w", roleLabel, err)
			}
			if callCtx.Err() != nil {
				c.finishLocalTask(task.ID, "cancelled", "多视角生成已取消", "")
				finished = true
				return nil, errors.New("多视角生成已取消")
			}
			if len(imgs) == 0 {
				emptyErr := fmt.Errorf("图像服务未返回「%s」视角结果", roleLabel)
				c.finishLocalTask(task.ID, "failed", fmt.Sprintf("生成「%s」视角失败", roleLabel), emptyErr.Error())
				finished = true
				return nil, emptyErr
			}
			img := imgs[0]
			b64 := base64.StdEncoding.EncodeToString(img.Data)
			results = append(results, map[string]any{
				"id":       newRandomHex32ID()[:12],
				"role":     role,
				"filename": fmt.Sprintf("model_%s.%s", role, img.Ext),
				"mime":     img.MIME,
				"data_url": "data:" + img.MIME + ";base64," + b64,
			})
			c.updateLocalTask(
				task.ID,
				0.1+0.85*(float64(idx+1)/float64(len(roles))),
				fmt.Sprintf("已完成视角 %d/%d：%s", idx+1, len(roles), roleLabel),
				fmt.Sprintf("已完成视角：%s（%d/%d）", roleLabel, idx+1, len(roles)),
				"info",
			)
		}
		if !c.finishLocalTaskWithContext(callCtx, task.ID, "completed", fmt.Sprintf("已完成 %d 个多视角定妆照生成", len(results)), "") {
			c.finishLocalTask(task.ID, "cancelled", "多视角生成已取消", "")
			finished = true
			return nil, errors.New("多视角生成已取消")
		}
		finished = true
		c.log(fmt.Sprintf("已完成 %d 个多视角定妆照生成", len(results)), "AI 模特工坊", "info")
		return map[string]any{
			"ok":      true,
			"task_id": task.ID,
			"engine":  engine,
			"model":   modelName,
			"views":   results,
		}, nil
	}

	// Open-source Colab ComfyUI dual-engine track
	if engine != "colab_qwen21" && engine != "colab_flux2" {
		return nil, fmt.Errorf("不支持的模特生成引擎：%s", engine)
	}
	taskID, endpoint, err := c.shareFashionModelTaskTarget(shareID, payload)
	if err != nil {
		return nil, err
	}
	if err := c.ensureColabModelGenReadyForEndpoint(endpoint); err != nil {
		return nil, err
	}
	steps := 32
	if engine == "colab_flux2" {
		steps = 28
	}
	reqBody := map[string]any{
		"step":           "views",
		"engine":         engine,
		"precision_mode": "auto",
		"steps":          steps,
		"hero_data_url":  "data:" + heroMIME + ";base64," + base64.StdEncoding.EncodeToString(heroBytes),
		"hero_filename":  heroFilename,
		"views":          roles,
		"view_prompts":   viewPromptStrings,
		"prompt":         basePrompt,
		"aspect_preset":  aspect,
		"width":          w,
		"height":         h,
	}
	if err := c.hydrateVaultHFToken(reqBody); err != nil {
		return nil, err
	}
	if taskID != "" {
		reqBody["task_id"] = taskID
	}
	c.log(fmt.Sprintf("正在通过 Colab 开源引擎（%s · %dx%d · %d步）锚定生成 %d 个多视角定妆照", engine, w, h, steps, len(roles)), "AI 模特工坊", "info")
	res, err := c.remote(ctx, "POST", "comfyui/fashion/model-generate", reqBody, endpoint, 30*time.Minute)
	if err != nil {
		if isMissingRemoteRoute404(err) {
			return nil, errors.New(colabOneFashionModelGenUpgradeHint)
		}
		return nil, err
	}
	return res, nil
}

func colabOneFashionShareTaskID(shareID string, payload map[string]any) (string, error) {
	if shareID == "" {
		return "", nil
	}
	taskID := asString(payload["_share_task_id"])
	decoded, err := hex.DecodeString(taskID)
	if err != nil || len(decoded) != 16 || hex.EncodeToString(decoded) != taskID {
		return "", errors.New("分享模特生成任务编号无效")
	}
	return taskID, nil
}

// Bind guest generation to the pre-registered task and runtime. Requiring an
// explicit capability prevents older runtimes from silently ignoring task_id.
func (c *ColabOneController) shareFashionModelTaskTarget(shareID string, payload map[string]any) (string, string, error) {
	taskID, err := colabOneFashionShareTaskID(shareID, payload)
	if err != nil || shareID == "" {
		return "", asTrimmedString(payload["_share_endpoint"]), err
	}
	endpoint := asTrimmedString(payload["_share_runtime_id"])
	if endpoint == "" {
		endpoint = asTrimmedString(payload["_share_endpoint"])
	}
	if endpoint == "" {
		return "", "", errors.New("分享使用的算力实例已切换或暂未就绪，请刷新后重试")
	}
	if _, exists := c.vaultSessions()[endpoint]; !exists {
		return "", "", errors.New("分享使用的算力实例已切换或暂未就绪，请刷新后重试")
	}
	c.mu.Lock()
	rt := c.runtimeForEndpointLocked(endpoint)
	ready := asString(rt["state"]) == "ready"
	supported := runtimeSupportsCapability(rt, colabOneFashionModelTaskCapability)
	c.mu.Unlock()
	if !ready {
		return "", "", errors.New("分享使用的算力实例已切换或暂未就绪，请刷新后重试")
	}
	if !supported {
		return "", "", errors.New("当前远端服务暂不支持分享模特任务管理，请联系分享者升级算力服务后再试")
	}
	return taskID, endpoint, nil
}

func (c *ColabOneController) ensureColabModelGenReady() error {
	return c.ensureColabModelGenReadyForEndpoint("")
}

func (c *ColabOneController) ensureColabModelGenReadyForEndpoint(endpoint string) error {
	sessions := c.vaultSessions()
	ep := strings.TrimSpace(endpoint)
	if len(sessions) == 0 || (ep == "" && c.activeEndpointFrom(sessions) == "") {
		return errors.New("当前尚未启动远端 Colab GPU 实例。你也可以在顶部切换为「火山 Seedream」或「OpenAI」官方 API 直接零显卡生成")
	}
	if ep != "" {
		if _, exists := sessions[ep]; !exists {
			return errors.New("目标实例已释放")
		}
	}
	c.mu.Lock()
	rt := deepCopyMap(c.runtimeForEndpointLocked(ep))
	c.mu.Unlock()
	if asString(rt["state"]) != "ready" {
		return errors.New("远端 Colab GPU 尚未就绪，请等待启动完成或切换为第三方官方 API 直接生成")
	}
	if c.runtimeExplicitlyLacksCapability(ep, colabOneFashionModelGenCapability) {
		return errors.New(colabOneFashionModelGenUpgradeHint)
	}
	return nil
}
