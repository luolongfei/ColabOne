package controller

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestShareFashionCleanupRejectsUnsafeDirectoryAndCanRetry(t *testing.T) {
	ctrl, _, _ := newLiveStudioTestController(t, nil)
	dir := ctrl.fashionModelsDirForScope(testShareIDA)
	idx := &colabOneFashionModelsIndex{Version: 1, Models: map[string]*ColabOneFashionModelRecord{"m_kept": {ID: "m_kept"}}}
	ctrl.shareFashionModels = map[string]*colabOneFashionModelsIndex{testShareIDA: idx}
	if err := os.MkdirAll(filepath.Dir(dir), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(dir, []byte("unexpected regular file"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := ctrl.cleanupShareFashionModels(testShareIDA); err == nil {
		t.Fatal("unsafe directory was treated as successful cleanup")
	}
	if ctrl.shareFashionModels[testShareIDA] != idx {
		t.Fatal("failed cleanup discarded the in-memory index")
	}
	if _, err := os.Stat(dir); err != nil {
		t.Fatalf("unsafe target was removed: %v", err)
	}
	if err := os.Remove(dir); err != nil {
		t.Fatal(err)
	}
	if err := ctrl.cleanupShareFashionModels(testShareIDA); err != nil {
		t.Fatalf("missing library should be considered cleaned: %v", err)
	}
	if _, exists := ctrl.shareFashionModels[testShareIDA]; exists {
		t.Fatal("successful cleanup retained the index")
	}
	if err := ctrl.cleanupShareFashionModels("../escape"); err == nil {
		t.Fatal("invalid share identity must not succeed")
	}
}

func TestShareFashionCleanupPropagatesRemovalFailureAndCanRetry(t *testing.T) {
	if runtime.GOOS == "windows" || os.Geteuid() == 0 {
		t.Skip("requires Unix directory permission enforcement")
	}
	ctrl, _, _ := newLiveStudioTestController(t, nil)
	dir := ctrl.fashionModelsDirForScope(testShareIDA)
	idx := &colabOneFashionModelsIndex{Version: 1, Models: map[string]*ColabOneFashionModelRecord{"m_kept": {ID: "m_kept"}}}
	ctrl.shareFashionModels = map[string]*colabOneFashionModelsIndex{testShareIDA: idx}
	if err := os.MkdirAll(dir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "model.png"), []byte("retained model"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(dir, 0500); err != nil {
		t.Fatal(err)
	}
	defer os.Chmod(dir, 0700)
	if err := ctrl.cleanupShareFashionModels(testShareIDA); err == nil {
		t.Fatal("failed filesystem removal was reported as success")
	}
	if ctrl.shareFashionModels[testShareIDA] != idx {
		t.Fatal("failed filesystem removal discarded the index")
	}
	if err := os.Chmod(dir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := ctrl.cleanupShareFashionModels(testShareIDA); err != nil {
		t.Fatalf("retry failed after fixing directory permissions: %v", err)
	}
	if _, err := os.Stat(dir); !os.IsNotExist(err) {
		t.Fatalf("successful retry left the library on disk: %v", err)
	}
	if _, exists := ctrl.shareFashionModels[testShareIDA]; exists {
		t.Fatal("successful retry retained the index")
	}
}
