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
}
