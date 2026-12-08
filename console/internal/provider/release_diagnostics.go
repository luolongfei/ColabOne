package provider

import (
	"encoding/json"
	"strings"
)

// colabOneReleaseRPCDetail records only policy scalars, never arbitrary RPC
// bodies, prompts, credentials, URLs, or model/task payloads.
func colabOneReleaseRPCDetail(path string, body, result any) string {
	path = strings.SplitN(strings.Trim(path, "/"), "?", 2)[0]
	var values map[string]any
	switch path {
	case "configure":
		values, _ = body.(map[string]any)
	case "snapshot", "status":
		values, _ = result.(map[string]any)
		if path == "snapshot" {
			values, _ = values["runtime"].(map[string]any)
		}
	default:
		return ""
	}
	if values == nil {
		return ""
	}
	detail := make(map[string]any)
	if path == "configure" {
		if reply, ok := result.(map[string]any); ok {
			if persisted, ok := reply["guard_config_persisted"].(bool); ok {
				detail["guard_config_persisted"] = persisted
			}
			switch serverTime := reply["server_time"].(type) {
			case float64, json.Number:
				detail["server_time"] = serverTime
			}
		}
	}
	for _, key := range []string{"deadline", "idle_minutes", "idle_countdown_seconds"} {
		if value, exists := values[key]; exists {
			switch value.(type) {
			case float64, float32, int, int64, json.Number:
				detail[key] = value
			}
		}
	}
	for key, allowed := range map[string]string{
		"release_mode":   "|idle|never|cu_limit|",
		"state":          "|ready|releasing|stopped|disconnected|",
		"release_reason": "|deadline|idle|workflow_sync|client_auto|client_manual|",
	} {
		if value, ok := values[key].(string); ok && value != "" && strings.Contains(allowed, "|"+value+"|") {
			detail[key] = value
		}
	}
	if idle, ok := values["idle"].(map[string]any); ok {
		for _, key := range []string{"server_time", "idle_seconds", "remaining_seconds"} {
			if value, exists := idle[key]; exists {
				switch value.(type) {
				case float64, int, int64, json.Number:
					detail[key] = value
				}
			}
		}
	}
	if path == "snapshot" || path == "status" {
		// ready describes the service, not Jupyter's execution_state. Retain
		// counts to correlate real background work with jupyter_activity samples.
		if tasks, ok := values["tasks"].([]any); ok {
			detail["tasks_running"] = colabOneRunningCount(tasks)
		}
		if api, ok := values["public_api"].(map[string]any); ok {
			if recent, ok := api["recent_requests"].([]any); ok {
				// This is a bounded recent history, not an authoritative total.
				detail["api_recent_running"] = colabOneRunningCount(recent)
			}
		}
	}
	if len(detail) == 0 {
		return ""
	}
	raw, err := json.Marshal(detail)
	if err != nil {
		return ""
	}
	return string(raw)
}

func colabOneRunningCount(items []any) int {
	count := 0
	for _, item := range items {
		if entry, ok := item.(map[string]any); ok && entry["state"] == "running" {
			count++
		}
	}
	return count
}
