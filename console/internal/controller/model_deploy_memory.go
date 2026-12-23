package controller

import (
	"errors"
	"fmt"
	"math"
	"strings"
)

func colabOneRoundTemperature(v float64) float64 {
	return math.Round(v*10) / 10
}

func colabOneValidEngineChoice(raw string) (string, bool) {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case "auto", "seppia", "strata", "sglang", "llama_cpp":
		return strings.ToLower(strings.TrimSpace(raw)), true
	default:
		return "", false
	}
}

func colabOneValidSpeculativeChoice(raw string) (string, bool) {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case "auto", "dflash2", "mtp", "off":
		return strings.ToLower(strings.TrimSpace(raw)), true
	default:
		return "", false
	}
}

func colabOneValidKvCacheChoice(raw string) (string, bool) {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case "auto", "bf16", "q8_0", "seal4", "seal3", "seal2", "q4_0":
		return strings.ToLower(strings.TrimSpace(raw)), true
	default:
		return "", false
	}
}

func colabOneApplyModelDeployOptions(dst map[string]any, src map[string]any) {
	if src == nil {
		return
	}
	if ctxLen, ok := asExactInt(src["context_length"]); ok && ctxLen >= 512 && ctxLen <= 1048576 {
		dst["context_length"] = ctxLen
	}
	if temp, ok := asFloat(src["temperature"]); ok && !math.IsNaN(temp) && !math.IsInf(temp, 0) && temp >= 0 && temp <= 2 {
		dst["temperature"] = colabOneRoundTemperature(temp)
	}
	if eng, ok := colabOneValidEngineChoice(asString(src["engine"])); ok {
		dst["engine"] = eng
	}
	if spec, ok := colabOneValidSpeculativeChoice(asString(src["speculative_mode"])); ok {
		dst["speculative_mode"] = spec
	}
	if kv, ok := colabOneValidKvCacheChoice(asString(src["kv_cache_mode"])); ok {
		dst["kv_cache_mode"] = kv
	}
	if ps, ok := asExactInt(src["parallel_slots"]); ok && ps >= 0 && ps <= 64 {
		dst["parallel_slots"] = ps
	}
}

func colabOneNormalizeModelDeployOptions(raw map[string]any, fallback map[string]any) map[string]any {
	out := map[string]any{
		"context_length":   8192,
		"temperature":      0.7,
		"engine":           "auto",
		"speculative_mode": "auto",
		"kv_cache_mode":    "auto",
		"parallel_slots":   0,
	}
	colabOneApplyModelDeployOptions(out, fallback)
	colabOneApplyModelDeployOptions(out, raw)
	return out
}

func colabOneValidateStrictModelDeployOptions(raw map[string]any, fallback map[string]any) (map[string]any, error) {
	out := colabOneNormalizeModelDeployOptions(nil, fallback)
	if raw == nil {
		return out, nil
	}
	if val, exists := raw["context_length"]; exists && val != nil {
		ctxLen, ok := asExactInt(val)
		if !ok || ctxLen < 512 || ctxLen > 1048576 {
			return nil, errors.New("上下文长度必须在 512 到 1048576 之间")
		}
		out["context_length"] = ctxLen
	}
	if val, exists := raw["temperature"]; exists && val != nil {
		temp, ok := asFloat(val)
		if !ok || math.IsNaN(temp) || math.IsInf(temp, 0) || temp < 0 || temp > 2 {
			return nil, errors.New("温度必须在 0 到 2 之间")
		}
		out["temperature"] = colabOneRoundTemperature(temp)
	}
	if val, exists := raw["engine"]; exists && val != nil {
		s, ok := val.(string)
		if !ok {
			return nil, errors.New("推理引擎参数无效")
		}
		eng, valid := colabOneValidEngineChoice(s)
		if !valid {
			return nil, errors.New("推理引擎参数无效")
		}
		out["engine"] = eng
	}
	if val, exists := raw["speculative_mode"]; exists && val != nil {
		s, ok := val.(string)
		if !ok {
			return nil, errors.New("投机解码参数无效")
		}
		spec, valid := colabOneValidSpeculativeChoice(s)
		if !valid {
			return nil, errors.New("投机解码参数无效")
		}
		out["speculative_mode"] = spec
	}
	if val, exists := raw["kv_cache_mode"]; exists && val != nil {
		s, ok := val.(string)
		if !ok {
			return nil, errors.New("KV 缓存参数无效")
		}
		kv, valid := colabOneValidKvCacheChoice(s)
		if !valid {
			return nil, errors.New("KV 缓存参数无效")
		}
		out["kv_cache_mode"] = kv
	}
	if val, exists := raw["parallel_slots"]; exists && val != nil {
		ps, ok := asExactInt(val)
		if !ok || ps < 0 || ps > 64 {
			return nil, errors.New("并发槽位必须在 0 到 64 之间")
		}
		out["parallel_slots"] = ps
	}
	return out, nil
}

func colabOneNormalizeLastModelDeploy(raw map[string]any) map[string]any {
	if raw == nil {
		return nil
	}
	mid := strings.TrimSpace(asString(raw["model_id"]))
	if !reModelID.MatchString(mid) {
		return nil
	}
	opts := colabOneNormalizeModelDeployOptions(raw, nil)
	out := map[string]any{
		"model_id":         mid,
		"context_length":   opts["context_length"],
		"temperature":      opts["temperature"],
		"engine":           opts["engine"],
		"speculative_mode": opts["speculative_mode"],
		"kv_cache_mode":    opts["kv_cache_mode"],
		"parallel_slots":   opts["parallel_slots"],
	}
	if name := truncateRunes(asTrimmedString(raw["model_name"]), 160); name != "" {
		out["model_name"] = name
	}
	if repo := truncateRunes(asTrimmedString(raw["repo"]), 160); repo != "" {
		out["repo"] = repo
	}
	if filename := truncateRunes(asTrimmedString(raw["filename"]), 240); filename != "" {
		out["filename"] = filename
	}
	if gpu := truncateRunes(strings.ToUpper(asTrimmedString(raw["gpu"])), 32); gpu != "" {
		out["gpu"] = gpu
	}
	if gpuName := truncateRunes(asTrimmedString(raw["gpu_name"]), 120); gpuName != "" {
		out["gpu_name"] = gpuName
	}
	if vramMib, ok := asExactInt(raw["gpu_vram_mib"]); ok && vramMib > 0 {
		out["gpu_vram_mib"] = vramMib
	}
	if ts, ok := asFloat(raw["deployed_at"]); ok && !math.IsNaN(ts) && !math.IsInf(ts, 0) && ts > 0 {
		out["deployed_at"] = ts
	}
	return out
}

func colabOneInferGPUTierFromName(gpuName string) string {
	upper := strings.ToUpper(strings.TrimSpace(gpuName))
	if upper == "" {
		return ""
	}
	switch {
	case strings.Contains(upper, "RTX PRO 6000") || strings.Contains(upper, "G4"):
		return "G4"
	case strings.Contains(upper, "H100"):
		return "H100"
	case strings.Contains(upper, "A100"):
		return "A100"
	case strings.Contains(upper, "L4"):
		return "L4"
	case strings.Contains(upper, "T4"):
		return "T4"
	default:
		return ""
	}
}

func colabOnePrimaryModelFile(spec map[string]any) (string, string) {
	if spec == nil {
		return "", ""
	}
	repo := asTrimmedString(spec["repo"])
	files := asMapSlice(spec["files"])
	var fallbackPath string
	for _, f := range files {
		if f == nil {
			continue
		}
		if repo == "" {
			repo = asTrimmedString(f["repo"])
		}
		p := asTrimmedString(f["path"])
		if p == "" {
			continue
		}
		if fallbackPath == "" {
			fallbackPath = p
		}
		low := strings.ToLower(p)
		if strings.HasSuffix(low, ".gguf") || strings.HasSuffix(low, ".safetensors") {
			if r := asTrimmedString(f["repo"]); r != "" {
				repo = r
			}
			return repo, p
		}
	}
	return repo, fallbackPath
}

func (c *ColabOneController) findModelSpecLocked(modelID string, presets []map[string]any, extraModels []map[string]any) map[string]any {
	for _, m := range extraModels {
		if m != nil && asString(m["id"]) == modelID {
			return m
		}
	}
	for _, m := range asMapSlice(c.data["models"]) {
		if m != nil && asString(m["id"]) == modelID {
			return m
		}
	}
	if cm := c.customModels[modelID]; cm != nil {
		return cm
	}
	for _, pm := range presets {
		if pm != nil && asString(pm["id"]) == modelID {
			return pm
		}
	}
	return nil
}

func (c *ColabOneController) resolveDeployGPUMetaLocked(
	rt map[string]any,
	sessions map[string]map[string]any,
	activeEP string,
) (gpuTier string, gpuName string, gpuVramMib int) {
	if activeEP != "" {
		if sess := sessions[activeEP]; sess != nil {
			gpuTier = strings.ToUpper(asTrimmedString(sess["accelerator"]))
		}
	}
	if rt != nil {
		if gpuMap := asMap(rt["gpu"]); gpuMap != nil {
			gpuName = asTrimmedString(gpuMap["name"])
			if v, ok := asExactInt(gpuMap["total_mib"]); ok && v > 0 {
				gpuVramMib = v
			}
		}
	}
	if gpuTier == "" && gpuName != "" {
		gpuTier = colabOneInferGPUTierFromName(gpuName)
	}
	if gpuTier == "" {
		gpuTier = strings.ToUpper(asTrimmedString(c.settings["gpu"]))
	}
	return gpuTier, gpuName, gpuVramMib
}

func (c *ColabOneController) buildLastModelDeployLocked(
	modelID string,
	spec map[string]any,
	opts map[string]any,
	rt map[string]any,
	sessions map[string]map[string]any,
	activeEP string,
) map[string]any {
	repo, filename := colabOnePrimaryModelFile(spec)
	modelName := asTrimmedString(spec["name"])
	if modelName == "" {
		modelName = modelID
	}
	gpuTier, gpuName, gpuVramMib := c.resolveDeployGPUMetaLocked(rt, sessions, activeEP)
	rec := map[string]any{
		"model_id":         modelID,
		"model_name":       truncateRunes(modelName, 160),
		"context_length":   opts["context_length"],
		"temperature":      opts["temperature"],
		"engine":           opts["engine"],
		"speculative_mode": opts["speculative_mode"],
		"kv_cache_mode":    opts["kv_cache_mode"],
		"parallel_slots":   opts["parallel_slots"],
		"deployed_at":      nowUnixFloat(),
	}
	if repo != "" {
		rec["repo"] = truncateRunes(repo, 160)
	}
	if filename != "" {
		rec["filename"] = truncateRunes(filename, 240)
	}
	if gpuTier != "" {
		rec["gpu"] = truncateRunes(gpuTier, 32)
	}
	if gpuName != "" {
		rec["gpu_name"] = truncateRunes(gpuName, 120)
	}
	if gpuVramMib > 0 {
		rec["gpu_vram_mib"] = gpuVramMib
	}
	return rec
}

func (c *ColabOneController) ensureDeployedCustomModelLocked(mid string, spec map[string]any, presets []map[string]any) {
	if spec == nil || c.customModels[mid] != nil {
		return
	}
	for _, pm := range presets {
		if pm != nil && asString(pm["id"]) == mid {
			return
		}
	}
	if len(asMapSlice(spec["files"])) == 0 {
		return
	}
	clean := make(map[string]any)
	for _, field := range colabOneModelSpecFields {
		if val, ok := spec[field]; ok {
			clean[field] = val
		}
	}
	for _, extra := range []string{"format", "engine", "speculative_mode", "kv_cache_mode", "parallel_slots", "drafter_id"} {
		if val, ok := spec[extra]; ok {
			clean[extra] = val
		}
	}
	if validated, err := c.validateModelSpec(clean); err == nil && validated != nil {
		c.customModels[mid] = validated
	}
}

// recordModelDeploy persists both the per-model runtime options and the most recent
// deployed model + configuration to library.json for one-click redeployment.
func (c *ColabOneController) recordModelDeploy(modelID string, requested map[string]any) {
	mid := strings.TrimSpace(modelID)
	if !reModelID.MatchString(mid) {
		return
	}
	sessions := c.vaultSessions()
	activeEP := c.activeEndpointFrom(sessions)
	presets := c.Presets()

	c.mu.Lock()
	rt := asMap(c.data["runtime"])
	spec := c.findModelSpecLocked(mid, presets, nil)
	c.ensureDeployedCustomModelLocked(mid, spec, presets)
	baseFallback := colabOneNormalizeModelDeployOptions(c.modelDeployOptions[mid], spec)
	opts := colabOneNormalizeModelDeployOptions(requested, baseFallback)
	c.modelDeployOptions[mid] = deepCopyMap(opts)
	c.lastModelDeploy = c.buildLastModelDeployLocked(mid, spec, opts, rt, sessions, activeEP)
	c.mu.Unlock()

	if err := c.saveLibrary(); err != nil && c.activity != nil {
		c.log("保存上次部署模型配置失败："+SafeMessage(err.Error()), "模型", "warning")
	}
}

// maybeSeedLastModelDeployFromRuntime backfills lastModelDeploy once when attaching
// to an already-loaded runtime if no local deployment record exists yet.
func (c *ColabOneController) maybeSeedLastModelDeployFromRuntime(
	modelID string,
	rt map[string]any,
	models []map[string]any,
	sessions map[string]map[string]any,
	activeEP string,
) {
	mid := strings.TrimSpace(modelID)
	if !reModelID.MatchString(mid) || rt == nil {
		return
	}
	presets := c.Presets()

	c.mu.Lock()
	if c.lastModelDeploy != nil || c.libraryCorrupt {
		c.mu.Unlock()
		return
	}
	spec := c.findModelSpecLocked(mid, presets, models)
	if spec == nil {
		c.mu.Unlock()
		return
	}
	c.ensureDeployedCustomModelLocked(mid, spec, presets)
	activeOpts := extractRestoreModelOptions(rt["active_options"])
	baseFallback := colabOneNormalizeModelDeployOptions(c.modelDeployOptions[mid], spec)
	opts := colabOneNormalizeModelDeployOptions(activeOpts, baseFallback)
	c.modelDeployOptions[mid] = deepCopyMap(opts)
	c.lastModelDeploy = c.buildLastModelDeployLocked(mid, spec, opts, rt, sessions, activeEP)
	c.mu.Unlock()

	_ = c.saveLibrary()
}

// SaveModelDeployOptions explicitly persists a model's runtime options locally in library.json.
func (c *ColabOneController) SaveModelDeployOptions(payload map[string]any) (map[string]any, error) {
	mid, err := ValidateModelID(payload)
	if err != nil {
		return nil, err
	}
	presets := c.Presets()

	c.mu.Lock()
	spec := c.findModelSpecLocked(mid, presets, nil)
	if spec == nil {
		c.mu.Unlock()
		return nil, errors.New("找不到指定模型")
	}
	fallback := colabOneNormalizeModelDeployOptions(c.modelDeployOptions[mid], spec)
	opts, valErr := colabOneValidateStrictModelDeployOptions(payload, fallback)
	if valErr != nil {
		c.mu.Unlock()
		return nil, valErr
	}
	c.modelDeployOptions[mid] = deepCopyMap(opts)
	if c.lastModelDeploy != nil && asString(c.lastModelDeploy["model_id"]) == mid {
		for _, k := range []string{"context_length", "temperature", "engine", "speculative_mode", "kv_cache_mode", "parallel_slots"} {
			c.lastModelDeploy[k] = opts[k]
		}
	}
	label := asTrimmedString(spec["name"])
	if label == "" {
		label = mid
	}
	c.mu.Unlock()

	if err := c.saveLibrary(); err != nil {
		return nil, fmt.Errorf("保存模型运行配置失败：%w", err)
	}
	c.log("已保存模型运行配置："+label, "模型", "info")
	return map[string]any{
		"ok":      true,
		"id":      mid,
		"options": deepCopyMap(opts),
	}, nil
}
