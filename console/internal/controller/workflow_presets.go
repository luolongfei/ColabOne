package controller

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"
	"unicode/utf8"
)

const (
	colabOneWorkflowPresetsFilename     = "workflow-presets.json"
	colabOneShareWorkflowPresetsDirName = "share-workflow-presets"
	colabOneWorkflowPresetsVersion      = 1
	colabOneMaxWorkflowPresetsPerScope  = 100
	colabOneMaxWorkflowPresetNameRunes  = 80
	colabOneMaxWorkflowPresetNoteRunes  = 200
	colabOneMaxWorkflowPresetConfigSize = 256 * 1024
)

// ColabOneWorkflowPreset stores a reusable sanitized workflow configuration template.
type ColabOneWorkflowPreset struct {
	ID           string                  `json:"id"`
	Name         string                  `json:"name"`
	Note         string                  `json:"note,omitempty"`
	WorkflowID   string                  `json:"workflow_id"`
	WorkflowName string                  `json:"workflow_name,omitempty"`
	Config       ColabOneOutputRunConfig `json:"config"`
	CreatedAt    int64                   `json:"created_at"`
	UpdatedAt    int64                   `json:"updated_at"`
}

type colabOneWorkflowPresetsFile struct {
	Version int                      `json:"version"`
	Presets []ColabOneWorkflowPreset `json:"presets"`
}

func generateWorkflowPresetID() string {
	var raw [8]byte
	if _, err := rand.Read(raw[:]); err == nil {
		return "preset_" + hex.EncodeToString(raw[:])
	}
	return fmt.Sprintf("preset_%x", time.Now().UnixNano())
}

func (c *ColabOneController) workflowPresetsPathForScope(shareID string) string {
	dir := strings.TrimSpace(c.directory)
	if dir == "" {
		return ""
	}
	if shareID == "" {
		return filepath.Join(dir, colabOneWorkflowPresetsFilename)
	}
	return filepath.Join(dir, colabOneShareWorkflowPresetsDirName, shareID+".json")
}

func (c *ColabOneController) loadWorkflowPresetsLocked(shareID string) []ColabOneWorkflowPreset {
	path := c.workflowPresetsPathForScope(shareID)
	if path == "" || !isSafeCacheDir(c.directory) {
		return []ColabOneWorkflowPreset{}
	}
	raw, _, err := readRegularFileBounded(path, 8*1024*1024)
	if err != nil || len(raw) == 0 {
		return []ColabOneWorkflowPreset{}
	}
	var loaded colabOneWorkflowPresetsFile
	if json.Unmarshal(raw, &loaded) != nil {
		return []ColabOneWorkflowPreset{}
	}
	out := make([]ColabOneWorkflowPreset, 0, len(loaded.Presets))
	seen := make(map[string]bool, len(loaded.Presets))
	for _, p := range loaded.Presets {
		pid := strings.TrimSpace(p.ID)
		wfID := strings.TrimSpace(p.WorkflowID)
		name := strings.TrimSpace(p.Name)
		if pid == "" || wfID == "" || name == "" || seen[pid] {
			continue
		}
		seen[pid] = true
		p.ID = pid
		p.WorkflowID = wfID
		p.Name = name
		p.Config = sanitizeRunConfig(p.Config)
		if p.Config.WorkflowID == "" {
			p.Config.WorkflowID = wfID
		}
		out = append(out, p)
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].UpdatedAt != out[j].UpdatedAt {
			return out[i].UpdatedAt > out[j].UpdatedAt
		}
		return out[i].ID < out[j].ID
	})
	return out
}

func (c *ColabOneController) saveWorkflowPresetsLocked(shareID string, presets []ColabOneWorkflowPreset) error {
	path := c.workflowPresetsPathForScope(shareID)
	if path == "" {
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	return AtomicJSON(path, colabOneWorkflowPresetsFile{
		Version: colabOneWorkflowPresetsVersion,
		Presets: presets,
	})
}

func (c *ColabOneController) handleWorkflowPresetsList(payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	filterWfID := asTrimmedString(payload["workflow_id"])

	c.workflowPresetsMu.Lock()
	presets := c.loadWorkflowPresetsLocked(shareID)
	c.workflowPresetsMu.Unlock()

	if filterWfID != "" {
		filtered := make([]ColabOneWorkflowPreset, 0, len(presets))
		for _, p := range presets {
			if p.WorkflowID == filterWfID {
				filtered = append(filtered, p)
			}
		}
		presets = filtered
	}
	return map[string]any{"presets": presets}, nil
}

func (c *ColabOneController) handleWorkflowPresetsSave(payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	name := strings.TrimSpace(asString(payload["name"]))
	if name == "" {
		return nil, errors.New("模板名称不能为空")
	}
	if utf8.RuneCountInString(name) > colabOneMaxWorkflowPresetNameRunes {
		return nil, fmt.Errorf("模板名称不能超过 %d 个字符", colabOneMaxWorkflowPresetNameRunes)
	}
	note := strings.TrimSpace(asString(payload["note"]))
	if utf8.RuneCountInString(note) > colabOneMaxWorkflowPresetNoteRunes {
		return nil, fmt.Errorf("模板备注不能超过 %d 个字符", colabOneMaxWorkflowPresetNoteRunes)
	}
	wfID := asTrimmedString(payload["workflow_id"])
	if wfID == "" {
		return nil, errors.New("缺少所属工作流 ID")
	}
	wfName := asTrimmedString(payload["workflow_name"])

	cfgMap := asMap(payload["config"])
	cfg, ok := runConfigFromMap(cfgMap)
	if !ok {
		cfg = ColabOneOutputRunConfig{
			SchemaVersion: 1,
			WorkflowID:    wfID,
			WorkflowName:  wfName,
		}
	}
	cfg.WorkflowID = wfID
	if wfName != "" && cfg.WorkflowName == "" {
		cfg.WorkflowName = wfName
	}
	cfg = sanitizeRunConfig(cfg)
	if encoded, encErr := json.Marshal(cfg); encErr != nil || len(encoded) > colabOneMaxWorkflowPresetConfigSize {
		return nil, errors.New("模板配置内容超出大小限制")
	}

	reqID := asTrimmedString(payload["id"])
	nowUnix := time.Now().Unix()

	c.workflowPresetsMu.Lock()
	defer c.workflowPresetsMu.Unlock()

	presets := c.loadWorkflowPresetsLocked(shareID)
	var saved ColabOneWorkflowPreset
	updatedIdx := -1
	if reqID != "" {
		for i, existing := range presets {
			if existing.ID == reqID {
				updatedIdx = i
				break
			}
		}
	}
	if updatedIdx >= 0 {
		saved = presets[updatedIdx]
		saved.Name = name
		saved.Note = note
		saved.WorkflowID = wfID
		if wfName != "" {
			saved.WorkflowName = wfName
		}
		saved.Config = cfg
		saved.UpdatedAt = nowUnix
		presets[updatedIdx] = saved
	} else {
		if len(presets) >= colabOneMaxWorkflowPresetsPerScope {
			return nil, fmt.Errorf("配置模板数量已达上限（最多 %d 个），请先删除旧模板", colabOneMaxWorkflowPresetsPerScope)
		}
		saved = ColabOneWorkflowPreset{
			ID:           generateWorkflowPresetID(),
			Name:         name,
			Note:         note,
			WorkflowID:   wfID,
			WorkflowName: wfName,
			Config:       cfg,
			CreatedAt:    nowUnix,
			UpdatedAt:    nowUnix,
		}
		presets = append([]ColabOneWorkflowPreset{saved}, presets...)
	}

	sort.Slice(presets, func(i, j int) bool {
		if presets[i].UpdatedAt != presets[j].UpdatedAt {
			return presets[i].UpdatedAt > presets[j].UpdatedAt
		}
		return presets[i].ID < presets[j].ID
	})
	if err := c.saveWorkflowPresetsLocked(shareID, presets); err != nil {
		return nil, err
	}
	return map[string]any{
		"preset":  saved,
		"presets": presets,
	}, nil
}

func (c *ColabOneController) handleWorkflowPresetsDelete(payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	presetID := asTrimmedString(payload["id"])
	if presetID == "" {
		return nil, errors.New("缺少要删除的模板 ID")
	}

	c.workflowPresetsMu.Lock()
	defer c.workflowPresetsMu.Unlock()

	presets := c.loadWorkflowPresetsLocked(shareID)
	next := make([]ColabOneWorkflowPreset, 0, len(presets))
	found := false
	for _, p := range presets {
		if p.ID == presetID {
			found = true
			continue
		}
		next = append(next, p)
	}
	if !found {
		return nil, errors.New("未找到对应的工作流配置模板")
	}
	if err := c.saveWorkflowPresetsLocked(shareID, next); err != nil {
		return nil, err
	}
	return map[string]any{
		"ok":      true,
		"presets": next,
	}, nil
}

func (c *ColabOneController) cleanupShareWorkflowPresets(shareID string) error {
	path := c.workflowPresetsPathForScope(shareID)
	if path == "" {
		return nil
	}
	c.workflowPresetsMu.Lock()
	defer c.workflowPresetsMu.Unlock()
	if err := os.Remove(path); err != nil && !os.IsNotExist(err) {
		return err
	}
	return nil
}
