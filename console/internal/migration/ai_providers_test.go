package migration

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"testing"
)

func TestAIProvidersMigrationRoundTripSummaryAndRedaction(t *testing.T) {
	secret := "sk-migration-ai-secret-1234567890"
	payload := &ColabOneMigrationPayload{
		SchemaVersion:   COLABONE_MIGRATION_SCHEMA_VERSION,
		IncludedModules: []string{ModuleCredentials},
		Credentials: &ColabOneMigrationCredentialsData{AIProviders: map[string]any{
			"openai": map[string]any{
				"provider_id": "openai", "base_url": "https://ai.example.com/v1",
				"api_key": secret, "text_model": "text-model", "image_model": "image-model",
			},
			"volcengine": map[string]any{
				"provider_id": "volcengine", "base_url": "http://127.0.0.1:18080/v1",
				"api_key": "", "image_model": "local-model",
			},
		}},
	}
	formatted := fmt.Sprintf("%v %+v %#v", payload.Credentials, payload.Credentials, payload.Credentials)
	if strings.Contains(formatted, secret) || strings.Contains(formatted, "ai.example.com") || !strings.Contains(formatted, "HasAIProviders:true") {
		t.Fatal("credential formatting failed to redact AI provider configuration")
	}
	sealed, err := SealPayloadWithParams(payload, "password123", testFastKDF())
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Contains(sealed, []byte(secret)) {
		t.Fatal("sealed migration exposed a provider key")
	}
	opened, err := OpenPayload(sealed, "password123")
	if err != nil {
		t.Fatal(err)
	}
	if opened.Credentials.AIProviders["openai"].(map[string]any)["api_key"] != secret {
		t.Fatal("AI provider key was lost during encrypted round trip")
	}
	summaries := BuildModuleSummaries(opened)
	found := false
	for _, summary := range summaries {
		if summary.ID == ModuleCredentials {
			found = summary.Included && summary.HasData && summary.Credentials != nil &&
				summary.Credentials.HasAIProviders && summary.Credentials.ConfiguredCount == 2
		}
	}
	if !found {
		t.Fatal("AI-only credentials must remain selectable")
	}
	raw, err := json.Marshal(summaries)
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Contains(raw, []byte(secret)) || bytes.Contains(raw, []byte("ai.example.com")) {
		t.Fatal("redacted migration summary exposed provider configuration")
	}
}

func TestAIProvidersMigrationRejectsMalformedProfiles(t *testing.T) {
	for _, providers := range []map[string]any{
		{"unknown": map[string]any{"api_key": "secret"}},
		{"openai": "secret"},
		{"openai": nil},
		{"openai": map[string]any{"api_key": 123}},
		{"openai": map[string]any{"unknown": "secret"}},
		{"openai": map[string]any{"provider_id": "volcengine"}},
	} {
		payload := &ColabOneMigrationPayload{
			SchemaVersion:   COLABONE_MIGRATION_SCHEMA_VERSION,
			IncludedModules: []string{ModuleCredentials},
			Credentials:     &ColabOneMigrationCredentialsData{AIProviders: providers},
		}
		if err := ValidatePayload(payload); !errors.Is(err, ErrCorruptPayload) {
			t.Fatalf("malformed provider schema was accepted: %v", err)
		}
	}
	legacy := samplePayload()
	if err := ValidatePayload(legacy); err != nil {
		t.Fatalf("legacy migration without AI providers must remain compatible: %v", err)
	}
}

func TestAIProvidersSummaryIgnoresProviderIDOnlyProfiles(t *testing.T) {
	creds := &ColabOneMigrationCredentialsData{
		AIProviders: map[string]any{
			"openai": map[string]any{
				"provider_id": "openai",
				"base_url":    "   ",
				"api_key":     "",
				"text_model":  "",
				"image_model": "\t",
			},
			"volcengine": map[string]any{
				"provider_id": "volcengine",
			},
		},
	}
	if strings.Contains(creds.String(), "HasAIProviders:true") {
		t.Fatalf("expected HasAIProviders:false for provider_id-only profiles, got %s", creds.String())
	}
	payload := &ColabOneMigrationPayload{
		SchemaVersion:   COLABONE_MIGRATION_SCHEMA_VERSION,
		IncludedModules: []string{ModuleCredentials},
		Credentials:     creds,
	}
	summaries := BuildModuleSummaries(payload)
	for _, s := range summaries {
		if s.ID == ModuleCredentials {
			if s.HasData || s.Credentials == nil || s.Credentials.HasAIProviders || s.Credentials.ConfiguredCount != 0 {
				t.Fatalf("provider_id-only AIProviders must not count as configured: %+v (creds=%+v)", s, s.Credentials)
			}
		}
	}
}
