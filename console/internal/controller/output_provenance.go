package controller

import (
	"encoding/json"
	"math"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"unicode/utf8"
)

const (
	colabOneOutputProvenanceFilename       = "output-provenance.json"
	colabOneOutputProvenanceVersion        = 1
	colabOneOutputProvenanceMaxGroups      = 2000
	colabOneOutputProvenanceMaxLinks       = 8000
	colabOneRunConfigMaxParamStrRunes      = 64000
	colabOneRunConfigMaxPoseShotsLen       = 160000
	colabOneRunConfigMaxEpisodeJSONRunes   = 200000
)

// ColabOneOutputRunConfig stores sanitized, reproducible generation metadata and
// form parameters associated with a produced output or album task.
type ColabOneOutputRunConfig struct {
	SchemaVersion    int            `json:"schema_version"`
	WorkflowID       string         `json:"workflow_id"`
	WorkflowName     string         `json:"workflow_name,omitempty"`
	Engine           string         `json:"engine,omitempty"`
	EngineLabel      string         `json:"engine_label,omitempty"`
	ModelName        string         `json:"model_name,omitempty"`
	FashionModelID   string         `json:"fashion_model_id,omitempty"`
	FashionModelName string         `json:"fashion_model_name,omitempty"`
	HandRefiner      string         `json:"hand_refiner,omitempty"`
	HandRefinerLabel string         `json:"hand_refiner_label,omitempty"`
	HandGuard        string         `json:"hand_guard,omitempty"`
	GPUName          string         `json:"gpu_name,omitempty"`
	ProviderName     string         `json:"provider_name,omitempty"`
	QualityTier      string         `json:"quality_tier,omitempty"`
	ScenePreset      string         `json:"scene_preset,omitempty"`
	AspectPreset     string         `json:"aspect_preset,omitempty"`
	Steps            int            `json:"steps,omitempty"`
	Seed             *int64         `json:"seed,omitempty"`
	TTSEngine        string         `json:"tts_engine,omitempty"`
	VoicePreset      string         `json:"voice_preset,omitempty"`
	VSREngine        string         `json:"vsr_engine,omitempty"`
	ArtifactRole     string         `json:"artifact_role,omitempty"`
	SubtitleMode     string         `json:"subtitle_mode,omitempty"`
	SubtitlePreset   string         `json:"subtitle_preset,omitempty"`
	Params           map[string]any `json:"params,omitempty"`
}

type colabOneProvenanceRecord struct {
	Seq       int                     `json:"seq,omitempty"`
	CreatedAt float64                 `json:"created_at,omitempty"`
	Config    ColabOneOutputRunConfig `json:"config"`
}

type colabOneOutputProvenanceStore struct {
	Version  int                                  `json:"version"`
	NextSeq  int                                  `json:"next_seq"`
	ByGroup  map[string]*colabOneProvenanceRecord `json:"by_group"`
	ByOutput map[string]string                    `json:"by_output"`
}

func canonicalTryonEngineLabel(engine string) string {
	switch strings.ToLower(strings.TrimSpace(engine)) {
	case "minimax_h3":
		return "MiniMax-H3"
	case "flux2_dev":
		return "FLUX.2-dev"
	case "qwen_edit_2511":
		return "Qwen-Edit-2511"
	case "api_volcengine", "volcengine":
		return "火山方舟 Seedream"
	case "api_openai", "openai":
		return "OpenAI GPT-Image"
	case "infinitetalk":
		return "InfiniteTalk"
	case "longcat", "longcat_avatar_native":
		return "LongCat 96GB"
	default:
		return strings.TrimSpace(engine)
	}
}

func canonicalTryonBaseModelName(engine string) string {
	switch strings.ToLower(strings.TrimSpace(engine)) {
	case "minimax_h3":
		return "MiniMax-Remover-H3"
	case "flux2_dev":
		return "FLUX.2-dev"
	case "qwen_edit_2511":
		return "Qwen-Image-Edit-2511"
	case "infinitetalk":
		return "Wan2.1 InfiniteTalk"
	case "longcat", "longcat_avatar_native":
		return "LongCat-Video-Avatar 14B"
	default:
		return ""
	}
}

func canonicalHandRefinerLabel(refiner string) string {
	switch strings.ToLower(strings.TrimSpace(refiner)) {
	case "colab_flux2", "flux2", "flux2_dev":
		return "FLUX.2-dev 修手"
	case "colab_qwen_edit", "qwen_edit", "qwen_edit_2511":
		return "Qwen-Edit 修手"
	case "colab_minimax", "minimax", "minimax_h3":
		return "MiniMax-H3 修手"
	case "colab_flux_fill", "flux_fill":
		return "FLUX.1-Fill-dev 修手"
	case "api_openai", "openai":
		return "OpenAI 修手"
	case "api_volcengine", "volcengine":
		return "火山方舟修手"
	case "off", "none", "disabled":
		return "关闭修手"
	default:
		return strings.TrimSpace(refiner)
	}
}

func isSensitiveRunConfigKey(key string) bool {
	lower := strings.ToLower(strings.TrimSpace(key))
	if lower == "" || strings.HasPrefix(lower, "_") {
		return true
	}
	for _, bad := range []string{
		"api_key", "apikey", "token", "secret", "password", "passwd",
		"cookie", "authorization", "proxy", "data_url", "dataurl",
		"base64", "image_b64", "audio_b64", "video_b64", "hf_token",
	} {
		if strings.Contains(lower, bad) {
			return true
		}
	}
	return false
}

func looksLikeInlineBinaryData(val string) bool {
	trimmed := strings.TrimSpace(val)
	if len(trimmed) < 32 {
		return false
	}
	lower := strings.ToLower(trimmed[:min(64, len(trimmed))])
	return strings.HasPrefix(lower, "data:image/") ||
		strings.HasPrefix(lower, "data:audio/") ||
		strings.HasPrefix(lower, "data:video/") ||
		strings.HasPrefix(lower, "data:application/octet-stream")
}

func sanitizePoseShotsJSON(raw string) string {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" || len(trimmed) > colabOneRunConfigMaxPoseShotsLen {
		return ""
	}
	var parsed []map[string]any
	if err := json.Unmarshal([]byte(trimmed), &parsed); err != nil || len(parsed) == 0 {
		return ""
	}
	cleaned := make([]map[string]any, 0, len(parsed))
	for _, shot := range parsed {
		if shot == nil {
			continue
		}
		cp := make(map[string]any, len(shot))
		for k, v := range shot {
			if isSensitiveRunConfigKey(k) {
				continue
			}
			kl := strings.ToLower(strings.TrimSpace(k))
			if kl == "preview" || kl == "preview_url" || kl == "snapshot" || kl == "thumbnail" || kl == "ref_data" || kl == "pose_ref_slot" || kl == "pose_3d_slot" {
				continue
			}
			if sv, ok := v.(string); ok {
				if looksLikeInlineBinaryData(sv) {
					continue
				}
			}
			cp[k] = sanitizeRunConfigValue(v, 0)
		}
		if len(cp) > 0 {
			cleaned = append(cleaned, cp)
		}
	}
	if len(cleaned) == 0 {
		return ""
	}
	out, err := json.Marshal(cleaned)
	if err != nil || len(out) > colabOneRunConfigMaxPoseShotsLen {
		return ""
	}
	return string(out)
}

func sanitizeRunConfigValue(val any, depth int) any {
	if depth > 6 || val == nil {
		return nil
	}
	switch v := val.(type) {
	case bool:
		return v
	case float64:
		if math.IsNaN(v) || math.IsInf(v, 0) {
			return nil
		}
		return v
	case int:
		return v
	case int64:
		return v
	case string:
		if looksLikeInlineBinaryData(v) {
			return nil
		}
		if utf8.RuneCountInString(v) > colabOneRunConfigMaxParamStrRunes {
			return truncateRunes(v, colabOneRunConfigMaxParamStrRunes)
		}
		return v
	case []any:
		limit := min(len(v), 256)
		out := make([]any, 0, limit)
		for i := 0; i < limit; i++ {
			if clean := sanitizeRunConfigValue(v[i], depth+1); clean != nil {
				out = append(out, clean)
			}
		}
		return out
	case map[string]any:
		out := make(map[string]any, len(v))
		for k, item := range v {
			if isSensitiveRunConfigKey(k) {
				continue
			}
			if clean := sanitizeRunConfigValue(item, depth+1); clean != nil {
				out[k] = clean
			}
		}
		return out
	default:
		return nil
	}
}

func sanitizeRunConfigParams(raw map[string]any) map[string]any {
	if len(raw) == 0 {
		return nil
	}
	out := make(map[string]any, len(raw))
	for k, v := range raw {
		key := strings.TrimSpace(k)
		if key == "" || isSensitiveRunConfigKey(key) {
			continue
		}
		// Skip transient uploaded filename/photo slot refs; keep structured parameters & 3D poses.
		if strings.HasPrefix(key, "pipeline.pose_ref_") ||
			strings.HasPrefix(key, "pipeline.pose_3d_") ||
			key == "pipeline.photo_meta" ||
			key == "pipeline.model_photo_roles" ||
			key == "pipeline.garment_photo_roles" {
			continue
		}
		if key == "pipeline.episode_json" {
			// A fee confirmation is not a reusable production setting. Never slice JSON mid-document.
			rawStr, ok := v.(string)
			if !ok || looksLikeInlineBinaryData(rawStr) {
				continue
			}
			var episode map[string]json.RawMessage
			if json.Unmarshal([]byte(rawStr), &episode) != nil || len(episode) == 0 {
				continue
			}
			cleanedJSON := rawStr
			if _, exists := episode["h3_confirmed"]; exists {
				delete(episode, "h3_confirmed")
				cleanBytes, err := json.Marshal(episode)
				if err != nil {
					continue
				}
				cleanedJSON = string(cleanBytes)
			}
			if utf8.RuneCountInString(cleanedJSON) > colabOneRunConfigMaxEpisodeJSONRunes {
				continue
			}
			out[key] = cleanedJSON
			continue
		}
		if key == "pipeline.pose_shots" {
			if sv, ok := v.(string); ok {
				if cleanJSON := sanitizePoseShotsJSON(sv); cleanJSON != "" {
					out[key] = cleanJSON
				}
			}
			continue
		}
		if clean := sanitizeRunConfigValue(v, 0); clean != nil {
			out[key] = clean
		}
	}
	if len(out) == 0 {
		return nil
	}
	return out
}

func sanitizeRunConfig(cfg ColabOneOutputRunConfig) ColabOneOutputRunConfig {
	cfg.SchemaVersion = 1
	cfg.WorkflowID = strings.TrimSpace(cfg.WorkflowID)
	cfg.WorkflowName = strings.TrimSpace(cfg.WorkflowName)
	cfg.Engine = strings.TrimSpace(cfg.Engine)
	cfg.EngineLabel = strings.TrimSpace(cfg.EngineLabel)
	if cfg.EngineLabel == "" && cfg.Engine != "" {
		cfg.EngineLabel = canonicalTryonEngineLabel(cfg.Engine)
	}
	cfg.ModelName = strings.TrimSpace(cfg.ModelName)
	if cfg.ModelName == "" && cfg.Engine != "" {
		cfg.ModelName = canonicalTryonBaseModelName(cfg.Engine)
	}
	cfg.FashionModelID = strings.TrimSpace(cfg.FashionModelID)
	cfg.FashionModelName = strings.TrimSpace(cfg.FashionModelName)
	cfg.HandRefiner = strings.TrimSpace(cfg.HandRefiner)
	cfg.HandRefinerLabel = strings.TrimSpace(cfg.HandRefinerLabel)
	if cfg.HandRefinerLabel == "" && cfg.HandRefiner != "" {
		cfg.HandRefinerLabel = canonicalHandRefinerLabel(cfg.HandRefiner)
	}
	cfg.HandGuard = strings.TrimSpace(cfg.HandGuard)
	cfg.GPUName = strings.TrimSpace(cfg.GPUName)
	cfg.ProviderName = strings.TrimSpace(cfg.ProviderName)
	cfg.QualityTier = strings.TrimSpace(cfg.QualityTier)
	cfg.ScenePreset = strings.TrimSpace(cfg.ScenePreset)
	cfg.AspectPreset = strings.TrimSpace(cfg.AspectPreset)
	cfg.TTSEngine = strings.TrimSpace(cfg.TTSEngine)
	cfg.VoicePreset = strings.TrimSpace(cfg.VoicePreset)
	cfg.VSREngine = strings.TrimSpace(cfg.VSREngine)
	cfg.ArtifactRole = strings.TrimSpace(cfg.ArtifactRole)
	cfg.SubtitleMode = strings.TrimSpace(cfg.SubtitleMode)
	cfg.SubtitlePreset = strings.TrimSpace(cfg.SubtitlePreset)
	cfg.Params = sanitizeRunConfigParams(cfg.Params)
	return cfg
}

func runConfigToMap(cfg ColabOneOutputRunConfig) map[string]any {
	clean := sanitizeRunConfig(cfg)
	raw, err := json.Marshal(clean)
	if err != nil {
		return nil
	}
	var out map[string]any
	if json.Unmarshal(raw, &out) != nil || len(out) == 0 {
		return nil
	}
	return out
}

func runConfigFromMap(m map[string]any) (ColabOneOutputRunConfig, bool) {
	if len(m) == 0 {
		return ColabOneOutputRunConfig{}, false
	}
	raw, err := json.Marshal(m)
	if err != nil {
		return ColabOneOutputRunConfig{}, false
	}
	var parsed ColabOneOutputRunConfig
	if json.Unmarshal(raw, &parsed) != nil {
		return ColabOneOutputRunConfig{}, false
	}
	return sanitizeRunConfig(parsed), true
}

func parseOptionalInt64(val any) *int64 {
	switch v := val.(type) {
	case int:
		n := int64(v)
		return &n
	case int64:
		n := v
		return &n
	case float64:
		if math.IsNaN(v) || math.IsInf(v, 0) {
			return nil
		}
		n := int64(v)
		return &n
	case string:
		s := strings.TrimSpace(v)
		if s == "" {
			return nil
		}
		if n, err := strconv.ParseInt(s, 10, 64); err == nil {
			return &n
		}
	}
	return nil
}

func parseOptionalInt(val any) int {
	if p := parseOptionalInt64(val); p != nil {
		return int(*p)
	}
	return 0
}

func (c *ColabOneController) buildRunConfigFromComfyRun(wfID string, req map[string]any, runMeta map[string]any) ColabOneOutputRunConfig {
	ov := asMap(req["overrides"])
	cfg := ColabOneOutputRunConfig{
		SchemaVersion: 1,
		WorkflowID:    strings.TrimSpace(wfID),
		Params:        sanitizeRunConfigParams(ov),
	}

	c.mu.Lock()
	rt := asMap(c.data["runtime"])
	gpuName := strings.TrimSpace(asString(asMap(rt["gpu"])["name"]))
	wfName := ""
	for _, rawWf := range asAnySlice(c.data["workflows"]) {
		if wm := asMap(rawWf); wm != nil && strings.TrimSpace(asString(wm["id"])) == cfg.WorkflowID {
			wfName = strings.TrimSpace(asString(wm["name"]))
			break
		}
	}
	c.mu.Unlock()
	cfg.GPUName = gpuName
	cfg.WorkflowName = wfName

	if runMeta != nil {
		if v := asTrimmedString(runMeta["fashion_model_id"]); v != "" {
			cfg.FashionModelID = v
		}
		if v := asTrimmedString(runMeta["fashion_model_name"]); v != "" {
			cfg.FashionModelName = v
		}
		if v := asTrimmedString(runMeta["workflow_name"]); v != "" && cfg.WorkflowName == "" {
			cfg.WorkflowName = v
		}
	}

	switch cfg.WorkflowID {
	case "fashion-tryon-h3":
		eng := strings.ToLower(asTrimmedString(ov["pipeline.tryon_engine"]))
		if eng == "" {
			eng = "minimax_h3"
		}
		cfg.Engine = eng
		cfg.EngineLabel = canonicalTryonEngineLabel(eng)
		cfg.ModelName = canonicalTryonBaseModelName(eng)

		handGuard := strings.ToLower(asTrimmedString(ov["pipeline.hand_proportion_guard"]))
		if handGuard == "" {
			handGuard = "auto"
		}
		cfg.HandGuard = handGuard

		handRefiner := strings.ToLower(asTrimmedString(ov["pipeline.hand_refiner_engine"]))
		if handGuard == "off" {
			handRefiner = "off"
		} else if handRefiner == "" {
			handRefiner = "colab_qwen_edit"
		}
		cfg.HandRefiner = handRefiner
		cfg.HandRefinerLabel = canonicalHandRefinerLabel(handRefiner)

		cfg.ScenePreset = asTrimmedString(ov["pipeline.scene_preset"])
		cfg.AspectPreset = asTrimmedString(ov["pipeline.aspect_preset"])
		cfg.QualityTier = firstNonEmpty(asTrimmedString(ov["pipeline.precision_mode"]), asTrimmedString(ov["pipeline.precision"]))
		cfg.Steps = parseOptionalInt(ov["pipeline.steps"])
		cfg.Seed = parseOptionalInt64(ov["pipeline.seed"])

	case "digital-human-infinitetalk", "digital-human-longcat":
		if cfg.WorkflowID == "digital-human-longcat" {
			cfg.Engine = "longcat"
		} else {
			cfg.Engine = "infinitetalk"
		}
		cfg.EngineLabel = canonicalTryonEngineLabel(cfg.Engine)
		cfg.ModelName = canonicalTryonBaseModelName(cfg.Engine)
		cfg.TTSEngine = asTrimmedString(ov["pipeline.tts_engine"])
		cfg.VoicePreset = asTrimmedString(ov["pipeline.voice_preset"])
		cfg.VSREngine = firstNonEmpty(asTrimmedString(ov["pipeline.upscale_mode"]), asTrimmedString(ov["pipeline.vsr_engine"]))
		cfg.QualityTier = asTrimmedString(ov["pipeline.quality_preset"])
		if s := parseOptionalInt(ov["pipeline.num_inference_steps"]); s > 0 {
			cfg.Steps = s
		} else if s := parseOptionalInt(ov["15.steps"]); s > 0 {
			cfg.Steps = s
		} else {
			cfg.Steps = parseOptionalInt(ov["pipeline.steps"])
		}
		if p := parseOptionalInt64(ov["pipeline.seed"]); p != nil {
			cfg.Seed = p
		} else {
			cfg.Seed = parseOptionalInt64(ov["15.seed"])
		}

	default:
		cfg.Engine = "comfyui"
		cfg.EngineLabel = "ComfyUI"
		for k, v := range ov {
			kl := strings.ToLower(k)
			if cfg.ModelName == "" && (strings.Contains(kl, "ckpt") || strings.Contains(kl, "checkpoint") || strings.Contains(kl, "unet") || strings.Contains(kl, "model")) {
				if sv := strings.TrimSpace(asString(v)); sv != "" && !looksLikeInlineBinaryData(sv) {
					cfg.ModelName = sv
				}
			}
			if cfg.Steps == 0 && strings.Contains(kl, "steps") {
				cfg.Steps = parseOptionalInt(v)
			}
			if cfg.Seed == nil && strings.Contains(kl, "seed") {
				cfg.Seed = parseOptionalInt64(v)
			}
		}
	}

	return sanitizeRunConfig(cfg)
}

func (c *ColabOneController) outputProvenancePath() string {
	dir := strings.TrimSpace(c.directory)
	if dir == "" {
		return ""
	}
	return filepath.Join(dir, colabOneOutputProvenanceFilename)
}

func (c *ColabOneController) loadOutputProvenance() {
	c.provenanceMu.Lock()
	defer c.provenanceMu.Unlock()
	c.provenanceStore = &colabOneOutputProvenanceStore{
		Version:  colabOneOutputProvenanceVersion,
		NextSeq:  1,
		ByGroup:  make(map[string]*colabOneProvenanceRecord),
		ByOutput: make(map[string]string),
	}
	path := c.outputProvenancePath()
	if path == "" || !isSafeCacheDir(c.directory) {
		return
	}
	raw, _, err := readRegularFileBounded(path, 16*1024*1024)
	if err != nil || len(raw) == 0 {
		return
	}
	var loaded colabOneOutputProvenanceStore
	if json.Unmarshal(raw, &loaded) != nil {
		return
	}
	if loaded.NextSeq < 1 {
		loaded.NextSeq = 1
	}
	if loaded.ByGroup == nil {
		loaded.ByGroup = make(map[string]*colabOneProvenanceRecord)
	}
	if loaded.ByOutput == nil {
		loaded.ByOutput = make(map[string]string)
	}
	maxSeq := 0
	for k, rec := range loaded.ByGroup {
		if rec == nil || strings.TrimSpace(k) == "" {
			delete(loaded.ByGroup, k)
			continue
		}
		rec.Config = sanitizeRunConfig(rec.Config)
		if rec.Seq > maxSeq {
			maxSeq = rec.Seq
		}
	}
	if loaded.NextSeq <= maxSeq {
		loaded.NextSeq = maxSeq + 1
	}
	c.provenanceStore = &loaded
}

func (c *ColabOneController) persistOutputProvenanceLocked() {
	path := c.outputProvenancePath()
	if path == "" || c.provenanceStore == nil {
		return
	}
	c.pruneOutputProvenanceLocked()
	_ = AtomicJSON(path, c.provenanceStore)
}

func (c *ColabOneController) pruneOutputProvenanceLocked() {
	s := c.provenanceStore
	if s == nil {
		return
	}
	if len(s.ByGroup) > colabOneOutputProvenanceMaxGroups {
		type entry struct {
			key       string
			seq       int
			createdAt float64
		}
		list := make([]entry, 0, len(s.ByGroup))
		for k, v := range s.ByGroup {
			list = append(list, entry{key: k, seq: v.Seq, createdAt: v.CreatedAt})
		}
		sort.Slice(list, func(i, j int) bool {
			// Evict oldest numbered groups first; never evict active unnumbered (seq == 0) in-flight tasks before numbered history.
			iUnnumbered := list[i].seq <= 0
			jUnnumbered := list[j].seq <= 0
			if iUnnumbered != jUnnumbered {
				return !iUnnumbered
			}
			if list[i].seq != list[j].seq {
				return list[i].seq < list[j].seq
			}
			return list[i].createdAt < list[j].createdAt
		})
		drop := len(list) - colabOneOutputProvenanceMaxGroups
		for i := 0; i < drop; i++ {
			delete(s.ByGroup, list[i].key)
		}
		for oid, gkey := range s.ByOutput {
			if _, ok := s.ByGroup[gkey]; !ok {
				delete(s.ByOutput, oid)
			}
		}
	}
	if len(s.ByOutput) > colabOneOutputProvenanceMaxLinks {
		for oid, gkey := range s.ByOutput {
			if _, ok := s.ByGroup[gkey]; !ok {
				delete(s.ByOutput, oid)
			}
		}
	}
	if len(s.ByOutput) > colabOneOutputProvenanceMaxLinks {
		type groupEntry struct {
			key       string
			seq       int
			createdAt float64
		}
		groupsByLinks := make(map[string][]string, len(s.ByGroup))
		for oid, gkey := range s.ByOutput {
			groupsByLinks[gkey] = append(groupsByLinks[gkey], oid)
		}
		orderedGroups := make([]groupEntry, 0, len(groupsByLinks))
		for gkey := range groupsByLinks {
			rec := s.ByGroup[gkey]
			seq := 0
			createdAt := 0.0
			if rec != nil {
				seq = rec.Seq
				createdAt = rec.CreatedAt
			}
			orderedGroups = append(orderedGroups, groupEntry{key: gkey, seq: seq, createdAt: createdAt})
		}
		sort.Slice(orderedGroups, func(i, j int) bool {
			iUnnumbered := orderedGroups[i].seq <= 0
			jUnnumbered := orderedGroups[j].seq <= 0
			if iUnnumbered != jUnnumbered {
				return !iUnnumbered
			}
			if orderedGroups[i].seq != orderedGroups[j].seq {
				return orderedGroups[i].seq < orderedGroups[j].seq
			}
			if orderedGroups[i].createdAt != orderedGroups[j].createdAt {
				return orderedGroups[i].createdAt < orderedGroups[j].createdAt
			}
			return orderedGroups[i].key < orderedGroups[j].key
		})
		for _, ge := range orderedGroups {
			if len(s.ByOutput) <= colabOneOutputProvenanceMaxLinks {
				break
			}
			for _, oid := range groupsByLinks[ge.key] {
				delete(s.ByOutput, oid)
			}
			delete(s.ByGroup, ge.key)
		}
		if len(s.ByOutput) > colabOneOutputProvenanceMaxLinks {
			oids := make([]string, 0, len(s.ByOutput))
			for oid := range s.ByOutput {
				oids = append(oids, oid)
			}
			sort.Strings(oids)
			drop := len(oids) - colabOneOutputProvenanceMaxLinks
			for i := 0; i < drop; i++ {
				delete(s.ByOutput, oids[i])
			}
		}
	}
}

func (c *ColabOneController) recordTaskRunProvenance(taskID string, cfg ColabOneOutputRunConfig) {
	tid := strings.TrimSpace(taskID)
	if tid == "" {
		return
	}
	clean := sanitizeRunConfig(cfg)
	c.provenanceMu.Lock()
	defer c.provenanceMu.Unlock()
	if c.provenanceStore == nil {
		c.provenanceStore = &colabOneOutputProvenanceStore{
			Version:  colabOneOutputProvenanceVersion,
			NextSeq:  1,
			ByGroup:  make(map[string]*colabOneProvenanceRecord),
			ByOutput: make(map[string]string),
		}
	}
	gkey := "task:" + tid
	existing := c.provenanceStore.ByGroup[gkey]
	if existing == nil {
		c.provenanceStore.ByGroup[gkey] = &colabOneProvenanceRecord{
			CreatedAt: nowUnixFloat(),
			Config:    clean,
		}
	} else {
		existing.Config = mergeRunConfigs(existing.Config, clean)
	}
	c.persistOutputProvenanceLocked()
}

func runConfigsEqual(a, b ColabOneOutputRunConfig) bool {
	ba, errA := json.Marshal(sanitizeRunConfig(a))
	bb, errB := json.Marshal(sanitizeRunConfig(b))
	if errA != nil || errB != nil {
		return false
	}
	return string(ba) == string(bb)
}

func (c *ColabOneController) linkOutputToProvenanceGroup(newOutputID, taskID, sourceOutputID string) {
	nid := strings.ToLower(strings.TrimSpace(newOutputID))
	if nid == "" {
		return
	}
	c.provenanceMu.Lock()
	defer c.provenanceMu.Unlock()
	if c.provenanceStore == nil {
		return
	}
	gkey := ""
	if srcID := strings.ToLower(strings.TrimSpace(sourceOutputID)); srcID != "" {
		gkey = c.provenanceStore.ByOutput[srcID]
	}
	if gkey == "" {
		if tid := strings.TrimSpace(taskID); tid != "" {
			gkey = "task:" + tid
		}
	}
	if gkey == "" {
		return
	}
	if c.provenanceStore.ByGroup[gkey] != nil && c.provenanceStore.ByOutput[nid] != gkey {
		c.provenanceStore.ByOutput[nid] = gkey
		c.persistOutputProvenanceLocked()
	}
}

func (c *ColabOneController) updateTaskHandRefinerProvenance(taskID, outputID, handRefiner string) {
	refiner := strings.TrimSpace(handRefiner)
	if refiner == "" {
		return
	}
	c.provenanceMu.Lock()
	defer c.provenanceMu.Unlock()
	if c.provenanceStore == nil {
		return
	}
	gkey := ""
	if tid := strings.TrimSpace(taskID); tid != "" {
		gkey = "task:" + tid
	} else if oid := strings.ToLower(strings.TrimSpace(outputID)); oid != "" {
		gkey = c.provenanceStore.ByOutput[oid]
		if gkey == "" {
			gkey = "out:" + oid
		}
	}
	if gkey == "" {
		return
	}
	rec := c.provenanceStore.ByGroup[gkey]
	if rec == nil {
		rec = &colabOneProvenanceRecord{
			CreatedAt: nowUnixFloat(),
			Config:    ColabOneOutputRunConfig{SchemaVersion: 1, WorkflowID: "fashion-tryon-h3"},
		}
		c.provenanceStore.ByGroup[gkey] = rec
	}
	rec.Config.HandRefiner = refiner
	rec.Config.HandRefinerLabel = canonicalHandRefinerLabel(refiner)
	c.persistOutputProvenanceLocked()
}

func mergeRunConfigs(base, overlay ColabOneOutputRunConfig) ColabOneOutputRunConfig {
	out := base
	out.SchemaVersion = 1
	if overlay.WorkflowID != "" {
		out.WorkflowID = overlay.WorkflowID
	}
	if overlay.WorkflowName != "" {
		out.WorkflowName = overlay.WorkflowName
	}
	if overlay.Engine != "" {
		out.Engine = overlay.Engine
	}
	if overlay.EngineLabel != "" {
		out.EngineLabel = overlay.EngineLabel
	}
	if overlay.ModelName != "" {
		out.ModelName = overlay.ModelName
	}
	if overlay.FashionModelID != "" {
		out.FashionModelID = overlay.FashionModelID
	}
	if overlay.FashionModelName != "" {
		out.FashionModelName = overlay.FashionModelName
	}
	if overlay.HandRefiner != "" {
		out.HandRefiner = overlay.HandRefiner
	}
	if overlay.HandRefinerLabel != "" {
		out.HandRefinerLabel = overlay.HandRefinerLabel
	}
	if overlay.HandGuard != "" {
		out.HandGuard = overlay.HandGuard
	}
	if overlay.GPUName != "" {
		out.GPUName = overlay.GPUName
	}
	if overlay.ProviderName != "" {
		out.ProviderName = overlay.ProviderName
	}
	if overlay.QualityTier != "" {
		out.QualityTier = overlay.QualityTier
	}
	if overlay.ScenePreset != "" {
		out.ScenePreset = overlay.ScenePreset
	}
	if overlay.AspectPreset != "" {
		out.AspectPreset = overlay.AspectPreset
	}
	if overlay.Steps > 0 {
		out.Steps = overlay.Steps
	}
	if overlay.Seed != nil {
		out.Seed = overlay.Seed
	}
	if overlay.TTSEngine != "" {
		out.TTSEngine = overlay.TTSEngine
	}
	if overlay.VoicePreset != "" {
		out.VoicePreset = overlay.VoicePreset
	}
	if overlay.VSREngine != "" {
		out.VSREngine = overlay.VSREngine
	}
	if len(overlay.Params) > 0 {
		mergedParams := make(map[string]any, len(out.Params)+len(overlay.Params))
		for k, v := range out.Params {
			mergedParams[k] = v
		}
		for k, v := range overlay.Params {
			mergedParams[k] = v
		}
		out.Params = mergedParams
	}
	return sanitizeRunConfig(out)
}

func (c *ColabOneController) enrichOutputsWithProvenance(outputs []any) []any {
	if len(outputs) == 0 {
		return outputs
	}

	c.provenanceMu.Lock()
	defer c.provenanceMu.Unlock()
	if c.provenanceStore == nil {
		c.provenanceStore = &colabOneOutputProvenanceStore{
			Version:  colabOneOutputProvenanceVersion,
			NextSeq:  1,
			ByGroup:  make(map[string]*colabOneProvenanceRecord),
			ByOutput: make(map[string]string),
		}
	}
	if c.provenanceStore.NextSeq < 1 {
		c.provenanceStore.NextSeq = 1
	}

	// Build chronological index so previously unnumbered outputs receive stable ascending numbers.
	type indexedOut struct {
		idx       int
		outMap    map[string]any
		outID     string
		taskID    string
		createdAt float64
	}
	items := make([]indexedOut, 0, len(outputs))
	for idx, raw := range outputs {
		m := asMap(raw)
		if m == nil {
			continue
		}
		oid := strings.ToLower(strings.TrimSpace(asString(m["id"])))
		if oid == "" {
			continue
		}
		createdAt, _ := asFloat(m["created_at"])
		items = append(items, indexedOut{
			idx:       idx,
			outMap:    m,
			outID:     oid,
			taskID:    strings.TrimSpace(asString(m["task_id"])),
			createdAt: createdAt,
		})
	}
	sort.Slice(items, func(i, j int) bool {
		if items[i].createdAt != items[j].createdAt {
			return items[i].createdAt < items[j].createdAt
		}
		return items[i].outID < items[j].outID
	})

	changed := false
	for _, item := range items {
		m := item.outMap
		gkey := c.provenanceStore.ByOutput[item.outID]
		if gkey == "" {
			if item.taskID != "" {
				gkey = "task:" + item.taskID
			} else {
				gkey = "out:" + item.outID
			}
		}
		rec := c.provenanceStore.ByGroup[gkey]
		if rec == nil {
			rec = &colabOneProvenanceRecord{
				CreatedAt: item.createdAt,
				Config: ColabOneOutputRunConfig{
					SchemaVersion: 1,
					WorkflowID:    strings.TrimSpace(asString(m["workflow_id"])),
					WorkflowName:  strings.TrimSpace(asString(m["workflow_name"])),
				},
			}
			c.provenanceStore.ByGroup[gkey] = rec
			changed = true
		}

		// Merge any provenance reported directly by the remote runtime or local API output record.
		var incoming ColabOneOutputRunConfig
		hasIncoming := false
		if rcMap := asMap(m["run_config"]); len(rcMap) > 0 {
			if parsed, ok := runConfigFromMap(rcMap); ok {
				incoming = parsed
				hasIncoming = true
			}
		}
		if v := strings.TrimSpace(asString(m["workflow_id"])); v != "" && incoming.WorkflowID == "" {
			incoming.WorkflowID = v
		}
		if v := strings.TrimSpace(asString(m["workflow_name"])); v != "" && incoming.WorkflowName == "" {
			incoming.WorkflowName = v
		}
		if v := strings.TrimSpace(asString(m["engine"])); v != "" && incoming.Engine == "" {
			incoming.Engine = v
			hasIncoming = true
		}
		if v := strings.TrimSpace(asString(m["engine_label"])); v != "" && incoming.EngineLabel == "" {
			incoming.EngineLabel = v
			hasIncoming = true
		}
		if v := strings.TrimSpace(asString(m["model_name"])); v != "" && incoming.ModelName == "" {
			incoming.ModelName = v
			hasIncoming = true
		}
		if v := strings.TrimSpace(asString(m["fashion_model_id"])); v != "" && incoming.FashionModelID == "" {
			incoming.FashionModelID = v
			hasIncoming = true
		}
		if v := strings.TrimSpace(asString(m["fashion_model_name"])); v != "" && incoming.FashionModelName == "" {
			incoming.FashionModelName = v
			hasIncoming = true
		}
		if v := strings.TrimSpace(asString(m["hand_refiner"])); v != "" && incoming.HandRefiner == "" {
			incoming.HandRefiner = v
			hasIncoming = true
		}
		if v := strings.TrimSpace(asString(m["hand_refiner_label"])); v != "" && incoming.HandRefinerLabel == "" {
			incoming.HandRefinerLabel = v
			hasIncoming = true
		}
		if v := strings.TrimSpace(asString(m["hand_guard"])); v != "" && incoming.HandGuard == "" {
			incoming.HandGuard = v
			hasIncoming = true
		}
		if v := strings.TrimSpace(asString(m["gpu_name"])); v != "" && incoming.GPUName == "" {
			incoming.GPUName = v
			hasIncoming = true
		}
		if v := strings.TrimSpace(asString(m["provider_name"])); v != "" && incoming.ProviderName == "" {
			incoming.ProviderName = v
			hasIncoming = true
		}
		if hasIncoming {
			// Preserve submit-time richer params while letting remote-reported concrete values fill blanks.
			merged := mergeRunConfigs(incoming, rec.Config)
			if merged.GPUName == "" && incoming.GPUName != "" {
				merged.GPUName = incoming.GPUName
			}
			if merged.Engine == "" && incoming.Engine != "" {
				merged.Engine = incoming.Engine
			}
			if merged.EngineLabel == "" && incoming.EngineLabel != "" {
				merged.EngineLabel = incoming.EngineLabel
			}
			if merged.ModelName == "" && incoming.ModelName != "" {
				merged.ModelName = incoming.ModelName
			}
			if merged.HandRefiner == "" && incoming.HandRefiner != "" {
				merged.HandRefiner = incoming.HandRefiner
				merged.HandRefinerLabel = canonicalHandRefinerLabel(incoming.HandRefiner)
			}
			if !runConfigsEqual(rec.Config, merged) {
				rec.Config = merged
				changed = true
			}
		}

		if rec.Seq <= 0 {
			rec.Seq = c.provenanceStore.NextSeq
			c.provenanceStore.NextSeq++
			changed = true
		}
		if c.provenanceStore.ByOutput[item.outID] != gkey {
			c.provenanceStore.ByOutput[item.outID] = gkey
			changed = true
		}

		// Stamp resolved fields onto the snapshot output map.
		cfg := sanitizeRunConfig(rec.Config)
		m["output_seq"] = rec.Seq
		if cfg.Engine != "" {
			m["engine"] = cfg.Engine
		}
		if cfg.EngineLabel != "" {
			m["engine_label"] = cfg.EngineLabel
		}
		if cfg.ModelName != "" {
			m["model_name"] = cfg.ModelName
		}
		if cfg.FashionModelID != "" {
			m["fashion_model_id"] = cfg.FashionModelID
		}
		if cfg.FashionModelName != "" {
			m["fashion_model_name"] = cfg.FashionModelName
		}
		if cfg.HandRefiner != "" {
			m["hand_refiner"] = cfg.HandRefiner
		}
		if cfg.HandRefinerLabel != "" {
			m["hand_refiner_label"] = cfg.HandRefinerLabel
		}
		if cfg.HandGuard != "" {
			m["hand_guard"] = cfg.HandGuard
		}
		if cfg.GPUName != "" && strings.TrimSpace(asString(m["gpu_name"])) == "" {
			m["gpu_name"] = cfg.GPUName
		}
		if cfg.ProviderName != "" && strings.TrimSpace(asString(m["provider_name"])) == "" {
			m["provider_name"] = cfg.ProviderName
		}
		if cfg.Engine != "" || cfg.ModelName != "" || cfg.HandRefiner != "" || cfg.GPUName != "" || len(cfg.Params) > 0 {
			if rcMap := runConfigToMap(cfg); len(rcMap) > 0 {
				m["run_config"] = rcMap
			}
		}
	}

	if changed {
		c.persistOutputProvenanceLocked()
	}
	return outputs
}

func (c *ColabOneController) removeOutputProvenanceDirOnCleanup(outputID string) {
	oid := strings.ToLower(strings.TrimSpace(outputID))
	if oid == "" {
		return
	}
	c.provenanceMu.Lock()
	defer c.provenanceMu.Unlock()
	if c.provenanceStore == nil {
		return
	}
	if _, exists := c.provenanceStore.ByOutput[oid]; exists {
		delete(c.provenanceStore.ByOutput, oid)
		c.persistOutputProvenanceLocked()
	}
}
