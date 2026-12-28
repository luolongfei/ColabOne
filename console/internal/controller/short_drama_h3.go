package controller

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"maps"
	"strings"
	"time"
)

const (
	colabOneDramaWorkflow     = "short-drama-h3"
	colabOneDramaH3Vault      = "minimax_h3"
	colabOneDramaHDCapability = "comfyui_short_drama_1080p"
	colabOneDramaHDUpgrade    = "当前实例尚不支持短剧 1080P 成片，请先热更新远端服务"
	colabOneDramaOwnerOnly    = "MiniMax 官方高清再生成仅支持机主在本机桌面端确认并提交"
)

// A fee confirmation is for one exact cut, input set and host runtime. Never
// persist a grant in settings, snapshots, episode JSON or run provenance.
type colabOneDramaH3Grant struct {
	token    string
	endpoint string
	digest   [sha256.Size]byte
	expires  time.Time
}

func colabOneDramaDigest(episode string, inputs map[string]any) ([sha256.Size]byte, error) {
	if inputs == nil {
		inputs = map[string]any{}
	}
	payload, err := json.Marshal([]any{episode, inputs})
	if err != nil {
		return [sha256.Size]byte{}, errors.New("短剧素材清单无效")
	}
	return sha256.Sum256(payload), nil
}

func colabOneDramaShared(payload map[string]any) bool {
	_, ep := payload["_share_endpoint"]
	_, share := payload["_share_id"]
	_, meta := asMap(payload["_run_meta"])["_share_id"]
	return ep || share || meta || asBool(payload["skip_auto_release"])
}

func colabOneDramaValidKey(key string) bool {
	if key == "" || len(key) > 512 {
		return false
	}
	for _, ch := range key {
		if ch < 33 || ch > 126 {
			return false
		}
	}
	return true
}

func (c *ColabOneController) dramaH3CredentialsLocked() (string, string) {
	raw, _ := c.vault.Get(colabOneDramaH3Vault)
	cfg := asMap(raw)
	key, _ := cfg["api_key"].(string)
	region, _ := cfg["region"].(string)
	if !colabOneDramaValidKey(key) || (region != "cn" && region != "global") {
		return "", "cn"
	}
	return key, region
}

func (c *ColabOneController) dramaH3Endpoint() (string, error) {
	sessions := c.vaultSessions()
	c.mu.Lock()
	defer c.mu.Unlock()
	ep := c.activeEndpointFromLocked(sessions)
	rt := asMap(c.data["runtime"])
	if ep == "" || asString(rt["id"]) != ep || asString(rt["state"]) != "ready" {
		return "", errors.New("请先连接机主自己的 Colab 实例")
	}
	if !runtimeSupportsCapability(rt, colabOneDramaHDCapability) {
		return "", errors.New(colabOneDramaHDUpgrade)
	}
	return ep, nil
}

func (c *ColabOneController) dramaH3Command(action string, payload map[string]any) (any, error) {
	if colabOneDramaShared(payload) {
		return nil, errors.New(colabOneDramaOwnerOnly)
	}
	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()
	if action == "short_drama.h3_configure" {
		region, _ := payload["region"].(string)
		key, ok := payload["api_key"].(string)
		if !ok || (key != "" && !colabOneDramaValidKey(key)) {
			return nil, errors.New("MiniMax API Key 格式无效，请去掉空格或换行")
		}
		if region != "cn" && region != "global" {
			return nil, errors.New("请选择 MiniMax 中国站或国际站")
		}
		c.h3Grant = colabOneDramaH3Grant{}
		var err error
		if key == "" {
			err = c.vault.Delete(colabOneDramaH3Vault)
		} else {
			err = c.vault.Set(colabOneDramaH3Vault, map[string]any{"api_key": key, "region": region})
		}
		if err != nil {
			return nil, errors.New("无法更新本机的 MiniMax 密钥，请检查系统凭据存储")
		}
	}
	key, region := c.dramaH3CredentialsLocked()
	if action != "short_drama.h3_authorize" {
		return map[string]any{"configured": key != "", "region": region}, nil
	}
	if key == "" {
		return nil, errors.New("请先在本机设置 MiniMax API Key")
	}
	episode, _ := payload["episode_json"].(string)
	delivery, err := colabOneDramaDelivery(episode)
	if err != nil || delivery != "h3_1080" {
		return nil, errors.New("请先确认本次 MiniMax 官方高清再生成费用")
	}
	ep, err := c.dramaH3Endpoint()
	if err != nil {
		return nil, err
	}
	digest, err := colabOneDramaDigest(episode, asMap(payload["inputs"]))
	if err != nil {
		return nil, err
	}
	c.h3Grant = colabOneDramaH3Grant{token: rand.Text(), endpoint: ep, digest: digest, expires: time.Now().Add(2 * time.Minute)}
	return map[string]any{"authorization": c.h3Grant.token}, nil
}

// Reject credentials in caller-controlled maps before normalizing or saving
// the request. Only the final, transient transport map may contain these keys.
func colabOneDramaReservedFields(m map[string]any) bool {
	for k := range m {
		name := strings.ToLower(strings.TrimSpace(k[strings.LastIndexByte(k, '.')+1:]))
		switch name {
		case "minimax_api_key", "minimax_region", "_h3_authorization":
			return true
		}
	}
	return false
}

func colabOneDramaDelivery(raw string) (string, error) {
	if raw == "" {
		return "", nil
	}
	var episode map[string]any
	if json.Unmarshal([]byte(raw), &episode) != nil || episode == nil || colabOneDramaReservedFields(episode) {
		return "", errors.New("短剧分镜数据无效，请重新提交")
	}
	delivery, ok := episode["delivery"].(string)
	if _, exists := episode["delivery"]; exists && !ok {
		return "", errors.New("短剧成片方式无效")
	}
	confirmed, ok := episode["h3_confirmed"].(bool)
	if _, exists := episode["h3_confirmed"]; exists && !ok {
		return "", errors.New("付费确认格式无效")
	}
	if delivery != "h3_1080" && confirmed {
		return "", errors.New("仅官方高清再生成需要付费确认")
	}
	switch delivery {
	case "":
	case "h3_1080", "sr1080":
		if episode["quality"] != "final" {
			return "", errors.New("1080P 仅支持正式成片")
		}
		if delivery == "h3_1080" && !confirmed {
			return "", errors.New("请先确认本次 MiniMax 官方高清再生成费用")
		}
		if delivery == "h3_1080" {
			if subs := asMap(episode["subtitles"]); asBool(subs["repackage_only"]) {
				return "", errors.New("仅重压字幕不会提交官方付费再生成，请使用初剪或 Colab 正式版")
			}
			shots, _ := episode["shots"].([]any)
			for _, rawShot := range shots {
				shot := asMap(rawShot)
				if asBool(shot["continue_previous"]) {
					return "", errors.New("官方再生成不支持自动接续上镜，请选用 Colab 正式版或超分")
				}
				if sheets, _ := shot["motion_sheets"].([]any); len(sheets) > 0 || shot["motion_video"] != nil {
					return "", errors.New("官方再生成不支持独立运动参考，请选用 Colab 正式版或超分")
				}
			}
		}
	default:
		return "", errors.New("短剧成片方式无效")
	}
	return delivery, nil
}

func colabOneDramaRunDelivery(req map[string]any) (string, error) {
	overrides := asMap(req["overrides"])
	if colabOneDramaReservedFields(req) || colabOneDramaReservedFields(overrides) ||
		colabOneDramaReservedFields(asMap(req["inputs"])) || colabOneDramaReservedFields(asMap(req["_run_meta"])) {
		return "", errors.New(colabOneDramaOwnerOnly)
	}
	if req["workflow_id"] != colabOneDramaWorkflow {
		return "", nil
	}
	raw, _ := overrides["pipeline.episode_json"].(string)
	delivery, err := colabOneDramaDelivery(raw)
	if delivery == "h3_1080" && len(overrides) != 1 {
		return "", errors.New("官方高清再生成仅支持已确认的短剧分镜")
	}
	return delivery, err
}

func (c *ColabOneController) consumeDramaH3Grant(req map[string]any, token string) (map[string]any, string, error) {
	digest, err := colabOneDramaDigest(asString(asMap(req["overrides"])["pipeline.episode_json"]), asMap(req["inputs"]))
	if err != nil {
		return nil, "", err
	}
	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()
	grant := c.h3Grant
	if token == "" || token != grant.token {
		return nil, "", errors.New("请在短剧片场重新确认本次官方高清再生成费用")
	}
	c.h3Grant = colabOneDramaH3Grant{}
	ep, err := c.dramaH3Endpoint()
	if err != nil {
		return nil, "", err
	}
	if ep != grant.endpoint || digest != grant.digest || !time.Now().Before(grant.expires) {
		return nil, "", errors.New("实例、分镜或素材已更改，或确认已过期，请重新确认费用")
	}
	key, region := c.dramaH3CredentialsLocked()
	if key == "" {
		return nil, "", errors.New("请先在本机设置 MiniMax API Key")
	}
	wire := maps.Clone(req)
	wire["minimax_api_key"] = key
	wire["minimax_region"] = region
	return wire, ep, nil
}

// Never forward untrusted error/response bodies from a credentialed submit.
// The desktop only needs an acknowledgement. Polling supplies task details.
func (c *ColabOneController) runDramaH3(ctx context.Context, wire map[string]any, ep string) (any, error) {
	res, err := c.remote(ctx, "POST", "comfyui/run", wire, ep, 0)
	m := asMap(res)
	id, _ := m["id"].(string)
	if id == "" {
		id, _ = asMap(m["task"])["id"].(string)
	}
	if err != nil || id == "" || strings.Contains(id, asString(wire["minimax_api_key"])) {
		return nil, errors.New("未能确认官方高清再生成任务是否提交成功，请先查看任务队列，避免重复付费")
	}
	state := "running"
	if m["state"] == "queued" {
		state = "queued"
	}
	return map[string]any{"id": id, "state": state}, nil
}
