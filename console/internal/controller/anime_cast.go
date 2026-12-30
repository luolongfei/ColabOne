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

	"github.com/luolongfei/ColabOne/console/internal/fsutil"
)

const (
	colabOneAnimeCastDirName       = "anime-cast"
	colabOneShareAnimeCastDirName  = "share-anime-cast"
	colabOneAnimeCastIndexName     = "index.json"
	colabOneAnimeCastDriveFolder   = "anime-cast"
	colabOneAnimeCastMaxCount      = 160
	colabOneShareAnimeCastMaxCount = 40
	colabOneAnimeCastMaxViews      = 8
	colabOneAnimeCastMaxImageBytes = 24 * 1024 * 1024
	colabOneAnimeCastMaxAudioBytes = 32 * 1024 * 1024
)

var (
	reAnimeCastID    = regexp.MustCompile(`^[a-z0-9_-]{4,64}$`)
	validAnimeKinds  = map[string]bool{"character": true, "scene": true, "prop": true}
	validAnimeStyles = map[string]bool{"jp_cel": true, "cn_cinematic": true, "custom": true}
	validAnimeRoles  = map[string]bool{
		"front": true, "side": true, "back": true, "closeup": true,
		"expression_happy": true, "expression_angry": true, "expression_sad": true,
		"scene_wide": true, "prop_main": true, "prop_detail": true, "auto": true,
	}
	validAnimeAudioExts = map[string]string{
		".wav":  "audio/wav",
		".mp3":  "audio/mpeg",
		".flac": "audio/flac",
		".ogg":  "audio/ogg",
		".m4a":  "audio/mp4",
	}
)

// ColabOneAnimeCastView stores a single reference sheet / angle image for an anime asset.
type ColabOneAnimeCastView struct {
	Role        string  `json:"role"`
	Filename    string  `json:"filename"`
	MIME        string  `json:"mime"`
	Size        int64   `json:"size"`
	SHA256      string  `json:"sha256"`
	CreatedAt   float64 `json:"created_at"`
	DriveFileID string  `json:"drive_file_id,omitempty"`
}

// ColabOneAnimeVoiceProfile binds a character's voice identity (preset, voice design, or cloned audio).
type ColabOneAnimeVoiceProfile struct {
	Language         string `json:"language,omitempty"`
	TtsEngine        string `json:"tts_engine,omitempty"`
	VoiceMode        string `json:"voice_mode,omitempty"`
	VoicePresetID    string `json:"voice_preset_id,omitempty"`
	VoicePrompt      string `json:"voice_prompt,omitempty"`
	EmotionPrompt    string `json:"emotion_prompt,omitempty"`
	RefAudioFilename string `json:"ref_audio_filename,omitempty"`
	RefAudioMIME     string `json:"ref_audio_mime,omitempty"`
	RefAudioSize     int64  `json:"ref_audio_size,omitempty"`
	RefAudioSHA256   string `json:"ref_audio_sha256,omitempty"`
	RefAudioText     string `json:"ref_audio_text,omitempty"`
}

// ColabOneAnimeCastRecord represents one reusable 2D anime character, scene, or prop asset.
type ColabOneAnimeCastRecord struct {
	ID                 string                    `json:"id"`
	Kind               string                    `json:"kind"`
	Name               string                    `json:"name"`
	StylePreset        string                    `json:"style_preset,omitempty"`
	Engine             string                    `json:"engine,omitempty"`
	AppearancePromptZh string                    `json:"appearance_prompt_zh,omitempty"`
	AppearancePromptEn string                    `json:"appearance_prompt_en,omitempty"`
	Notes              string                    `json:"notes,omitempty"`
	Views              []ColabOneAnimeCastView   `json:"views"`
	VoiceProfile       ColabOneAnimeVoiceProfile `json:"voice_profile,omitempty"`
	CreatedAt          float64                   `json:"created_at"`
	UpdatedAt          float64                   `json:"updated_at"`
	DriveSynced        bool                      `json:"drive_synced,omitempty"`
	DriveFolderID      string                    `json:"drive_folder_id,omitempty"`
	DriveAccountKey    string                    `json:"drive_account_key,omitempty"`
}

type colabOneAnimeCastIndex struct {
	Version int                                 `json:"version"`
	Items   map[string]*ColabOneAnimeCastRecord `json:"items"`
	Deleted map[string]float64                  `json:"deleted,omitempty"`
}

func (c *ColabOneController) animeCastDirForScope(shareID string) string {
	if strings.TrimSpace(c.directory) == "" {
		return ""
	}
	if shareID == "" {
		return filepath.Join(c.directory, colabOneAnimeCastDirName)
	}
	if !reColabOneShareScopeID.MatchString(shareID) {
		return ""
	}
	return filepath.Join(c.directory, colabOneShareAnimeCastDirName, shareID)
}

func (c *ColabOneController) animeCastIndexPathForScope(shareID string) string {
	dir := c.animeCastDirForScope(shareID)
	if dir == "" {
		return ""
	}
	return filepath.Join(dir, colabOneAnimeCastIndexName)
}

func animeCastMaxCountForScope(shareID string) int {
	if shareID != "" {
		return colabOneShareAnimeCastMaxCount
	}
	return colabOneAnimeCastMaxCount
}

func atomicWriteBytes(path string, data []byte, perm os.FileMode) error {
	if strings.TrimSpace(path) == "" {
		return errors.New("目标路径为空")
	}
	dir := filepath.Dir(path)
	if !isSafeCacheDir(dir) {
		return errors.New("目标目录不安全")
	}
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return err
	}
	if !isSafeCacheDir(dir) || !isSafeCacheFileTarget(path) {
		return errors.New("目标路径不安全")
	}
	tmp, err := os.CreateTemp(dir, ".save-*.tmp")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	closed := false
	renamed := false
	defer func() {
		if !closed {
			_ = tmp.Close()
		}
		if !renamed {
			_ = os.Remove(tmpName)
		}
	}()
	_ = tmp.Chmod(perm)
	if _, err := tmp.Write(data); err != nil {
		return err
	}
	if err := tmp.Sync(); err != nil {
		return err
	}
	closed = true
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := fsutil.RenameReplace(tmpName, path); err != nil {
		return err
	}
	renamed = true
	return nil
}

func validAnimeAssetFilename(name string) bool {
	trimmed := strings.TrimSpace(name)
	if trimmed == "" || len(trimmed) > 120 || trimmed == "." || trimmed == ".." {
		return false
	}
	if strings.ContainsAny(trimmed, `/\:`+"\x00") || strings.Contains(trimmed, "..") || strings.HasPrefix(trimmed, ".") {
		return false
	}
	ext := strings.ToLower(filepath.Ext(trimmed))
	if ext == ".png" || ext == ".jpg" || ext == ".jpeg" || ext == ".webp" {
		return true
	}
	_, isAudio := validAnimeAudioExts[ext]
	return isAudio
}

func (c *ColabOneController) safeAnimeCastItemDirForScope(shareID, itemID string) (string, error) {
	cleanID := strings.ToLower(strings.TrimSpace(itemID))
	if !reAnimeCastID.MatchString(cleanID) {
		return "", errors.New("动漫资产编号不合法")
	}
	root := c.animeCastDirForScope(shareID)
	if root == "" {
		return "", errors.New("本地配置目录未初始化")
	}
	if !isSafeCacheDir(c.directory) {
		return "", errors.New("动漫资产目录状态异常")
	}
	if shareID != "" && !isSafeCacheDir(filepath.Join(c.directory, colabOneShareAnimeCastDirName)) {
		return "", errors.New("分享动漫资产目录状态异常")
	}
	if !isSafeCacheDir(root) {
		return "", errors.New("动漫资产目录状态异常")
	}
	target := filepath.Join(root, cleanID)
	if !isSafeCacheDir(target) {
		return "", errors.New("动漫资产子目录不安全")
	}
	return target, nil
}

func (c *ColabOneController) cleanupShareAnimeCast(shareID string) error {
	if !reColabOneShareScopeID.MatchString(shareID) {
		return errors.New("分享编号无效")
	}
	dir := c.animeCastDirForScope(shareID)
	c.animeCastMu.Lock()
	defer c.animeCastMu.Unlock()
	if dir == "" || !isSafeCacheDir(c.directory) || !isSafeCacheDir(filepath.Join(c.directory, colabOneShareAnimeCastDirName)) || !isSafeCacheDir(dir) {
		return errors.New("分享动漫资产目录状态异常，无法安全清理")
	}
	if err := os.RemoveAll(dir); err != nil {
		return fmt.Errorf("清理分享动漫资产文件失败：%w", err)
	}
	if c.shareAnimeCast != nil {
		delete(c.shareAnimeCast, shareID)
	}
	return nil
}

func validateAnimeCastRecordMeta(rec *ColabOneAnimeCastRecord) error {
	if rec == nil {
		return errors.New("动漫资产数据为空")
	}
	if !validAnimeKinds[rec.Kind] {
		rec.Kind = "character"
	}
	if !validAnimeStyles[rec.StylePreset] {
		rec.StylePreset = "jp_cel"
	}
	rec.Name = strings.TrimSpace(rec.Name)
	if rec.Name == "" {
		return errors.New("动漫资产名称不能为空")
	}
	if utf8.RuneCountInString(rec.Name) > 80 {
		return errors.New("动漫资产名称不能超过 80 字")
	}
	if utf8.RuneCountInString(rec.AppearancePromptZh) > 2000 || utf8.RuneCountInString(rec.AppearancePromptEn) > 2000 {
		return errors.New("外貌设定提示词不能超过 2000 字")
	}
	if utf8.RuneCountInString(rec.Notes) > 1000 {
		return errors.New("备注长度不能超过 1000 字")
	}
	if rec.VoiceProfile.Language != "ja" {
		if rec.VoiceProfile.Language == "" {
			rec.VoiceProfile.Language = "zh"
		} else if rec.VoiceProfile.Language != "zh" {
			rec.VoiceProfile.Language = "zh"
		}
	}
	if rec.VoiceProfile.VoiceMode != "clone" && rec.VoiceProfile.VoiceMode != "design" {
		rec.VoiceProfile.VoiceMode = "preset"
	}
	if utf8.RuneCountInString(rec.VoiceProfile.VoicePrompt) > 600 || utf8.RuneCountInString(rec.VoiceProfile.EmotionPrompt) > 240 {
		return errors.New("声线或情绪描述超出长度限制")
	}
	return nil
}

func (c *ColabOneController) loadAnimeCastIndexFromDisk(shareID string) *colabOneAnimeCastIndex {
	idx := &colabOneAnimeCastIndex{
		Version: 1,
		Items:   make(map[string]*ColabOneAnimeCastRecord),
		Deleted: make(map[string]float64),
	}
	path := c.animeCastIndexPathForScope(shareID)
	if path == "" {
		return idx
	}
	raw, _, err := readRegularFileBounded(path, 16*1024*1024)
	if err != nil || len(raw) == 0 {
		return idx
	}
	var parsed colabOneAnimeCastIndex
	if json.Unmarshal(raw, &parsed) != nil || parsed.Items == nil {
		return idx
	}
	for id, delAt := range parsed.Deleted {
		if reAnimeCastID.MatchString(id) && delAt > 0 {
			idx.Deleted[id] = delAt
		}
	}
	root := c.animeCastDirForScope(shareID)
	maxCount := animeCastMaxCountForScope(shareID)
	for id, rec := range parsed.Items {
		cleanID := strings.ToLower(strings.TrimSpace(id))
		if idx.Deleted[cleanID] > 0 || !reAnimeCastID.MatchString(cleanID) || rec == nil || len(rec.Views) > colabOneAnimeCastMaxViews || len(idx.Items) >= maxCount {
			continue
		}
		if _, err := c.safeAnimeCastItemDirForScope(shareID, cleanID); err != nil || validateAnimeCastRecordMeta(rec) != nil {
			continue
		}
		validViews := make([]ColabOneAnimeCastView, 0, len(rec.Views))
		for _, v := range rec.Views {
			fname := strings.TrimSpace(v.Filename)
			if !validAnimeAssetFilename(fname) || !validAnimeRoles[v.Role] {
				continue
			}
			fpath := filepath.Join(root, cleanID, fname)
			if info, err := os.Lstat(fpath); err != nil || !info.Mode().IsRegular() || info.Size() <= 0 {
				continue
			}
			validViews = append(validViews, v)
		}
		rec.ID = cleanID
		rec.Views = validViews
		if rec.VoiceProfile.RefAudioFilename != "" {
			af := filepath.Join(root, cleanID, rec.VoiceProfile.RefAudioFilename)
			if info, err := os.Lstat(af); err != nil || !info.Mode().IsRegular() || info.Size() <= 0 {
				rec.VoiceProfile.RefAudioFilename = ""
				rec.VoiceProfile.RefAudioMIME = ""
				rec.VoiceProfile.RefAudioSize = 0
				rec.VoiceProfile.RefAudioSHA256 = ""
			}
		}
		idx.Items[cleanID] = rec
	}
	return idx
}

func (c *ColabOneController) ensureAnimeCastIndexForScopeLocked(shareID string) *colabOneAnimeCastIndex {
	if shareID == "" {
		if c.animeCastIndex == nil {
			c.animeCastIndex = c.loadAnimeCastIndexFromDisk("")
		}
		return c.animeCastIndex
	}
	if c.shareAnimeCast == nil {
		c.shareAnimeCast = make(map[string]*colabOneAnimeCastIndex)
	}
	if idx, ok := c.shareAnimeCast[shareID]; ok && idx != nil {
		return idx
	}
	idx := c.loadAnimeCastIndexFromDisk(shareID)
	c.shareAnimeCast[shareID] = idx
	return idx
}

func (c *ColabOneController) persistAnimeCastForScopeLocked(shareID string) error {
	path := c.animeCastIndexPathForScope(shareID)
	idx := c.ensureAnimeCastIndexForScopeLocked(shareID)
	if path == "" || idx == nil {
		return nil
	}
	return AtomicJSON(path, idx)
}

func detectAllowlistedAudioMagic(data []byte) (mime string, ext string, ok bool) {
	switch {
	case len(data) >= 12 && string(data[0:4]) == "RIFF" && string(data[8:12]) == "WAVE":
		return "audio/wav", ".wav", true
	case len(data) >= 4 && string(data[0:4]) == "fLaC":
		return "audio/flac", ".flac", true
	case len(data) >= 4 && string(data[0:4]) == "OggS":
		return "audio/ogg", ".ogg", true
	case len(data) >= 3 && string(data[0:3]) == "ID3":
		return "audio/mpeg", ".mp3", true
	case len(data) >= 2 && data[0] == 0xff && (data[1]&0xe0) == 0xe0 && (data[1]&0x18) != 0x08 && (data[1]&0x06) != 0x00:
		return "audio/mpeg", ".mp3", true
	case len(data) >= 8 && string(data[4:8]) == "ftyp":
		return "audio/mp4", ".m4a", true
	default:
		return "", "", false
	}
}

func decodeBase64AudioInputWithLimit(raw string, maxBytes int) ([]byte, string, string, error) {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return nil, "", "", errors.New("音频内容为空")
	}
	b64Part := trimmed
	if strings.HasPrefix(trimmed, "data:") {
		comma := strings.IndexByte(trimmed, ',')
		if comma <= 5 || !strings.HasSuffix(strings.ToLower(trimmed[5:comma]), ";base64") {
			return nil, "", "", errors.New("音频 Data URL 格式不合法")
		}
		b64Part = strings.TrimSpace(trimmed[comma+1:])
	}
	if b64Part == "" {
		return nil, "", "", errors.New("音频内容为空")
	}
	// Check encoded length before decoding to avoid allocating giant buffers.
	if len(b64Part) > base64.StdEncoding.EncodedLen(maxBytes) {
		return nil, "", "", fmt.Errorf("音频文件超过 %d MiB 上限", maxBytes/(1024*1024))
	}
	decoded, err := base64.StdEncoding.DecodeString(b64Part)
	if err != nil {
		decoded, err = base64.RawStdEncoding.DecodeString(b64Part)
		if err != nil {
			return nil, "", "", fmt.Errorf("音频 Base64 解码失败：%w", err)
		}
	}
	if len(decoded) == 0 || len(decoded) > maxBytes {
		return nil, "", "", fmt.Errorf("音频文件为空或超过 %d MiB 上限", maxBytes/(1024*1024))
	}
	mime, ext, ok := detectAllowlistedAudioMagic(decoded)
	if !ok {
		return nil, "", "", errors.New("不支持的音频格式（仅支持 WAV/MP3/FLAC/OGG/M4A 文件头）")
	}
	return decoded, mime, ext, nil
}

func decodeBase64AudioInput(raw string) ([]byte, string, string, error) {
	return decodeBase64AudioInputWithLimit(raw, colabOneAnimeCastMaxAudioBytes)
}

func (c *ColabOneController) handleAnimeCastList(_ context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	kindFilter := strings.ToLower(strings.TrimSpace(asString(payload["kind"])))

	c.animeCastMu.Lock()
	idx := c.ensureAnimeCastIndexForScopeLocked(shareID)
	records := make([]*ColabOneAnimeCastRecord, 0, len(idx.Items))
	for _, rec := range idx.Items {
		if kindFilter != "" && kindFilter != "all" && rec.Kind != kindFilter {
			continue
		}
		cp := *rec
		cp.Views = append([]ColabOneAnimeCastView(nil), rec.Views...)
		records = append(records, &cp)
	}
	c.animeCastMu.Unlock()

	sort.Slice(records, func(i, j int) bool {
		if records[i].UpdatedAt != records[j].UpdatedAt {
			return records[i].UpdatedAt > records[j].UpdatedAt
		}
		return records[i].ID < records[j].ID
	})
	return map[string]any{
		"items":        records,
		"drive_folder": "ColabOne_Drive/" + colabOneAnimeCastDriveFolder,
	}, nil
}

func (c *ColabOneController) handleAnimeCastSave(_ context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	itemID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	if itemID == "" {
		itemID = "cast_" + newRandomHex32ID()[:12]
	}
	if !reAnimeCastID.MatchString(itemID) {
		return nil, errors.New("资产 ID 仅允许小写字母、数字、下划线或连字符（4-64 位）")
	}

	kind := strings.ToLower(strings.TrimSpace(asString(payload["kind"])))
	if !validAnimeKinds[kind] {
		kind = "character"
	}
	stylePreset := strings.ToLower(strings.TrimSpace(asString(payload["style_preset"])))
	if !validAnimeStyles[stylePreset] {
		stylePreset = "jp_cel"
	}

	vpMap := asMap(payload["voice_profile"])
	vp := ColabOneAnimeVoiceProfile{
		Language:      strings.ToLower(strings.TrimSpace(asString(vpMap["language"]))),
		TtsEngine:     strings.TrimSpace(asString(vpMap["tts_engine"])),
		VoiceMode:     strings.ToLower(strings.TrimSpace(asString(vpMap["voice_mode"]))),
		VoicePresetID: strings.TrimSpace(asString(vpMap["voice_preset_id"])),
		VoicePrompt:   strings.TrimSpace(asString(vpMap["voice_prompt"])),
		EmotionPrompt: strings.TrimSpace(asString(vpMap["emotion_prompt"])),
		RefAudioText:  strings.TrimSpace(asString(vpMap["ref_audio_text"])),
	}

	now := float64(time.Now().UnixMilli()) / 1000.0
	rec := &ColabOneAnimeCastRecord{
		ID:                 itemID,
		Kind:               kind,
		Name:               strings.TrimSpace(asString(payload["name"])),
		StylePreset:        stylePreset,
		Engine:             strings.TrimSpace(asString(payload["engine"])),
		AppearancePromptZh: strings.TrimSpace(asString(payload["appearance_prompt_zh"])),
		AppearancePromptEn: strings.TrimSpace(asString(payload["appearance_prompt_en"])),
		Notes:              strings.TrimSpace(asString(payload["notes"])),
		VoiceProfile:       vp,
		UpdatedAt:          now,
	}
	if err := validateAnimeCastRecordMeta(rec); err != nil {
		return nil, err
	}

	itemDir, err := c.safeAnimeCastItemDirForScope(shareID, itemID)
	if err != nil {
		return nil, err
	}

	// Decode and validate inline view images & reference audio outside animeCastMu.
	rawViews := asAnySlice(payload["views"])
	if len(rawViews) > colabOneAnimeCastMaxViews {
		return nil, fmt.Errorf("单个资产最多保存 %d 张定妆视图", colabOneAnimeCastMaxViews)
	}
	type pendingCastView struct {
		role          string
		fname         string
		existingFname string
		mime          string
		shaHex        string
		data          []byte
	}
	parsedViews := make([]pendingCastView, 0, len(rawViews))
	for i, rv := range rawViews {
		vm := asMap(rv)
		if vm == nil {
			continue
		}
		role := strings.ToLower(strings.TrimSpace(asString(vm["role"])))
		if !validAnimeRoles[role] {
			role = "front"
		}
		dataURL := strings.TrimSpace(asString(vm["data_url"]))
		existingFname := strings.TrimSpace(asString(vm["filename"]))
		if dataURL != "" {
			imgBytes, mime, decErr := decodeBase64ImageInput(dataURL)
			if decErr != nil {
				return nil, fmt.Errorf("视图 %d 解码失败：%w", i+1, decErr)
			}
			if len(imgBytes) > colabOneAnimeCastMaxImageBytes {
				return nil, errors.New("单张定妆照大小不能超过 24 MiB")
			}
			ext := ".png"
			switch mime {
			case "image/jpeg":
				ext = ".jpg"
			case "image/webp":
				ext = ".webp"
			}
			sum := sha256.Sum256(imgBytes)
			shaHex := hex.EncodeToString(sum[:])
			fname := fmt.Sprintf("view_%02d_%s_%s%s", i+1, role, shaHex[:8], ext)
			parsedViews = append(parsedViews, pendingCastView{
				role:   role,
				fname:  fname,
				mime:   mime,
				shaHex: shaHex,
				data:   imgBytes,
			})
		} else if existingFname != "" {
			parsedViews = append(parsedViews, pendingCastView{
				role:          role,
				existingFname: existingFname,
			})
		}
	}

	clearRefAudio := asBool(vpMap["clear_ref_audio"])
	refAudioDataURL := strings.TrimSpace(asString(vpMap["ref_audio_data_url"]))
	var (
		refAudioBytes  []byte
		refAudioMIME   string
		refAudioSHA    string
		refAudioFname  string
	)
	if refAudioDataURL != "" {
		audioBytes, audioMIME, audioExt, decErr := decodeBase64AudioInput(refAudioDataURL)
		if decErr != nil {
			return nil, fmt.Errorf("角色参考干声无效：%w", decErr)
		}
		sum := sha256.Sum256(audioBytes)
		refAudioSHA = hex.EncodeToString(sum[:])
		refAudioBytes = audioBytes
		refAudioMIME = audioMIME
		refAudioFname = fmt.Sprintf("voice_ref_%s%s", refAudioSHA[:10], audioExt)
	}

	c.animeCastMu.Lock()
	defer c.animeCastMu.Unlock()
	idx := c.ensureAnimeCastIndexForScopeLocked(shareID)
	existing := idx.Items[itemID]
	if existing == nil && len(idx.Items) >= animeCastMaxCountForScope(shareID) {
		return nil, fmt.Errorf("动漫资产数量已达上限（最多 %d 项）", animeCastMaxCountForScope(shareID))
	}
	if existing != nil {
		rec.CreatedAt = existing.CreatedAt
		rec.DriveFolderID = existing.DriveFolderID
		rec.DriveAccountKey = existing.DriveAccountKey
	} else {
		rec.CreatedAt = now
	}

	if err := os.MkdirAll(itemDir, 0o700); err != nil {
		return nil, fmt.Errorf("创建动漫资产目录失败：%w", err)
	}

	existingViewByFile := make(map[string]ColabOneAnimeCastView)
	existingOwnedFiles := make(map[string]bool)
	if existing != nil {
		for _, v := range existing.Views {
			existingViewByFile[v.Filename] = v
			existingOwnedFiles[v.Filename] = true
		}
		if existing.VoiceProfile.RefAudioFilename != "" {
			existingOwnedFiles[existing.VoiceProfile.RefAudioFilename] = true
		}
	}

	savedViews := make([]ColabOneAnimeCastView, 0, len(parsedViews))
	keepFiles := make(map[string]bool)
	newlyWrittenFiles := make([]string, 0, len(parsedViews)+1)
	cleanupNewFiles := func() {
		for _, fn := range newlyWrittenFiles {
			if !existingOwnedFiles[fn] {
				_ = os.Remove(filepath.Join(itemDir, fn))
			}
		}
	}
	for _, pv := range parsedViews {
		if len(pv.data) > 0 {
			fpath := filepath.Join(itemDir, pv.fname)
			if err := atomicWriteBytes(fpath, pv.data, 0o600); err != nil {
				cleanupNewFiles()
				return nil, fmt.Errorf("保存定妆视图失败：%w", err)
			}
			newlyWrittenFiles = append(newlyWrittenFiles, pv.fname)
			keepFiles[pv.fname] = true
			savedViews = append(savedViews, ColabOneAnimeCastView{
				Role:      pv.role,
				Filename:  pv.fname,
				MIME:      pv.mime,
				Size:      int64(len(pv.data)),
				SHA256:    pv.shaHex,
				CreatedAt: now,
			})
		} else if pv.existingFname != "" {
			if prev, ok := existingViewByFile[pv.existingFname]; ok && validAnimeAssetFilename(pv.existingFname) {
				prev.Role = pv.role
				keepFiles[pv.existingFname] = true
				savedViews = append(savedViews, prev)
			}
		}
	}
	rec.Views = savedViews

	// Handle character voice reference audio (optional upload, keep existing, or clear).
	if len(refAudioBytes) > 0 {
		if err := atomicWriteBytes(filepath.Join(itemDir, refAudioFname), refAudioBytes, 0o600); err != nil {
			cleanupNewFiles()
			return nil, fmt.Errorf("保存角色参考干声失败：%w", err)
		}
		newlyWrittenFiles = append(newlyWrittenFiles, refAudioFname)
		keepFiles[refAudioFname] = true
		rec.VoiceProfile.RefAudioFilename = refAudioFname
		rec.VoiceProfile.RefAudioMIME = refAudioMIME
		rec.VoiceProfile.RefAudioSize = int64(len(refAudioBytes))
		rec.VoiceProfile.RefAudioSHA256 = refAudioSHA
	} else if !clearRefAudio && existing != nil && existing.VoiceProfile.RefAudioFilename != "" {
		keepFiles[existing.VoiceProfile.RefAudioFilename] = true
		rec.VoiceProfile.RefAudioFilename = existing.VoiceProfile.RefAudioFilename
		rec.VoiceProfile.RefAudioMIME = existing.VoiceProfile.RefAudioMIME
		rec.VoiceProfile.RefAudioSize = existing.VoiceProfile.RefAudioSize
		rec.VoiceProfile.RefAudioSHA256 = existing.VoiceProfile.RefAudioSHA256
	}

	prevDel, hadDel := idx.Deleted[itemID]
	delete(idx.Deleted, itemID)
	idx.Items[itemID] = rec
	if err := c.persistAnimeCastForScopeLocked(shareID); err != nil {
		if existing != nil {
			idx.Items[itemID] = existing
		} else {
			delete(idx.Items, itemID)
		}
		if hadDel {
			idx.Deleted[itemID] = prevDel
		}
		cleanupNewFiles()
		return nil, fmt.Errorf("写入动漫资产索引失败：%w", err)
	}

	// Clean up orphaned old view/audio files ONLY after index persist succeeds.
	if entries, err := os.ReadDir(itemDir); err == nil {
		for _, ent := range entries {
			if !ent.IsDir() && !keepFiles[ent.Name()] && !strings.HasPrefix(ent.Name(), ".save-") {
				_ = os.Remove(filepath.Join(itemDir, ent.Name()))
			}
		}
	}
	return map[string]any{"item": rec}, nil
}

func (c *ColabOneController) handleAnimeCastDelete(_ context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	itemID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	itemDir, err := c.safeAnimeCastItemDirForScope(shareID, itemID)
	if err != nil {
		return nil, err
	}
	c.animeCastMu.Lock()
	defer c.animeCastMu.Unlock()
	idx := c.ensureAnimeCastIndexForScopeLocked(shareID)
	prevRec, hadPrev := idx.Items[itemID]
	prevDel, hadDel := idx.Deleted[itemID]
	delete(idx.Items, itemID)
	if idx.Deleted == nil {
		idx.Deleted = make(map[string]float64)
	}
	idx.Deleted[itemID] = float64(time.Now().UnixMilli()) / 1000.0
	if err := c.persistAnimeCastForScopeLocked(shareID); err != nil {
		if hadPrev {
			idx.Items[itemID] = prevRec
		}
		if hadDel {
			idx.Deleted[itemID] = prevDel
		} else {
			delete(idx.Deleted, itemID)
		}
		return nil, err
	}
	_ = os.RemoveAll(itemDir)
	return map[string]any{"deleted": true, "id": itemID}, nil
}

func (c *ColabOneController) handleAnimeCastAsset(_ context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	itemID := strings.ToLower(strings.TrimSpace(asString(payload["id"])))
	filename := strings.TrimSpace(asString(payload["filename"]))
	if !validAnimeAssetFilename(filename) {
		return nil, errors.New("资产文件名不合法")
	}
	itemDir, err := c.safeAnimeCastItemDirForScope(shareID, itemID)
	if err != nil {
		return nil, err
	}
	fpath := filepath.Join(itemDir, filename)
	raw, exists, err := readRegularFileBounded(fpath, colabOneAnimeCastMaxAudioBytes)
	if err != nil {
		return nil, fmt.Errorf("读取动漫资产文件失败：%w", err)
	}
	if !exists {
		return nil, errors.New("动漫资产文件不存在")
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
		"id":       itemID,
		"filename": filename,
		"mime":     mime,
		"size":     len(raw),
		"sha256":   hex.EncodeToString(sum[:]),
		"data_url": "data:" + mime + ";base64," + base64.StdEncoding.EncodeToString(raw),
	}, nil
}
