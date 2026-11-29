package controller

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"github.com/luolongfei/ColabOne/console/internal/migration"
)

func colabOneMigrationAIProfile(key string) map[string]any {
	return map[string]any{"openai": map[string]any{
		"provider_id": "openai", "base_url": "https://api.example.com/v1",
		"api_key": key, "text_model": "test-text", "image_model": "test-image",
	}}
}

func TestControllerMigrationAIProvidersEncryptedRoundTrip(t *testing.T) {
	src := NewColabOneController(ColabOneControllerConfig{ConfigDir: t.TempDir(), Vault: NewColabOneMemoryVault()})
	defer src.Close()
	secret := "sk-ai-migration-roundtrip-123456789"
	for _, profile := range []map[string]any{
		asMap(colabOneMigrationAIProfile(secret)["openai"]),
		{"provider_id": "volcengine", "base_url": "http://127.0.0.1:18080/v1", "image_model": "local-image"},
	} {
		if _, err := src.handleAIProvidersSave(profile); err != nil {
			t.Fatal(err)
		}
	}
	payload, err := src.ExportMigrationPayload([]string{migration.ModuleCredentials}, "test", "linux", nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(payload.Credentials.AIProviders) != 2 {
		t.Fatal("export dropped AI provider profiles")
	}
	sealed, err := migration.SealPayloadWithParams(payload, "password123", migration.ColabOneMigrationKDFParams{Time: 1, MemoryKiB: 8192, Threads: 1})
	if err != nil {
		t.Fatal(err)
	}
	opened, err := migration.OpenPayload(sealed, "password123")
	if err != nil {
		t.Fatal(err)
	}
	// Exported nested maps must not alias the source vault's values.
	asMap(payload.Credentials.AIProviders["openai"])["api_key"] = "changed"
	if src.vaultAIProviderProfile("openai").APIKey != secret {
		t.Fatal("export mutated source vault by aliasing nested provider maps")
	}
	dstVault := NewColabOneMemoryVault()
	dst := NewColabOneController(ColabOneControllerConfig{ConfigDir: t.TempDir(), Vault: dstVault})
	defer dst.Close()
	if _, err := dst.ApplyMigrationPayload(context.Background(), opened, []string{migration.ModuleCredentials}); err != nil {
		t.Fatal(err)
	}
	if dst.vaultAIProviderProfile("openai").APIKey != secret || dst.vaultAIProviderProfile("volcengine").ImageModel != "local-image" {
		t.Fatal("import lost credentials or loopback provider configuration")
	}
	summary := asMap(dst.Snapshot()["ai_providers"])
	if !asBool(asMap(summary["openai"])["configured"]) || !asBool(asMap(summary["volcengine"])["configured"]) {
		t.Fatal("import did not refresh provider availability")
	}
	encoded, _ := json.Marshal(summary)
	if strings.Contains(string(encoded), secret) {
		t.Fatal("snapshot exposed imported API key")
	}
	// Credentials-module replacement also removes providers absent from the archive.
	opened.Credentials.AIProviders = nil
	if _, err := dst.ApplyMigrationPayload(context.Background(), opened, []string{migration.ModuleCredentials}); err != nil {
		t.Fatal(err)
	}
	if _, ok := dstVault.Get(colabOneVaultAIProvidersKey); ok {
		t.Fatal("empty credentials migration did not clear previous AI providers")
	}
	if asBool(asMap(asMap(dst.Snapshot()["ai_providers"])["openai"])["configured"]) {
		t.Fatal("snapshot retained stale provider configuration after replacement")
	}
}

func TestControllerMigrationAIProvidersValidateBeforeMutation(t *testing.T) {
	vault := NewColabOneMemoryVault()
	oldProviders := colabOneMigrationAIProfile("sk-original-123456789")
	_ = vault.Set(colabOneVaultAIProvidersKey, oldProviders)
	_ = vault.Set("hf", "hf_originalSecret12345")
	ctrl := NewColabOneController(ColabOneControllerConfig{ConfigDir: t.TempDir(), Vault: vault})
	defer ctrl.Close()
	for _, baseURL := range []string{"https://169.254.169.254/v1", "https://10.0.0.1/v1", "http://api.example.com/v1", "https://user:secret@api.example.com/v1"} {
		profiles := colabOneMigrationAIProfile("sk-new-secret-123456789")
		asMap(profiles["openai"])["base_url"] = baseURL
		payload := &migration.ColabOneMigrationPayload{
			SchemaVersion:   migration.COLABONE_MIGRATION_SCHEMA_VERSION,
			IncludedModules: []string{migration.ModuleCredentials},
			Credentials:     &migration.ColabOneMigrationCredentialsData{HFToken: "hf_replacementSecret12345", AIProviders: profiles},
		}
		if _, err := ctrl.ApplyMigrationPayload(context.Background(), payload, payload.IncludedModules); err == nil {
			t.Fatal("invalid provider URL was accepted")
		}
		gotProviders, _ := vault.Get(colabOneVaultAIProvidersKey)
		gotHF, _ := vault.Get("hf")
		if !reflect.DeepEqual(gotProviders, oldProviders) || gotHF != "hf_originalSecret12345" {
			t.Fatal("invalid provider mutated credentials before validation completed")
		}
	}
}

func TestControllerMigrationAIProvidersRollback(t *testing.T) {
	for _, hadPrevious := range []bool{false, true} {
		t.Run(map[bool]string{false: "new-profile", true: "existing-profile"}[hadPrevious], func(t *testing.T) {
			dir := t.TempDir()
			vault := NewColabOneMemoryVault()
			oldProviders := colabOneMigrationAIProfile("sk-original-123456789")
			if hadPrevious {
				_ = vault.Set(colabOneVaultAIProvidersKey, oldProviders)
			}
			ctrl := NewColabOneController(ColabOneControllerConfig{ConfigDir: dir, Vault: vault})
			defer ctrl.Close()
			if err := os.MkdirAll(filepath.Join(dir, "settings.json", "blocker"), 0o700); err != nil {
				t.Fatal(err)
			}
			payload := &migration.ColabOneMigrationPayload{
				SchemaVersion:   migration.COLABONE_MIGRATION_SCHEMA_VERSION,
				IncludedModules: []string{migration.ModuleCredentials, migration.ModuleSettings},
				Credentials:     &migration.ColabOneMigrationCredentialsData{AIProviders: colabOneMigrationAIProfile("sk-replacement-123456789")},
				Settings:        &migration.ColabOneMigrationSettingsData{Controller: map[string]any{"gpu": "L4"}},
			}
			if _, err := ctrl.ApplyMigrationPayload(context.Background(), payload, payload.IncludedModules); err == nil {
				t.Fatal("expected blocked settings write to fail")
			}
			got, exists := vault.Get(colabOneVaultAIProvidersKey)
			if exists != hadPrevious || (exists && !reflect.DeepEqual(got, oldProviders)) {
				t.Fatal("rollback did not restore the prior provider vault state")
			}
		})
	}

	t.Run("vault-write-failure", func(t *testing.T) {
		inner := NewColabOneMemoryVault()
		_ = inner.Set("hf", "hf_originalSecret12345")
		vault := newHookVault(inner)
		vault.setFn = func(key string, value any) (error, bool) {
			if key == colabOneVaultAIProvidersKey {
				return errors.New("simulated vault write failure"), true
			}
			return nil, false
		}
		ctrl := NewColabOneController(ColabOneControllerConfig{ConfigDir: t.TempDir(), Vault: vault})
		defer ctrl.Close()
		payload := &migration.ColabOneMigrationPayload{
			SchemaVersion:   migration.COLABONE_MIGRATION_SCHEMA_VERSION,
			IncludedModules: []string{migration.ModuleCredentials},
			Credentials:     &migration.ColabOneMigrationCredentialsData{HFToken: "hf_replacementSecret12345", AIProviders: colabOneMigrationAIProfile("sk-replacement-123456789")},
		}
		if _, err := ctrl.ApplyMigrationPayload(context.Background(), payload, payload.IncludedModules); err == nil {
			t.Fatal("expected AI provider vault write to fail")
		}
		if got, _ := inner.Get("hf"); got != "hf_originalSecret12345" {
			t.Fatal("AI provider write failure did not roll back earlier credential writes")
		}
	})
}
