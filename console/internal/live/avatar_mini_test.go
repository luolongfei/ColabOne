package live

import "testing"

func TestColabOneAvatarMiniStartContract(t *testing.T) {
	base := map[string]any{
		"visual_engine": "avatar_mini", "resolution": "480x864", "target_fps": 24,
		"avatar_mini_description": "A presenter in a blue shirt against a grey wall.",
	}
	if got, err := ValidateColabOneLiveStartConfig(base); err != nil || got["visual_engine"] != "avatar_mini" {
		t.Fatalf("valid experimental start: %v, %v", got, err)
	}
	for key, value := range map[string]any{"target_fps": 25, "resolution": "720x1280", "avatar_mini_description": " ", "personalive_enabled": true} {
		candidate := map[string]any{}
		for k, v := range base {
			candidate[k] = v
		}
		candidate[key] = value
		if _, err := ValidateColabOneLiveStartConfig(candidate); err == nil {
			t.Errorf("accepted incompatible Avatar-Mini %s", key)
		}
	}
	if got, err := ValidateColabOneLiveStartConfig(map[string]any{}); err != nil || got["visual_engine"] != "flashhead_lite" {
		t.Fatalf("default engine changed: %v, %v", got, err)
	}
	if got, err := ValidateColabOneLiveStartConfig(map[string]any{
		"visual_engine":           "flashhead_lite",
		"avatar_mini_description": "",
	}); err != nil {
		t.Fatalf("flashhead start with empty avatar_mini_description failed: %v", err)
	} else if _, exists := got["avatar_mini_description"]; exists {
		t.Fatalf("non-avatar_mini start must omit avatar_mini_description for older remotes, got %v", got)
	}
	if _, err := ValidateColabOneLiveStartConfig(map[string]any{
		"visual_engine":           "avatar_mini",
		"resolution":              "480x864",
		"target_fps":              24,
		"avatar_mini_description": "presenter\x00evil",
	}); err == nil {
		t.Errorf("accepted NUL byte in avatar_mini_description")
	}
}
