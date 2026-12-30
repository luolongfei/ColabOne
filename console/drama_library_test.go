package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"image"
	"image/jpeg"
	"image/png"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func colabOneDramaTestPNG(t *testing.T, width int) []byte {
	t.Helper()
	var b bytes.Buffer
	if err := png.Encode(&b, image.NewRGBA(image.Rect(0, 0, width, 4))); err != nil {
		t.Fatal(err)
	}
	return b.Bytes()
}

func colabOneDramaTestWrite(t *testing.T, path string, data []byte) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, data, 0o600); err != nil {
		t.Fatal(err)
	}
}

func colabOneDramaTestSource(t *testing.T) (*ColabOneDesktop, string) {
	t.Helper()
	t.Setenv("COLABONE_CONFIG_DIR", t.TempDir())
	root := t.TempDir()
	d := &ColabOneDesktop{}
	d.dramaLibrary.pick = func(context.Context) (string, error) { return root, nil }
	return d, root
}

func TestColabOneDramaLibraryRefreshAndUnlink(t *testing.T) {
	d, root := colabOneDramaTestSource(t)
	ctx := t.Context()
	if c, err := d.DramaLibrary(ctx, "list"); err != nil || c.Linked || len(c.Roles) != 0 {
		t.Fatalf("new library = %+v, %v", c, err)
	}

	person := filepath.Join(root, "林墨")
	cover := colabOneDramaTestPNG(t, 4096)
	portrait := filepath.Join(person, "原始定妆", "肖像.png")
	colabOneDramaTestWrite(t, portrait, cover)
	colabOneDramaTestWrite(t, filepath.Join(person, "侧面.png"), colabOneDramaTestPNG(t, 7))
	colabOneDramaTestWrite(t, filepath.Join(person, "profile.json"), fmt.Appendf(nil, `{
		"name":"林墨","age":28,"heightCm":170,"notes":"蓝衣","personality":"安静",
		"cover":"原始定妆/肖像.png","photos":[{"path":"侧面.png"},{"path":"原始定妆/肖像.png","sha256":"%x"}]
	}`, sha256.Sum256(cover)))
	c, err := d.DramaLibrary(ctx, "pick")
	if err != nil || !c.Linked || len(c.Roles) != 1 {
		t.Fatalf("selected library = %+v, %v", c, err)
	}
	r := c.Roles[0]
	if r.Name != "林墨" || r.Age != 28 || r.Height != 170 || r.Notes != "蓝衣" || r.Personality != "安静" ||
		len(r.Photos) != 2 || r.Photos[0].Label != "原始定妆/肖像.png" || r.Photos[1].Label != "侧面.png" {
		t.Fatalf("metadata or cover order lost: %+v", r)
	}
	id := r.Photos[0].ID
	data, err := d.DramaLibraryPhoto(id)
	encoded, ok := strings.CutPrefix(data, "data:image/jpeg;base64,")
	if err != nil || !ok {
		t.Fatalf("expected JPEG preview, err = %v", err)
	}
	cfg, err := jpeg.DecodeConfig(base64.NewDecoder(base64.StdEncoding, strings.NewReader(encoded)))
	if err != nil || cfg.Width != 2048 || cfg.Height != 2 {
		t.Fatalf("resized preview = %+v, %v", cfg, err)
	}

	// Separate desktop instance can discover a new actor without a picker or project.
	d = &ColabOneDesktop{}
	newDir := filepath.Join(root, "阿阳")
	colabOneDramaTestWrite(t, filepath.Join(newDir, "正面.png"), colabOneDramaTestPNG(t, 8))
	colabOneDramaTestWrite(t, filepath.Join(newDir, "profile.json"), []byte(`{"name":"阿阳","photos":[{"path":"正面.png"}]}`))
	c, err = d.DramaLibrary(ctx, "list")

	if err != nil || len(c.Roles) != 2 {
		t.Fatalf("reopened library = %+v, %v", c, err)
	}
	roles := make(map[string]ColabOneDramaCatalogRole)
	for _, entry := range c.Roles {
		roles[entry.Name] = entry
	}
	if kept := roles[r.Name]; kept.ID != r.ID || len(kept.Photos) != 2 || kept.Photos[0].ID != id || len(roles["阿阳"].Photos) != 1 {
		t.Fatalf("expected the same photo IDs and an additional actor: %+v", c)
	}
	if _, err := d.DramaLibraryPhoto(id); err != nil {
		t.Fatal(err)
	}
	updated := colabOneDramaTestPNG(t, 32)
	colabOneDramaTestWrite(t, portrait, updated)
	if _, err := d.DramaLibraryPhoto(id); err == nil {
		t.Fatal("changed image was returned for an older photo ID")
	}
	c, err = d.DramaLibrary(ctx, "unlink")
	if err != nil || c.Linked || len(c.Roles) != 0 {
		t.Fatalf("unlinked library = %+v, %v", c, err)
	}
	if _, err := d.DramaLibraryPhoto(r.Photos[1].ID); err == nil {
		t.Fatal("photo from disconnected library still available")
	}
	if c, err := (&ColabOneDesktop{}).DramaLibrary(ctx, "list"); err != nil || c.Linked || len(c.Roles) != 0 {
		t.Fatalf("library was reconnected after restart: %+v, %v", c, err)
	}
	if b, err := os.ReadFile(portrait); err != nil || !bytes.Equal(b, updated) {
		t.Fatal("unlink changed the source image")
	}
}

func TestColabOneDramaLibraryFailedPickKeepsSelection(t *testing.T) {
	d, root := colabOneDramaTestSource(t)
	colabOneDramaTestWrite(t, filepath.Join(root, "actor.png"), colabOneDramaTestPNG(t, 8))
	colabOneDramaTestWrite(t, filepath.Join(root, "profile.json"), []byte(`{"name":"Alex","photos":[{"path":"actor.png"}]}`))
	c, err := d.DramaLibrary(t.Context(), "pick")
	if err != nil || len(c.Roles) != 1 || len(c.Roles[0].Photos) != 1 {
		t.Fatalf("single-actor folder = %+v, %v", c, err)
	}
	id := c.Roles[0].Photos[0].ID
	for _, tt := range []struct {
		name string
		path string
		err  error
	}{
		{"cancel", "", nil},
		{"picker error", "", errors.New("dialog failed")},
		{"relative", "actor", nil},
		{"empty", t.TempDir(), nil},
		{"missing", filepath.Join(t.TempDir(), "gone"), nil},
	} {
		t.Run(tt.name, func(t *testing.T) {
			d.dramaLibrary.pick = func(context.Context) (string, error) { return tt.path, tt.err }
			c, err := d.DramaLibrary(t.Context(), "pick")
			cancelled := tt.name == "cancel"
			if c.Cancelled != cancelled || (err == nil) != cancelled {
				t.Fatalf("selection = %+v, %v", c, err)
			}
			if _, err := d.DramaLibraryPhoto(id); err != nil {
				t.Fatalf("lost previous selection: %v", err)
			}
			c, err = (&ColabOneDesktop{}).DramaLibrary(t.Context(), "list")
			if err != nil || len(c.Roles) != 1 || c.Roles[0].Name != "Alex" {
				t.Fatalf("lost saved selection: %+v, %v", c, err)
			}
		})
	}
}

func TestColabOneDramaLibraryFailedSaveDoesNotPublishNewSource(t *testing.T) {
	d, root := colabOneDramaTestSource(t)
	colabOneDramaTestWrite(t, filepath.Join(root, "actor.png"), colabOneDramaTestPNG(t, 8))
	colabOneDramaTestWrite(t, filepath.Join(root, "profile.json"), []byte(`{"name":"Alex","photos":[{"path":"actor.png"}]}`))
	// Use a file as the parent path so this fails even under an elevated test account.
	blocked := filepath.Join(t.TempDir(), "file")
	colabOneDramaTestWrite(t, blocked, []byte("no directory"))
	t.Setenv("COLABONE_CONFIG_DIR", blocked)
	if _, err := d.DramaLibrary(t.Context(), "pick"); err == nil {
		t.Fatal("expected config write error")
	}
	if d.dramaLibrary.directory != "" || len(d.dramaLibrary.files) != 0 {
		t.Fatal("uncommitted directory was published")
	}
}

func TestColabOneDramaLibraryRejectsInvalidManifests(t *testing.T) {
	d, root := colabOneDramaTestSource(t)
	colabOneDramaTestWrite(t, filepath.Join(root, "valid", "actor.png"), colabOneDramaTestPNG(t, 8))
	colabOneDramaTestWrite(t, filepath.Join(root, "valid", "profile.json"), []byte(`{"name":"Alex","photos":[{"path":"actor.png"}]}`))
	bad := []string{"../valid/actor.png", `..\valid\actor.png`, "/tmp/picture.png", "C:/picture.png", "photo.txt"}
	for i, path := range bad {
		body, err := json.Marshal(map[string]any{"name": "invalid", "photos": []map[string]string{{"path": path, "sha256": strings.Repeat("1", 64)}}})
		if err != nil {
			t.Fatal(err)
		}
		colabOneDramaTestWrite(t, filepath.Join(root, fmt.Sprint(i), "profile.json"), body)
	}
	colabOneDramaTestWrite(t, filepath.Join(root, "bad-hash", "profile.json"), []byte(`{"name":"broken","photos":[{"path":"actor.png","sha256":"oops"}]}`))
	c, err := d.DramaLibrary(t.Context(), "pick")
	if err != nil || len(c.Roles) != 1 || c.Roles[0].Name != "Alex" || c.Skipped != len(bad)+1 {
		t.Fatalf("invalid profiles should be isolated: %+v, %v", c, err)
	}
	for _, key := range []string{"valid/actor.png", filepath.Join(root, "valid", "actor.png"), "unknown"} {
		if _, err := d.DramaLibraryPhoto(key); err == nil {
			t.Fatalf("accepted non-catalog ID %q", key)
		}
	}
}

func TestColabOneDramaLibraryPhotoCannotFollowEscapingSymlink(t *testing.T) {
	d, root := colabOneDramaTestSource(t)
	original := filepath.Join(root, "actor.png")
	colabOneDramaTestWrite(t, original, colabOneDramaTestPNG(t, 8))
	colabOneDramaTestWrite(t, filepath.Join(root, "profile.json"), []byte(`{"name":"Alex","photos":[{"path":"actor.png"}]}`))
	c, err := d.DramaLibrary(t.Context(), "pick")
	if err != nil || len(c.Roles) != 1 {
		t.Fatalf("selected library = %+v, %v", c, err)
	}
	// Keep the bytes identical so the hash check alone would pass.
	outside := filepath.Join(t.TempDir(), "outside.png")
	if err := os.Rename(original, outside); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(outside, original); err != nil {
		t.Skipf("symlinks unavailable: %v", err)
	}
	if _, err := d.DramaLibraryPhoto(c.Roles[0].Photos[0].ID); err == nil {
		t.Fatal("photo link escaped the library")
	}
}

func TestColabOneDramaLibraryDeleteRole(t *testing.T) {
	d, root := colabOneDramaTestSource(t)
	ctx := t.Context()
	linDir := filepath.Join(root, "林知雨")
	xuDir := filepath.Join(root, "许听澜")
	colabOneDramaTestWrite(t, filepath.Join(linDir, "正面.png"), colabOneDramaTestPNG(t, 16))
	colabOneDramaTestWrite(t, filepath.Join(linDir, "profile.json"), []byte(`{"name":"林知雨","photos":[{"path":"正面.png"}]}`))
	colabOneDramaTestWrite(t, filepath.Join(xuDir, "正面.png"), colabOneDramaTestPNG(t, 16))
	colabOneDramaTestWrite(t, filepath.Join(xuDir, "profile.json"), []byte(`{"name":"许听澜","photos":[{"path":"正面.png"}]}`))

	c, err := d.DramaLibrary(ctx, "pick")
	if err != nil || len(c.Roles) != 2 {
		t.Fatalf("picked library = %+v, %v", c, err)
	}
	byName := make(map[string]ColabOneDramaCatalogRole)
	for _, r := range c.Roles {
		if !r.CanDelete {
			t.Fatalf("expected subdirectory role %q to be deletable", r.Name)
		}
		byName[r.Name] = r
	}
	lin := byName["林知雨"]
	xu := byName["许听澜"]

	// Non-native caller must be rejected by the public binding.
	if _, err := d.DeleteDramaLibraryRole(ctx, lin.ID); err == nil {
		t.Fatal("non-native caller deleted a linked library role")
	}
	if _, err := os.Stat(linDir); err != nil {
		t.Fatalf("rejected delete modified disk: %v", err)
	}

	// Reject arbitrary paths and unknown IDs.
	for _, bad := range []string{"", ".", "..", "林知雨", "../林知雨", "unknown"} {
		if _, err := d.deleteDramaLibraryRole(ctx, bad); err == nil {
			t.Fatalf("accepted invalid delete target %q", bad)
		}
	}

	// Authorized deletion removes only the confirmed role subdirectory and refreshes catalog.
	updated, err := d.deleteDramaLibraryRole(ctx, lin.ID)
	if err != nil || !updated.Linked || len(updated.Roles) != 1 || updated.Roles[0].ID != xu.ID {
		t.Fatalf("after delete = %+v, %v", updated, err)
	}
	if _, err := os.Stat(linDir); !os.IsNotExist(err) {
		t.Fatalf("deleted role dir still exists: %v", err)
	}
	if _, err := os.Stat(xuDir); err != nil {
		t.Fatalf("sibling role dir disappeared: %v", err)
	}
	if _, err := d.DramaLibraryPhoto(lin.Photos[0].ID); err == nil {
		t.Fatal("deleted role photo still resolved")
	}
	if _, err := d.DramaLibraryPhoto(xu.Photos[0].ID); err != nil {
		t.Fatalf("sibling role photo failed: %v", err)
	}
}

func TestColabOneDramaLibraryDeleteRejectsRootSymlinkAndChangedProfile(t *testing.T) {
	// 1. Single-actor root folder cannot be deleted on disk.
	d, root := colabOneDramaTestSource(t)
	ctx := t.Context()
	colabOneDramaTestWrite(t, filepath.Join(root, "actor.png"), colabOneDramaTestPNG(t, 8))
	colabOneDramaTestWrite(t, filepath.Join(root, "profile.json"), []byte(`{"name":"Alex","photos":[{"path":"actor.png"}]}`))
	c, err := d.DramaLibrary(ctx, "pick")
	if err != nil || len(c.Roles) != 1 || c.Roles[0].CanDelete {
		t.Fatalf("single-actor root should not be deletable: %+v, %v", c, err)
	}
	if _, err := d.deleteDramaLibraryRole(ctx, c.Roles[0].ID); err == nil {
		t.Fatal("deleted single-actor library root")
	}
	if _, err := os.Stat(filepath.Join(root, "profile.json")); err != nil {
		t.Fatalf("single-actor root was modified: %v", err)
	}

	// 2. Modified profile name (TOCTOU) must refuse deletion.
	d2, root2 := colabOneDramaTestSource(t)
	actorDir := filepath.Join(root2, "阿夏")
	colabOneDramaTestWrite(t, filepath.Join(actorDir, "a.png"), colabOneDramaTestPNG(t, 8))
	colabOneDramaTestWrite(t, filepath.Join(actorDir, "profile.json"), []byte(`{"name":"阿夏","photos":[{"path":"a.png"}]}`))
	c2, err := d2.DramaLibrary(ctx, "pick")
	if err != nil || len(c2.Roles) != 1 || !c2.Roles[0].CanDelete {
		t.Fatalf("picked multi-actor library = %+v, %v", c2, err)
	}
	colabOneDramaTestWrite(t, filepath.Join(actorDir, "profile.json"), []byte(`{"name":"别人","photos":[{"path":"a.png"}]}`))
	if _, err := d2.deleteDramaLibraryRole(ctx, c2.Roles[0].ID); err == nil {
		t.Fatal("deleted directory whose profile changed after scan")
	}
	if _, err := os.Stat(actorDir); err != nil {
		t.Fatalf("changed directory was removed: %v", err)
	}

	// 3. Swapping directory to a symlink after scan must refuse deletion and spare target.
	outside := filepath.Join(t.TempDir(), "outside-actor")
	colabOneDramaTestWrite(t, filepath.Join(outside, "a.png"), colabOneDramaTestPNG(t, 8))
	colabOneDramaTestWrite(t, filepath.Join(outside, "profile.json"), []byte(`{"name":"阿夏","photos":[{"path":"a.png"}]}`))
	if err := os.RemoveAll(actorDir); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(outside, actorDir); err != nil {
		t.Skipf("symlinks unavailable: %v", err)
	}
	if _, err := d2.deleteDramaLibraryRole(ctx, c2.Roles[0].ID); err == nil {
		t.Fatal("followed symlink during role deletion")
	}
	if _, err := os.Stat(filepath.Join(outside, "profile.json")); err != nil {
		t.Fatalf("outside symlink target was modified: %v", err)
	}
}

func TestColabOneDramaLibraryPickDoesNotBlockListOrStackPickers(t *testing.T) {
	d, root := colabOneDramaTestSource(t)
	ctx := t.Context()
	colabOneDramaTestWrite(t, filepath.Join(root, "actor.png"), colabOneDramaTestPNG(t, 8))
	colabOneDramaTestWrite(t, filepath.Join(root, "profile.json"), []byte(`{"name":"Alex","photos":[{"path":"actor.png"}]}`))

	inPicker := make(chan struct{})
	releasePicker := make(chan struct{})
	var pickCalls atomic.Int32
	d.dramaLibrary.pick = func(context.Context) (string, error) {
		pickCalls.Add(1)
		close(inPicker)
		<-releasePicker
		return root, nil
	}

	pickDone := make(chan struct{})
	var (
		pickCat ColabOneDramaCatalog
		pickErr error
	)
	go func() {
		pickCat, pickErr = d.DramaLibrary(ctx, "pick")
		close(pickDone)
	}()

	select {
	case <-inPicker:
	case <-time.After(2 * time.Second):
		t.Fatal("picker callback was not entered")
	}

	// While OS folder picker is open, list must NOT block on l.refresh.Lock().
	listDone := make(chan error, 1)
	go func() {
		_, err := d.DramaLibrary(ctx, "list")
		listDone <- err
	}()
	select {
	case err := <-listDone:
		if err != nil {
			t.Fatalf("concurrent list failed while picker open: %v", err)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("DramaLibrary(list) blocked while DramaLibrary(pick) waited on OS dialog")
	}

	// Duplicate concurrent pick must return Cancelled without stacking a second picker.
	dupCat, dupErr := d.DramaLibrary(ctx, "pick")
	if dupErr != nil || !dupCat.Cancelled {
		t.Fatalf("duplicate concurrent pick = (%+v, %v), want Cancelled=true, err=nil", dupCat, dupErr)
	}
	if got := pickCalls.Load(); got != 1 {
		t.Fatalf("picker invoked %d times, want 1", got)
	}

	close(releasePicker)
	select {
	case <-pickDone:
	case <-time.After(2 * time.Second):
		t.Fatal("first DramaLibrary(pick) did not finish after picker released")
	}
	if pickErr != nil || !pickCat.Linked || len(pickCat.Roles) != 1 {
		t.Fatalf("first pick result = (%+v, %v), want linked catalog with 1 role", pickCat, pickErr)
	}
}

func TestColabOneDesktopClosePrevisCancelsAndWaits(t *testing.T) {
	d := &ColabOneDesktop{}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	d.previs.Lock()
	d.previs.id = "shot-1"
	d.previs.cancel = cancel
	d.previs.done = done
	d.previs.Unlock()

	var cleanedUp atomic.Bool
	var wg sync.WaitGroup
	wg.Add(1)
	go func() {
		defer wg.Done()
		<-ctx.Done()
		time.Sleep(25 * time.Millisecond)
		cleanedUp.Store(true)
		close(done)
	}()

	d.closePrevis(2 * time.Second)
	wg.Wait()
	if !cleanedUp.Load() {
		t.Fatal("expected closePrevis to cancel active job and wait for cleanup completion")
	}
	// Closing with no active job returns immediately.
	d2 := &ColabOneDesktop{}
	d2.closePrevis(2 * time.Second)
}
