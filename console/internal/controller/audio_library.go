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
)

const (
	colabOneAudioLibraryDirName       = "audio-library"
	colabOneShareAudioLibraryDirName  = "share-audio-library"
	colabOneAudioLibraryIndexName     = "index.json"
	colabOneAudioLibraryDriveFolder   = "audio-library"
	colabOneAudioLibraryMaxCount      = 300
	colabOneShareAudioLibraryMaxCount = 40
	colabOneAudioLibraryMaxFileBytes  = 64 * 1024 * 1024
)

var (
	reAudioAssetID         = regexp.MustCompile(`^[a-z0-9_-]{4,64}$`)
	validAudioCategories   = map[string]bool{
		"voice_clone": true,
		"bgm":         true,
		"sfx":         true,
		"instrument":  true,
		"dialogue":    true,
	}
	validAudioGenders = map[string]bool{
		"male":    true,
		"female":  true,
		"mixed":   true,
		"unknown": true,
	}
	validAudioLanguages = map[string]bool{
		"zh":    true,
		"ja":    true,
		"en":    true,
		"ko":    true,
		"other": true,
	}
	validAudioLibraryExts = map[string]string{
		".wav":  "audio/wav",
		".mp3":  "audio/mpeg",
		".flac": "audio/flac",
		".ogg":  "audio/ogg",
		".m4a":  "audio/mp4",
	}
)

// ColabOneAudioAssetRecord represents one reusable cross-workflow audio asset.
type ColabOneAudioAssetRecord struct {
	ID               string   `json:"id"`
	Name             string   `json:"name"`
	Category         string   `json:"category"`
	Tags             []string `json:"tags,omitempty"`
	Language         string   `json:"language,omitempty"`
	Gender           string   `json:"gender,omitempty"`
	Emotion          string   `json:"emotion,omitempty"`
	RefText          string   `json:"ref_text,omitempty"`
	Notes            string   `json:"notes,omitempty"`
	DurationSec      float64  `json:"duration_sec,omitempty"`
	SampleRate       int      `json:"sample_rate,omitempty"`
	Channels         int      `json:"channels,omitempty"`
	SnrDB            float64  `json:"snr_db,omitempty"`
	F0MedianHz       float64  `json:"f0_median_hz,omitempty"`
	IsGoldenClip     bool     `json:"is_golden_clip,omitempty"`
	SourceWorkflowID string   `json:"source_workflow_id,omitempty"`
	SourceTaskID     string   `json:"source_task_id,omitempty"`
	SourceLabel      string   `json:"source_label,omitempty"`
	Filename         string   `json:"filename"`
	MIME             string   `json:"mime"`
	Size             int64    `json:"size"`
	SHA256           string   `json:"sha256"`
	CreatedAt        float64  `json:"created_at"`
	UpdatedAt        float64  `json:"updated_at"`
	DriveSynced      bool     `json:"drive_synced,omitempty"`
	DriveFolderID    string   `json:"drive_folder_id,omitempty"`
	DriveFileID      string   `json:"drive_file_id,omitempty"`
	DriveAccountKey  string   `json:"drive_account_key,omitempty"`
}

type colabOneAudioLibraryIndex struct {
	Version int                                  `json:"version"`
	Items   map[string]*ColabOneAudioAssetRecord `json:"items"`
	Deleted map[string]float64                   `json:"deleted,omitempty"`
}

func cloneAudioAssetRecord(rec *ColabOneAudioAssetRecord) *ColabOneAudioAssetRecord {
	if rec == nil {
		return nil
	}
	cp := *rec
	if len(rec.Tags) > 0 {
		cp.Tags = append([]string(nil), rec.Tags...)
	}
	return &cp
}

func (r *ColabOneAudioAssetRecord) toMap() map[string]any {
	if r == nil {
		return nil
	}
	tags := r.Tags
	if tags == nil {
		tags = []string{}
	}
	return map[string]any{
		"id":                 r.ID,
		"name":               r.Name,
		"category":           r.Category,
		"tags":               tags,
		"language":           r.Language,
		"gender":             r.Gender,
		"emotion":            r.Emotion,
		"ref_text":           r.RefText,
		"notes":              r.Notes,
		"duration_sec":       r.DurationSec,
		"sample_rate":        r.SampleRate,
		"channels":           r.Channels,
		"snr_db":             r.SnrDB,
		"f0_median_hz":       r.F0MedianHz,
		"is_golden_clip":     r.IsGoldenClip,
		"source_workflow_id": r.SourceWorkflowID,
		"source_task_id":     r.SourceTaskID,
		"source_label":       r.SourceLabel,
		"filename":           r.Filename,
		"mime":               r.MIME,
		"size":               r.Size,
		"sha256":             r.SHA256,
		"created_at":         r.CreatedAt,
		"updated_at":         r.UpdatedAt,
		"drive_synced":       r.DriveSynced,
		"drive_folder_id":    r.DriveFolderID,
		"drive_file_id":      r.DriveFileID,
	}
}

func (c *ColabOneController) audioLibraryDirForScope(shareID string) string {
	if strings.TrimSpace(c.directory) == "" {
		return ""
	}
	if shareID == "" {
		return filepath.Join(c.directory, colabOneAudioLibraryDirName)
	}
	if !reColabOneShareScopeID.MatchString(shareID) {
		return ""
	}
	return filepath.Join(c.directory, colabOneShareAudioLibraryDirName, shareID)
}

func (c *ColabOneController) audioLibraryIndexPathForScope(shareID string) string {
	dir := c.audioLibraryDirForScope(shareID)
	if dir == "" {
		return ""
	}
	return filepath.Join(dir, colabOneAudioLibraryIndexName)
}

func audioLibraryMaxCountForScope(shareID string) int {
	if shareID != "" {
		return colabOneShareAudioLibraryMaxCount
	}
	return colabOneAudioLibraryMaxCount
}

func validAudioAssetFilename(name string) bool {
	trimmed := strings.TrimSpace(name)
	if trimmed == "" || len(trimmed) > 160 || trimmed == "." || trimmed == ".." {
		return false
	}
	if strings.ContainsAny(trimmed, `/\:`+"\x00") || strings.Contains(trimmed, "..") || strings.HasPrefix(trimmed, ".") {
		return false
	}
	ext := strings.ToLower(filepath.Ext(trimmed))
	_, ok := validAudioLibraryExts[ext]
	return ok
}

func normalizeAudioCategory(raw string) string {
	s := strings.ToLower(strings.TrimSpace(raw))
	if validAudioCategories[s] {
		return s
	}
	return "voice_clone"
}

func normalizeAudioGender(raw string) string {
	s := strings.ToLower(strings.TrimSpace(raw))
	if validAudioGenders[s] {
		return s
	}
	return "unknown"
}

func normalizeAudioLanguage(raw string) string {
	s := strings.ToLower(strings.TrimSpace(raw))
	if validAudioLanguages[s] {
		return s
	}
	return "zh"
}

func sanitizeAudioTags(raw any) []string {
	var parts []string
	switch v := raw.(type) {
	case []any:
		for _, item := range v {
			if s := strings.TrimSpace(asString(item)); s != "" {
				parts = append(parts, s)
			}
		}
	case []string:
		for _, item := range v {
			if s := strings.TrimSpace(item); s != "" {
				parts = append(parts, s)
			}
		}
	case string:
		for _, item := range strings.FieldsFunc(v, func(r rune) bool {
			return r == ',' || r == '，' || r == ';'
		}) {
			if s := strings.TrimSpace(item); s != "" {
				parts = append(parts, s)
			}
		}
	}
	out := make([]string, 0, len(parts))
	seen := map[string]bool{}
	for _, p := range parts {
		if utf8.RuneCountInString(p) > 32 {
			p = string([]rune(p)[:32])
		}
		key := strings.ToLower(p)
		if !seen[key] && len(out) < 12 {
			seen[key] = true
			out = append(out, p)
		}
	}
	return out
}

func extAndMIMEFromAudioInput(filename, mimeHint string) (string, string, error) {
	ext := strings.ToLower(filepath.Ext(strings.TrimSpace(filename)))
	if mime, ok := validAudioLibraryExts[ext]; ok {
		return ext, mime, nil
	}
	ml := strings.ToLower(strings.TrimSpace(mimeHint))
	switch {
	case strings.Contains(ml, "wav"):
		return ".wav", "audio/wav", nil
	case strings.Contains(ml, "flac"):
		return ".flac", "audio/flac", nil
	case strings.Contains(ml, "mpeg"), strings.Contains(ml, "mp3"):
		return ".mp3", "audio/mpeg", nil
	case strings.Contains(ml, "ogg"):
		return ".ogg", "audio/ogg", nil
	case strings.Contains(ml, "mp4"), strings.Contains(ml, "m4a"):
		return ".m4a", "audio/mp4", nil
	}
	return "", "", errors.New("不支持的音频格式，仅支持 WAV / FLAC / MP3 / OGG / M4A")
}

func decodeAudioBase64Payload(raw string, filenameHint string) ([]byte, string, string, error) {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return nil, "", "", errors.New("音频数据为空")
	}
	mimeHint := ""
	b64Part := trimmed
	if strings.HasPrefix(trimmed, "data:") {
		idx := strings.Index(trimmed, ",")
		if idx < 0 {
			return nil, "", "", errors.New("音频 DataURL 格式无效")
		}
		header := trimmed[5:idx]
		if semi := strings.Index(header, ";"); semi >= 0 {
			mimeHint = header[:semi]
		} else {
			mimeHint = header
		}
		b64Part = trimmed[idx+1:]
	}
	if len(b64Part) > ((colabOneAudioLibraryMaxFileBytes+2)/3)*4+64 {
		return nil, "", "", errors.New("单个音频素材体积不能超过 64 MiB")
	}
	data, err := base64.StdEncoding.DecodeString(b64Part)
	if err != nil {
		return nil, "", "", errors.New("音频 Base64 编码不合法")
	}
	if len(data) == 0 || len(data) > colabOneAudioLibraryMaxFileBytes {
		return nil, "", "", errors.New("音频素材大小超出允许范围（1 B 至 64 MiB）")
	}
	ext, mimeType, err := extAndMIMEFromAudioInput(filenameHint, mimeHint)
	if err != nil {
		return nil, "", "", err
	}
	return data, ext, mimeType, nil
}

func (c *ColabOneController) safeAudioAssetDirForScope(shareID, assetID string) (string, error) {
	cleanID := strings.ToLower(strings.TrimSpace(assetID))
	if !reAudioAssetID.MatchString(cleanID) {
		return "", errors.New("声音素材编号不合法")
	}
	root := c.audioLibraryDirForScope(shareID)
	if root == "" {
		return "", errors.New("本地配置目录未初始化")
	}
	if !isSafeCacheDir(c.directory) || !isSafeCacheDir(root) {
		return "", errors.New("声音素材库目录状态异常")
	}
	target := filepath.Join(root, cleanID)
	if !isSafeCacheDir(target) {
		return "", errors.New("声音素材子目录不安全")
	}
	return target, nil
}

func validateAudioAssetRecordMeta(rec *ColabOneAudioAssetRecord) error {
	if rec == nil {
		return errors.New("声音素材数据为空")
	}
	rec.Name = strings.TrimSpace(rec.Name)
	if rec.Name == "" {
		return errors.New("声音素材名称不能为空")
	}
	if utf8.RuneCountInString(rec.Name) > 80 {
		rec.Name = string([]rune(rec.Name)[:80])
	}
	rec.Category = normalizeAudioCategory(rec.Category)
	rec.Gender = normalizeAudioGender(rec.Gender)
	rec.Language = normalizeAudioLanguage(rec.Language)
	rec.Emotion = strings.TrimSpace(rec.Emotion)
	if utf8.RuneCountInString(rec.Emotion) > 32 {
		rec.Emotion = string([]rune(rec.Emotion)[:32])
	}
	if utf8.RuneCountInString(rec.RefText) > 1200 {
		return errors.New("参考台词文本不能超过 1200 字")
	}
	if utf8.RuneCountInString(rec.Notes) > 800 {
		return errors.New("备注不能超过 800 字")
	}
	if !validAudioAssetFilename(rec.Filename) {
		return errors.New("音频文件名不合法")
	}
	return nil
}

func (c *ColabOneController) loadAudioLibraryIndexFromDisk(shareID string) *colabOneAudioLibraryIndex {
	idx := &colabOneAudioLibraryIndex{
		Version: 1,
		Items:   make(map[string]*ColabOneAudioAssetRecord),
		Deleted: make(map[string]float64),
	}
	path := c.audioLibraryIndexPathForScope(shareID)
	if path == "" {
		return idx
	}
	raw, _, err := readRegularFileBounded(path, 16*1024*1024)
	if err != nil || len(raw) == 0 {
		return idx
	}
	var parsed colabOneAudioLibraryIndex
	if json.Unmarshal(raw, &parsed) != nil || parsed.Items == nil {
		return idx
	}
	for id, delAt := range parsed.Deleted {
		if reAudioAssetID.MatchString(id) && delAt > 0 {
			idx.Deleted[id] = delAt
		}
	}
	root := c.audioLibraryDirForScope(shareID)
	maxCount := audioLibraryMaxCountForScope(shareID)
	for id, rec := range parsed.Items {
		cleanID := strings.ToLower(strings.TrimSpace(id))
		if idx.Deleted[cleanID] > 0 || !reAudioAssetID.MatchString(cleanID) || rec == nil || len(idx.Items) >= maxCount {
			continue
		}
		if _, err := c.safeAudioAssetDirForScope(shareID, cleanID); err != nil || validateAudioAssetRecordMeta(rec) != nil {
			continue
		}
		fpath := filepath.Join(root, cleanID, rec.Filename)
		if info, err := os.Lstat(fpath); err != nil || !info.Mode().IsRegular() || info.Size() <= 0 {
			continue
		}
		rec.ID = cleanID
		idx.Items[cleanID] = rec
	}
	return idx
}

func (c *ColabOneController) ensureAudioLibraryIndexForScopeLocked(shareID string) *colabOneAudioLibraryIndex {
	if shareID == "" {
		if c.audioLibraryIndex == nil {
			c.audioLibraryIndex = c.loadAudioLibraryIndexFromDisk("")
		}
		return c.audioLibraryIndex
	}
	if c.shareAudioLibrary == nil {
		c.shareAudioLibrary = make(map[string]*colabOneAudioLibraryIndex)
	}
	if c.shareAudioLibrary[shareID] == nil {
		c.shareAudioLibrary[shareID] = c.loadAudioLibraryIndexFromDisk(shareID)
	}
	return c.shareAudioLibrary[shareID]
}

func (c *ColabOneController) persistAudioLibraryIndexForScopeLocked(shareID string, idx *colabOneAudioLibraryIndex) error {
	path := c.audioLibraryIndexPathForScope(shareID)
	if path == "" {
		return errors.New("声音素材库目录未初始化")
	}
	raw, err := json.MarshalIndent(idx, "", "  ")
	if err != nil {
		return err
	}
	return atomicWriteBytes(path, raw, 0o600)
}

func (c *ColabOneController) lockAudioLibraryMutation(ctx context.Context) (func(), error) {
	c.audioLibraryMu.Lock()
	if c.audioLibraryOpSem == nil {
		c.audioLibraryOpSem = make(chan struct{}, 1)
	}
	sem := c.audioLibraryOpSem
	c.audioLibraryMu.Unlock()
	select {
	case sem <- struct{}{}:
		return func() { <-sem }, nil
	case <-ctx.Done():
		return nil, ctx.Err()
	}
}

func (c *ColabOneController) cleanupShareAudioLibrary(shareID string) error {
	cleanID := strings.TrimSpace(shareID)
	if cleanID == "" || !reColabOneShareScopeID.MatchString(cleanID) {
		return nil
	}
	c.audioLibraryMu.Lock()
	if c.shareAudioLibrary != nil {
		delete(c.shareAudioLibrary, cleanID)
	}
	c.audioLibraryMu.Unlock()
	dir := c.audioLibraryDirForScope(cleanID)
	if dir == "" || !isSafeCacheDir(dir) {
		return nil
	}
	return os.RemoveAll(dir)
}

func (c *ColabOneController) commitAudioAssetForScope(
	ctx context.Context,
	shareID string,
	rec *ColabOneAudioAssetRecord,
	audioBytes []byte,
) error {
	if err := validateAudioAssetRecordMeta(rec); err != nil {
		return err
	}
	itemDir, err := c.safeAudioAssetDirForScope(shareID, rec.ID)
	if err != nil {
		return err
	}

	c.audioLibraryMu.Lock()
	idx := c.ensureAudioLibraryIndexForScopeLocked(shareID)
	existing := cloneAudioAssetRecord(idx.Items[rec.ID])
	count := len(idx.Items)
	c.audioLibraryMu.Unlock()

	if existing == nil && count >= audioLibraryMaxCountForScope(shareID) {
		return fmt.Errorf("声音素材数量已达上限（%d 条），请先清理旧素材", audioLibraryMaxCountForScope(shareID))
	}

	if err := os.MkdirAll(itemDir, 0o700); err != nil {
		return err
	}
	dst := filepath.Join(itemDir, rec.Filename)
	wroteNewFile := false
	if audioBytes != nil {
		if err := atomicWriteBytes(dst, audioBytes, 0o600); err != nil {
			return err
		}
		wroteNewFile = true
	}
	if err := ctx.Err(); err != nil {
		if wroteNewFile && existing == nil {
			_ = os.RemoveAll(itemDir)
		}
		return err
	}
	c.audioLibraryMu.Lock()
	idx = c.ensureAudioLibraryIndexForScopeLocked(shareID)
	prev := cloneAudioAssetRecord(idx.Items[rec.ID])
	if prev == nil && len(idx.Items) >= audioLibraryMaxCountForScope(shareID) {
		c.audioLibraryMu.Unlock()
		if wroteNewFile {
			_ = os.RemoveAll(itemDir)
		}
		return fmt.Errorf("声音素材数量已达上限（%d 条），请先清理旧素材", audioLibraryMaxCountForScope(shareID))
	}
	delete(idx.Deleted, rec.ID)
	idx.Items[rec.ID] = cloneAudioAssetRecord(rec)
	err = c.persistAudioLibraryIndexForScopeLocked(shareID, idx)
	c.audioLibraryMu.Unlock()
	if err != nil {
		return err
	}
	if wroteNewFile && prev != nil && prev.Filename != "" && prev.Filename != rec.Filename && validAudioAssetFilename(prev.Filename) {
		_ = os.Remove(filepath.Join(itemDir, prev.Filename))
	}
	return nil
}

func (c *ColabOneController) readAudioAssetBytesForScope(shareID, assetID string) ([]byte, *ColabOneAudioAssetRecord, error) {
	itemDir, err := c.safeAudioAssetDirForScope(shareID, assetID)
	if err != nil {
		return nil, nil, err
	}
	cleanID := strings.ToLower(strings.TrimSpace(assetID))
	c.audioLibraryMu.Lock()
	idx := c.ensureAudioLibraryIndexForScopeLocked(shareID)
	rec := cloneAudioAssetRecord(idx.Items[cleanID])
	c.audioLibraryMu.Unlock()
	if rec == nil {
		return nil, nil, errors.New("未找到指定的声音素材")
	}
	fpath := filepath.Join(itemDir, rec.Filename)
	data, _, err := readRegularFileBounded(fpath, colabOneAudioLibraryMaxFileBytes)
	if err != nil {
		return nil, nil, fmt.Errorf("读取声音素材文件失败：%w", err)
	}
	return data, rec, nil
}

// ---- RPC Handlers ----

func (c *ColabOneController) handleAudioLibraryList(payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	catFilter := strings.ToLower(strings.TrimSpace(asString(payload["category"])))
	genderFilter := strings.ToLower(strings.TrimSpace(asString(payload["gender"])))
	langFilter := strings.ToLower(strings.TrimSpace(asString(payload["language"])))
	query := strings.ToLower(strings.TrimSpace(asString(payload["query"])))

	c.audioLibraryMu.Lock()
	idx := c.ensureAudioLibraryIndexForScopeLocked(shareID)
	list := make([]*ColabOneAudioAssetRecord, 0, len(idx.Items))
	for _, rec := range idx.Items {
		list = append(list, cloneAudioAssetRecord(rec))
	}
	c.audioLibraryMu.Unlock()

	sort.Slice(list, func(i, j int) bool {
		if list[i].UpdatedAt != list[j].UpdatedAt {
			return list[i].UpdatedAt > list[j].UpdatedAt
		}
		return list[i].ID < list[j].ID
	})

	items := make([]map[string]any, 0, len(list))
	counts := map[string]int{
		"all":         0,
		"voice_clone": 0,
		"bgm":         0,
		"sfx":         0,
		"instrument":  0,
		"dialogue":    0,
	}
	for _, rec := range list {
		counts["all"]++
		counts[rec.Category]++
		if catFilter != "" && catFilter != "all" && rec.Category != catFilter {
			continue
		}
		if genderFilter != "" && genderFilter != "all" && rec.Gender != genderFilter {
			continue
		}
		if langFilter != "" && langFilter != "all" && rec.Language != langFilter {
			continue
		}
		if query != "" {
			hay := strings.ToLower(rec.Name + " " + rec.RefText + " " + rec.Notes + " " + rec.SourceLabel + " " + strings.Join(rec.Tags, " "))
			if !strings.Contains(hay, query) {
				continue
			}
		}
		items = append(items, rec.toMap())
	}

	canDriveSync := false
	if shareID == "" {
		canDirect, _ := c.driveDirectReadReady()
		canDriveSync = canDirect
	}
	return map[string]any{
		"ok":             true,
		"items":          items,
		"counts":         counts,
		"total":          counts["all"],
		"max_count":      audioLibraryMaxCountForScope(shareID),
		"can_drive_sync": canDriveSync,
	}, nil
}

func (c *ColabOneController) handleAudioLibrarySave(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	ctx, cancel := c.withRootContext(ctx)
	defer cancel()
	unlock, lockErr := c.lockAudioLibraryMutation(ctx)
	if lockErr != nil {
		return nil, lockErr
	}
	defer unlock()

	data, ext, mimeType, err := decodeAudioBase64Payload(asString(payload["data"]), asString(payload["filename"]))
	if err != nil {
		return nil, err
	}
	sum := sha256.Sum256(data)
	shaHex := hex.EncodeToString(sum[:])

	assetID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	if assetID == "" {
		assetID = "aud_" + newRandomHex32ID()[:12]
	}
	name := strings.TrimSpace(asString(payload["name"]))
	if name == "" {
		base := strings.TrimSuffix(filepath.Base(strings.TrimSpace(asString(payload["filename"]))), ext)
		name = strings.TrimSpace(base)
	}
	if name == "" {
		name = "声音素材 " + time.Now().Format("0102-1504")
	}
	now := nowUnixFloat()
	createdAt := now
	driveFolderID := ""
	driveAccountKey := ""
	c.audioLibraryMu.Lock()
	if prev := c.ensureAudioLibraryIndexForScopeLocked(shareID).Items[assetID]; prev != nil {
		if prev.CreatedAt > 0 {
			createdAt = prev.CreatedAt
		}
		driveFolderID = prev.DriveFolderID
		driveAccountKey = prev.DriveAccountKey
	}
	c.audioLibraryMu.Unlock()
	storedFilename := fmt.Sprintf("audio_%s%s", shaHex[:16], ext)

	rec := &ColabOneAudioAssetRecord{
		ID:               assetID,
		Name:             name,
		Category:         normalizeAudioCategory(asString(payload["category"])),
		Tags:             sanitizeAudioTags(payload["tags"]),
		Language:         normalizeAudioLanguage(asString(payload["language"])),
		Gender:           normalizeAudioGender(asString(payload["gender"])),
		Emotion:          strings.TrimSpace(asString(payload["emotion"])),
		RefText:          strings.TrimSpace(asString(payload["ref_text"])),
		Notes:            strings.TrimSpace(asString(payload["notes"])),
		DurationSec:      asFloatDefault(payload["duration_sec"], 0),
		SampleRate:       asIntDefault(payload["sample_rate"], 0),
		Channels:         asIntDefault(payload["channels"], 0),
		SnrDB:            asFloatDefault(payload["snr_db"], 0),
		F0MedianHz:       asFloatDefault(payload["f0_median_hz"], 0),
		IsGoldenClip:     asBool(payload["is_golden_clip"]),
		SourceWorkflowID: strings.TrimSpace(asString(payload["source_workflow_id"])),
		SourceTaskID:     strings.TrimSpace(asString(payload["source_task_id"])),
		SourceLabel:      strings.TrimSpace(asString(payload["source_label"])),
		Filename:         storedFilename,
		MIME:             mimeType,
		Size:             int64(len(data)),
		SHA256:           shaHex,
		CreatedAt:        createdAt,
		UpdatedAt:        now,
		DriveFolderID:    driveFolderID,
		DriveAccountKey:  driveAccountKey,
	}

	if err := c.commitAudioAssetForScope(ctx, shareID, rec, data); err != nil {
		return nil, err
	}
	c.log(fmt.Sprintf("已将音频「%s」（%s）保存至声音素材库", rec.Name, rec.Category), "声音素材库", "info")
	return map[string]any{"ok": true, "item": rec.toMap()}, nil
}

func (c *ColabOneController) handleAudioLibraryUpdate(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	ctx, cancel := c.withRootContext(ctx)
	defer cancel()
	unlock, lockErr := c.lockAudioLibraryMutation(ctx)
	if lockErr != nil {
		return nil, lockErr
	}
	defer unlock()

	assetID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	if _, err := c.safeAudioAssetDirForScope(shareID, assetID); err != nil {
		return nil, err
	}
	c.audioLibraryMu.Lock()
	idx := c.ensureAudioLibraryIndexForScopeLocked(shareID)
	existing := cloneAudioAssetRecord(idx.Items[assetID])
	c.audioLibraryMu.Unlock()
	if existing == nil {
		return nil, errors.New("未找到指定的声音素材")
	}

	if v, ok := payload["name"]; ok && strings.TrimSpace(asString(v)) != "" {
		existing.Name = strings.TrimSpace(asString(v))
	}
	if v, ok := payload["category"]; ok {
		existing.Category = normalizeAudioCategory(asString(v))
	}
	if v, ok := payload["tags"]; ok {
		existing.Tags = sanitizeAudioTags(v)
	}
	if v, ok := payload["language"]; ok {
		existing.Language = normalizeAudioLanguage(asString(v))
	}
	if v, ok := payload["gender"]; ok {
		existing.Gender = normalizeAudioGender(asString(v))
	}
	if v, ok := payload["emotion"]; ok {
		existing.Emotion = strings.TrimSpace(asString(v))
	}
	if v, ok := payload["ref_text"]; ok {
		existing.RefText = strings.TrimSpace(asString(v))
	}
	if v, ok := payload["notes"]; ok {
		existing.Notes = strings.TrimSpace(asString(v))
	}
	existing.UpdatedAt = nowUnixFloat()
	existing.DriveSynced = false

	if err := c.commitAudioAssetForScope(ctx, shareID, existing, nil); err != nil {
		return nil, err
	}
	return map[string]any{"ok": true, "item": existing.toMap()}, nil
}

func (c *ColabOneController) handleAudioLibraryDelete(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	ctx, cancel := c.withRootContext(ctx)
	defer cancel()
	unlock, lockErr := c.lockAudioLibraryMutation(ctx)
	if lockErr != nil {
		return nil, lockErr
	}
	defer unlock()

	assetID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	itemDir, err := c.safeAudioAssetDirForScope(shareID, assetID)
	if err != nil {
		return nil, err
	}
	c.audioLibraryMu.Lock()
	idx := c.ensureAudioLibraryIndexForScopeLocked(shareID)
	previous := cloneAudioAssetRecord(idx.Items[assetID])
	c.audioLibraryMu.Unlock()

	driveTrashed := false
	if shareID == "" && asBool(payload["delete_drive"]) && previous != nil && sanitizeDriveFileID(previous.DriveFolderID) != "" {
		if previous.DriveAccountKey != c.currentDriveAccountKey() {
			return nil, errors.New("请切换到同步该素材时使用的 Google 账户后再删除云端副本")
		}
		ok, err := c.trashDriveFileIDs(ctx, previous.DriveFolderID)
		if err != nil {
			return nil, err
		}
		if !ok {
			return nil, errors.New("请先完成 Google 云盘授权后再删除云端音频素材")
		}
		driveTrashed = true
	}

	c.audioLibraryMu.Lock()
	idx = c.ensureAudioLibraryIndexForScopeLocked(shareID)
	if previous != nil {
		delete(idx.Items, assetID)
		idx.Deleted[assetID] = nowUnixFloat()
		err = c.persistAudioLibraryIndexForScopeLocked(shareID, idx)
		if err == nil {
			err = os.RemoveAll(itemDir)
		}
	}
	c.audioLibraryMu.Unlock()
	if err != nil {
		return nil, err
	}
	if previous != nil {
		c.log(fmt.Sprintf("已从声音素材库移除「%s」", previous.Name), "声音素材库", "info")
	}
	return map[string]any{"ok": true, "id": assetID, "drive_trashed": driveTrashed}, nil
}

func (c *ColabOneController) handleAudioLibraryAsset(payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	assetID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	data, rec, err := c.readAudioAssetBytesForScope(shareID, assetID)
	if err != nil {
		return nil, err
	}
	b64 := base64.StdEncoding.EncodeToString(data)
	return map[string]any{
		"ok":       true,
		"item":     rec.toMap(),
		"id":       rec.ID,
		"filename": rec.Filename,
		"mime":     rec.MIME,
		"size":     len(data),
		"data":     b64,
		"data_url": "data:" + rec.MIME + ";base64," + b64,
	}, nil
}

func (c *ColabOneController) fetchOutputAudioBytes(ctx context.Context, outputID string) ([]byte, string, error) {
	cleanID := strings.ToLower(strings.TrimSpace(outputID))
	if !reHex32ID.MatchString(cleanID) {
		return nil, "", errors.New("输出编号无效")
	}
	const maxAudioChunks = 512

	// 1. Try local persisted output cache first (fast, works offline even after GPU release!)
	var buf []byte
	offset := 0
	filename := ""
	localHit := false
	for i := 0; i < maxAudioChunks; i++ {
		chunkRes, ok := c.readLocalAPIOutputAssetChunk(cleanID, offset)
		if !ok {
			if cached, found := c.readLocalOutputCacheChunk(cleanID, offset, nil, "runtime"); found {
				chunkRes = cached
				ok = true
			} else if cachedDrive, foundDrive := c.readLocalOutputCacheChunk(cleanID, offset, nil, "drive"); foundDrive {
				chunkRes = cachedDrive
				ok = true
			}
		}
		if !ok {
			break
		}
		localHit = true
		if filename == "" {
			filename = strings.TrimSpace(asString(chunkRes["filename"]))
		}
		b64 := asString(chunkRes["data"])
		if b64 == "" {
			break
		}
		part, err := base64.StdEncoding.DecodeString(b64)
		if err != nil {
			return nil, "", errors.New("读取本地缓存音频失败")
		}
		if len(part) == 0 {
			break
		}
		buf = append(buf, part...)
		if len(buf) > colabOneAudioLibraryMaxFileBytes {
			return nil, "", errors.New("目标音频超过 64 MiB 入库上限")
		}
		totalSize, _ := asInt64(chunkRes["size"])
		nextOff, hasNext := asInt(chunkRes["next_offset"])
		if hasNext && nextOff > offset {
			offset = nextOff
		} else {
			offset += len(part)
		}
		if asBool(chunkRes["eof"]) || (totalSize > 0 && int64(offset) >= totalSize) {
			return buf, filename, nil
		}
	}
	if localHit && len(buf) > 0 {
		return buf, filename, nil
	}

	// 2. Fallback: pull directly from matching live remote runtime output store
	sessions := c.vaultSessions()
	c.mu.Lock()
	foundEP, _, _ := c.findLiveOutputEndpointLocked(sessions, cleanID, false)
	c.mu.Unlock()
	endpoint := strings.TrimSpace(foundEP)
	if endpoint == "" {
		endpoint = strings.TrimSpace(c.activeEndpoint())
	}
	if endpoint == "" {
		return nil, "", errors.New("未在本地缓存中找到该音频，且当前无运行中的远端 GPU 实例")
	}
	buf = nil
	offset = 0
	for i := 0; i < maxAudioChunks; i++ {
		res, err := c.remote(ctx, "GET", fmt.Sprintf("comfyui/outputs/%s/asset?offset=%d", cleanID, offset), nil, endpoint, 60*time.Second)
		if err != nil {
			return nil, "", fmt.Errorf("从远端拉取音频输出失败：%w", err)
		}
		rm := asMap(res)
		if filename == "" {
			filename = strings.TrimSpace(asString(rm["filename"]))
		}
		b64 := asString(rm["data"])
		if b64 == "" {
			if len(buf) > 0 {
				return buf, filename, nil
			}
			return nil, "", errors.New("远端音频输出内容为空")
		}
		part, err := base64.StdEncoding.DecodeString(b64)
		if err != nil {
			return nil, "", errors.New("远端音频输出解码失败")
		}
		if len(part) == 0 {
			if len(buf) > 0 {
				return buf, filename, nil
			}
			return nil, "", errors.New("远端音频输出内容为空")
		}
		buf = append(buf, part...)
		if len(buf) > colabOneAudioLibraryMaxFileBytes {
			return nil, "", errors.New("目标音频超过 64 MiB 入库上限")
		}
		totalSize, _ := asInt64(rm["size"])
		nextOff, hasNext := asInt(rm["next_offset"])
		if hasNext && nextOff > offset {
			offset = nextOff
		} else {
			offset += len(part)
		}
		if asBool(rm["eof"]) || (totalSize > 0 && int64(offset) >= totalSize) {
			return buf, filename, nil
		}
	}
	return nil, "", errors.New("读取音频输出超时或分片过多")
}

func (c *ColabOneController) handleAudioLibraryImportOutput(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	ctx, cancel := c.withRootContext(ctx)
	defer cancel()
	unlock, lockErr := c.lockAudioLibraryMutation(ctx)
	if lockErr != nil {
		return nil, lockErr
	}
	defer unlock()

	outputID := strings.TrimSpace(asString(payload["output_id"]))
	rawData := strings.TrimSpace(asString(payload["data"]))
	filenameHint := strings.TrimSpace(asString(payload["filename"]))
	var data []byte
	var ext, mimeType string
	if rawData != "" {
		data, ext, mimeType, err = decodeAudioBase64Payload(rawData, filenameHint)
		if err != nil {
			return nil, err
		}
	} else {
		var detectedName string
		data, detectedName, err = c.fetchOutputAudioBytes(ctx, outputID)
		if err != nil {
			return nil, err
		}
		if len(data) == 0 {
			return nil, errors.New("音频输出内容为空")
		}
		if filenameHint == "" {
			filenameHint = detectedName
		}
		if filenameHint == "" {
			filenameHint = outputID + ".wav"
		}
		ext, mimeType, err = extAndMIMEFromAudioInput(filenameHint, asString(payload["mime"]))
		if err != nil {
			return nil, err
		}
	}

	sum := sha256.Sum256(data)
	shaHex := hex.EncodeToString(sum[:])
	assetID := "aud_" + newRandomHex32ID()[:12]
	name := strings.TrimSpace(asString(payload["name"]))
	if name == "" {
		name = strings.TrimSpace(asString(payload["source_label"]))
	}
	if name == "" {
		name = strings.TrimSuffix(filepath.Base(filenameHint), ext)
	}
	if name == "" {
		name = "提取音频 " + time.Now().Format("0102-1504")
	}
	now := nowUnixFloat()
	rec := &ColabOneAudioAssetRecord{
		ID:               assetID,
		Name:             name,
		Category:         normalizeAudioCategory(asString(payload["category"])),
		Tags:             sanitizeAudioTags(payload["tags"]),
		Language:         normalizeAudioLanguage(asString(payload["language"])),
		Gender:           normalizeAudioGender(asString(payload["gender"])),
		Emotion:          strings.TrimSpace(asString(payload["emotion"])),
		RefText:          strings.TrimSpace(asString(payload["ref_text"])),
		Notes:            strings.TrimSpace(asString(payload["notes"])),
		DurationSec:      asFloatDefault(payload["duration_sec"], 0),
		SampleRate:       asIntDefault(payload["sample_rate"], 48000),
		Channels:         asIntDefault(payload["channels"], 1),
		SnrDB:            asFloatDefault(payload["snr_db"], 0),
		F0MedianHz:       asFloatDefault(payload["f0_median_hz"], 0),
		IsGoldenClip:     asBool(payload["is_golden_clip"]),
		SourceWorkflowID: strings.TrimSpace(asString(payload["source_workflow_id"])),
		SourceTaskID:     strings.TrimSpace(asString(payload["source_task_id"])),
		SourceLabel:      strings.TrimSpace(asString(payload["source_label"])),
		Filename:         fmt.Sprintf("audio_%s%s", shaHex[:16], ext),
		MIME:             mimeType,
		Size:             int64(len(data)),
		SHA256:           shaHex,
		CreatedAt:        now,
		UpdatedAt:        now,
	}
	if err := c.commitAudioAssetForScope(ctx, shareID, rec, data); err != nil {
		return nil, err
	}
	c.log(fmt.Sprintf("已将提取成果「%s」存入声音素材库", rec.Name), "声音素材库", "info")
	return map[string]any{"ok": true, "item": rec.toMap()}, nil
}

func (c *ColabOneController) handleAudioLibraryApplyToAnimeCast(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	assetID := strings.ToLower(strings.TrimSpace(asString(payload["asset_id"])))
	castID := strings.ToLower(strings.TrimSpace(asString(payload["cast_id"])))
	data, assetRec, err := c.readAudioAssetBytesForScope(shareID, assetID)
	if err != nil {
		return nil, err
	}
	if len(data) == 0 {
		return nil, errors.New("声音素材音频内容为空")
	}
	if len(data) > colabOneAnimeCastMaxAudioBytes {
		return nil, errors.New("该音频超过 2D 动漫角色参考声纹 32 MiB 上限，请改选 5–10 秒黄金声纹切片")
	}
	castDir, err := c.safeAnimeCastItemDirForScope(shareID, castID)
	if err != nil {
		return nil, err
	}
	c.animeCastMu.Lock()
	castIdx := c.ensureAnimeCastIndexForScopeLocked(shareID)
	castRec := castIdx.Items[castID]
	if castRec == nil {
		c.animeCastMu.Unlock()
		return nil, errors.New("未找到指定的 2D 动漫角色")
	}
	if err := os.MkdirAll(castDir, 0o700); err != nil {
		c.animeCastMu.Unlock()
		return nil, err
	}
	ext := strings.ToLower(filepath.Ext(assetRec.Filename))
	if _, ok := validAnimeAudioExts[ext]; !ok {
		ext = ".wav"
	}
	shaPrefix := assetRec.SHA256
	if len(shaPrefix) > 12 {
		shaPrefix = shaPrefix[:12]
	}
	if shaPrefix == "" {
		sum := sha256.Sum256(data)
		shaPrefix = hex.EncodeToString(sum[:])[:12]
	}
	prevRefFilename := castRec.VoiceProfile.RefAudioFilename
	targetFname := fmt.Sprintf("voice_ref_%s%s", shaPrefix, ext)
	if err := atomicWriteBytes(filepath.Join(castDir, targetFname), data, 0o600); err != nil {
		c.animeCastMu.Unlock()
		return nil, err
	}
	castRec.VoiceProfile.VoiceMode = "clone"
	castRec.VoiceProfile.RefAudioFilename = targetFname
	castRec.VoiceProfile.RefAudioMIME = assetRec.MIME
	castRec.VoiceProfile.RefAudioSize = int64(len(data))
	castRec.VoiceProfile.RefAudioSHA256 = assetRec.SHA256
	if strings.TrimSpace(assetRec.RefText) != "" {
		castRec.VoiceProfile.RefAudioText = assetRec.RefText
	}
	if assetRec.Language == "ja" || assetRec.Language == "zh" || assetRec.Language == "en" || assetRec.Language == "ko" {
		castRec.VoiceProfile.Language = assetRec.Language
	}
	castRec.UpdatedAt = nowUnixFloat()
	castRec.DriveSynced = false
	err = c.persistAnimeCastForScopeLocked(shareID)
	c.animeCastMu.Unlock()
	if err != nil {
		return nil, err
	}
	if prevRefFilename != "" && prevRefFilename != targetFname && validAnimeAssetFilename(prevRefFilename) {
		_ = os.Remove(filepath.Join(castDir, prevRefFilename))
	}
	c.log(fmt.Sprintf("已将声音素材「%s」绑定到动漫角色「%s」的声纹配置", assetRec.Name, castRec.Name), "声音素材库", "info")
	return map[string]any{"ok": true, "cast_id": castID, "asset_id": assetID}, nil
}

func (c *ColabOneController) writeAudioLibraryDriveMetadata(ctx context.Context, token, quotaProject, folderID, fileID string, data []byte) error {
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
		return &ColabOneHTTPError{StatusCode: status, Message: fmt.Sprintf("更新 Google 云盘声音素材元数据失败（HTTP %d）", status)}
	}
	return nil
}

func (c *ColabOneController) handleAudioLibraryDriveSync(ctx context.Context) (any, error) {
	ctx, cancel := c.withRootContext(ctx)
	defer cancel()
	unlock, lockErr := c.lockAudioLibraryMutation(ctx)
	if lockErr != nil {
		return nil, lockErr
	}
	defer unlock()
	canDirect, quotaProject := c.driveDirectReadReady()
	if !canDirect {
		return nil, errors.New("请先完成 Google 云盘授权后再同步声音素材库")
	}
	accountKey := c.currentDriveAccountKey()
	checkAccount := func() error {
		if err := ctx.Err(); err != nil {
			return err
		}
		if c.currentDriveAccountKey() != accountKey {
			return errors.New("Google 账户已切换，请重新同步声音素材库")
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
	libFolderID, err := c.driveEnsureChildFolder(ctx, token, quotaProject, rootID, colabOneAudioLibraryDriveFolder)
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
		if reAudioAssetID.MatchString(name) && sanitizeDriveFileID(f.ID) != "" {
			remoteByName[name] = f
		}
	}

	c.audioLibraryMu.Lock()
	idx := c.ensureAudioLibraryIndexForScopeLocked("")
	localSnap := make(map[string]*ColabOneAudioAssetRecord, len(idx.Items))
	deleted := make(map[string]bool, len(idx.Deleted))
	for id := range idx.Deleted {
		deleted[id] = true
	}
	for id, rec := range idx.Items {
		localSnap[id] = cloneAudioAssetRecord(rec)
	}
	c.audioLibraryMu.Unlock()

	uploaded, downloaded := 0, 0
	for id, rec := range localSnap {
		if err := checkAccount(); err != nil {
			return nil, err
		}
		rf, existsRemote := remoteByName[id]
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
		complete := sanitizeDriveFileID(existingMap["meta.json"].ID) != "" &&
			sanitizeDriveFileID(existingMap[rec.Filename].ID) != ""
		if complete && rec.DriveSynced && rec.DriveFolderID == folderID && rec.DriveAccountKey == accountKey {
			continue
		}
		updated := cloneAudioAssetRecord(rec)
		audioBytes, _, err := c.readAudioAssetBytesForScope("", id)
		if err != nil {
			return nil, fmt.Errorf("同步声音素材「%s」失败：%w", rec.Name, err)
		}
		if ef, ok := existingMap[rec.Filename]; ok && sanitizeDriveFileID(ef.ID) != "" {
			updated.DriveFileID = ef.ID
		} else {
			up, err := c.driveUploadMultipartFile(ctx, token, quotaProject, folderID, rec.Filename, rec.MIME, audioBytes)
			if err != nil {
				return nil, err
			}
			updated.DriveFileID = up.ID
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
		if err := c.writeAudioLibraryDriveMetadata(ctx, token, quotaProject, folderID, sanitizeDriveFileID(existingMap["meta.json"].ID), metaBytes); err != nil {
			return nil, err
		}
		if err := c.commitAudioAssetForScope(ctx, "", updated, nil); err != nil {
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
			continue
		}
		metaBytes, err := c.driveDownloadFileBytes(ctx, token, quotaProject, metaFile.ID, 2<<20)
		if err != nil {
			return nil, err
		}
		var rec ColabOneAudioAssetRecord
		if err := json.Unmarshal(metaBytes, &rec); err != nil ||
			math.IsNaN(rec.CreatedAt) || math.IsInf(rec.CreatedAt, 0) ||
			math.IsNaN(rec.UpdatedAt) || math.IsInf(rec.UpdatedAt, 0) ||
			!validAudioAssetFilename(rec.Filename) {
			return nil, fmt.Errorf("Google 云盘声音素材 %s 的元数据无效", id)
		}
		cf, hasAudio := fileMap[rec.Filename]
		if !hasAudio {
			continue
		}
		audioBytes, err := c.driveDownloadFileBytes(ctx, token, quotaProject, cf.ID, colabOneAudioLibraryMaxFileBytes)
		if err != nil {
			return nil, err
		}
		if len(audioBytes) == 0 {
			continue
		}
		sum := sha256.Sum256(audioBytes)
		shaHex := hex.EncodeToString(sum[:])
		if rec.SHA256 != "" && !strings.EqualFold(rec.SHA256, shaHex) {
			return nil, fmt.Errorf("Google 云盘声音素材 %s 校验失败", id)
		}
		rec.ID = id
		rec.Size = int64(len(audioBytes))
		rec.SHA256 = shaHex
		rec.DriveSynced = true
		rec.DriveFolderID = rf.ID
		rec.DriveFileID = cf.ID
		rec.DriveAccountKey = accountKey
		if err := c.commitAudioAssetForScope(ctx, "", &rec, audioBytes); err != nil {
			return nil, err
		}
		downloaded++
	}

	c.log(fmt.Sprintf("声音素材库已完成 Google 云盘同步：上传 %d 条，恢复 %d 条", uploaded, downloaded), "声音素材库", "info")
	listRes, err := c.handleAudioLibraryList(nil)
	if err != nil {
		return nil, err
	}
	res := asMap(listRes)
	res["uploaded"] = uploaded
	res["downloaded"] = downloaded
	return res, nil
}

func asFloatDefault(v any, def float64) float64 {
	switch val := v.(type) {
	case float64:
		if math.IsNaN(val) || math.IsInf(val, 0) {
			return def
		}
		return val
	case int:
		return float64(val)
	case int64:
		return float64(val)
	case json.Number:
		if f, err := val.Float64(); err == nil && !math.IsNaN(f) && !math.IsInf(f, 0) {
			return f
		}
	}
	return def
}

func asIntDefault(v any, def int) int {
	if n, ok := asInt(v); ok {
		return n
	}
	return def
}
