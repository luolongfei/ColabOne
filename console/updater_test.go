package main

import (
	"context"
	"crypto/ed25519"
	"encoding/base64"
	"testing"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/updater"
)

type stubDesktopInstallable struct {
	version string
	notes   string
	date    time.Time
}

func (s *stubDesktopInstallable) Version() string { return s.version }
func (s *stubDesktopInstallable) Notes() string   { return s.notes }
func (s *stubDesktopInstallable) Date() time.Time { return s.date }
func (s *stubDesktopInstallable) Install(_ context.Context, progress func(downloaded, total int64)) error {
	if progress != nil {
		progress(100, 100)
	}
	return nil
}

type stubDesktopUpdateBackend struct {
	current     string
	canSelf     bool
	prereleases bool
	relaunched  bool
}

func (b *stubDesktopUpdateBackend) CurrentVersion() string { return b.current }
func (b *stubDesktopUpdateBackend) IsDevBuild() bool       { return false }
func (b *stubDesktopUpdateBackend) CanSelfUpdate() bool    { return b.canSelf }
func (b *stubDesktopUpdateBackend) SetPrereleases(on bool) { b.prereleases = on }
func (b *stubDesktopUpdateBackend) CheckSelfUpdate(context.Context) (updater.ColabOneUpdateInstallable, error) {
	return &stubDesktopInstallable{
		version: "0.1.7",
		notes:   "ColabOne v0.1.7\n\n## 新增功能\n- 自动更新\n\n---\n\n## New Features\n- Auto-update\n",
		date:    time.Date(2026, 11, 23, 18, 0, 0, 0, time.UTC),
	}, nil
}
func (b *stubDesktopUpdateBackend) CheckReadOnly(context.Context, bool) (*updater.ColabOneReadOnlyRelease, error) {
	return nil, nil
}
func (b *stubDesktopUpdateBackend) ListRollbackVersions(context.Context, bool, string, bool, int) ([]updater.ColabOneRollbackVersion, error) {
	return []updater.ColabOneRollbackVersion{
		{
			Version:     "0.1.5",
			Tag:         "v0.1.5",
			ReleaseDate: "2026-11-20T00:00:00Z",
			ReleaseURL:  "https://github.com/luolongfei/ColabOne/releases/tag/v0.1.5",
			CanRollback: true,
		},
	}, nil
}
func (b *stubDesktopUpdateBackend) PrepareRollback(_ context.Context, version string) (updater.ColabOneUpdateInstallable, error) {
	return &stubDesktopInstallable{
		version: version,
		date:    time.Date(2026, 11, 20, 0, 0, 0, 0, time.UTC),
	}, nil
}
func (b *stubDesktopUpdateBackend) RelaunchRollback() (bool, error) {
	return false, nil
}
func (b *stubDesktopUpdateBackend) Relaunch() error {
	b.relaunched = true
	return nil
}

func TestColabOneDesktopUpdaterMethodsAndTrayLabels(t *testing.T) {
	prevLocale := colabOneGetLocale()
	t.Cleanup(func() { colabOneSetLocaleState(prevLocale) })
	colabOneSetLocaleState(colabOneLocaleZhCN)

	backend := &stubDesktopUpdateBackend{current: "0.1.6", canSelf: true}
	d := &ColabOneDesktop{bridge: &colabOneBridge{}}
	d.initUpdater(t.TempDir(), backend)
	defer d.closeUpdater()

	if label := d.trayUpdateLabel(); label != "检查更新…" {
		t.Fatalf("initial tray update label = %q, want %q", label, "检查更新…")
	}

	st, err := d.CheckForUpdate(context.Background(), true)
	if err != nil {
		t.Fatalf("CheckForUpdate failed: %v", err)
	}
	if st.Status != updater.StatusAvailable || st.AvailableVersion != "0.1.7" {
		t.Fatalf("unexpected update state: %+v", st)
	}
	if label := d.trayUpdateLabel(); label != "发现新版本 v0.1.7…" {
		t.Fatalf("available tray update label = %q, want %q", label, "发现新版本 v0.1.7…")
	}

	colabOneSetLocaleState(colabOneLocaleEnUS)
	if label := d.trayUpdateLabel(); label != "Update Available (v0.1.7)…" {
		t.Fatalf("english tray update label = %q", label)
	}

	if _, err := d.StartUpdateInstall(); err != nil {
		t.Fatalf("StartUpdateInstall failed: %v", err)
	}
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) {
		if d.GetUpdateState().Status == updater.StatusReadyToRestart {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	if got := d.GetUpdateState().Status; got != updater.StatusReadyToRestart {
		t.Fatalf("status = %q, want %q", got, updater.StatusReadyToRestart)
	}
	if label := d.trayUpdateLabel(); label != "Restart to Update to v0.1.7" {
		t.Fatalf("restart tray label = %q", label)
	}
	if err := d.RelaunchForUpdate(); err != nil {
		t.Fatalf("RelaunchForUpdate failed: %v", err)
	}
	if !backend.relaunched {
		t.Fatal("expected backend Relaunch to be invoked")
	}
}

func TestColabOneDesktopEmbeddedKeyAndRollbackRPCs(t *testing.T) {
	prevLocale := colabOneGetLocale()
	t.Cleanup(func() { colabOneSetLocaleState(prevLocale) })
	colabOneSetLocaleState(colabOneLocaleZhCN)

	meta := readEmbeddedMyGoManifestMeta()
	decoded, err := base64.StdEncoding.DecodeString(meta.Updates.PublicKey)
	if err != nil || len(decoded) != ed25519.PublicKeySize {
		t.Fatalf("embedded mygo.json publicKey invalid: %q (err=%v)", meta.Updates.PublicKey, err)
	}

	backend := &stubDesktopUpdateBackend{current: "0.1.6", canSelf: true}
	d := &ColabOneDesktop{bridge: &colabOneBridge{}}
	d.initUpdater(t.TempDir(), backend)
	defer d.closeUpdater()

	list, err := d.ListRollbackVersions(context.Background(), false)
	if err != nil || len(list) != 1 || list[0].Version != "0.1.5" {
		t.Fatalf("ListRollbackVersions = %+v, err=%v", list, err)
	}

	if _, err := d.StartUpdateRollback("0.1.5"); err != nil {
		t.Fatalf("StartUpdateRollback failed: %v", err)
	}
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) {
		if d.GetUpdateState().Status == updater.StatusReadyToRestart {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	st := d.GetUpdateState()
	if st.Status != updater.StatusReadyToRestart || !st.IsRollback || st.AvailableVersion != "0.1.5" {
		t.Fatalf("unexpected rollback state: %+v", st)
	}
	if label := d.trayUpdateLabel(); label != "重启以回退至 v0.1.5" {
		t.Fatalf("zh rollback tray label = %q", label)
	}
	colabOneSetLocaleState(colabOneLocaleEnUS)
	if label := d.trayUpdateLabel(); label != "Restart to Roll Back to v0.1.5" {
		t.Fatalf("en rollback tray label = %q", label)
	}
}

func TestMyGoUpdateBackendClientsAttachStrictCheckRedirect(t *testing.T) {
	b := newMyGoUpdateBackend()
	if b.readOnly == nil || b.readOnly.Client == nil || b.readOnly.Client.CheckRedirect == nil {
		t.Fatal("expected metaClient in readOnly feed checker to attach strict CheckRedirect")
	}
	if b.rollback == nil || b.rollback.Client == nil || b.rollback.Client.CheckRedirect == nil {
		t.Fatal("expected downloadClient in rollback installer to attach strict CheckRedirect")
	}
}

type stubClearableUpdateBackend struct {
	*stubDesktopUpdateBackend
	clearedMacOSRelaunch bool
}

func (b *stubClearableUpdateBackend) ClearPendingMacOSRelaunch() {
	b.clearedMacOSRelaunch = true
}

func TestColabOneTrayUpdateClickBuffersUntilSnapshotSettled(t *testing.T) {
	emitted := 0
	showCalls := 0
	backend := &stubClearableUpdateBackend{
		stubDesktopUpdateBackend: &stubDesktopUpdateBackend{current: "0.1.6", canSelf: true},
	}
	d := &ColabOneDesktop{
		bridge:       &colabOneBridge{},
		isAppReadyFn: func() bool { return true },
		runOnMainFn:  func(fn func()) { fn() },
		showMain:     func() { showCalls++ },
		emitUpdateOpenFn: func() error {
			emitted++
			return nil
		},
	}
	d.initUpdater(t.TempDir(), backend)
	defer d.closeUpdater()

	// Seed an available update so handleTrayUpdateClick does not spawn an async check.
	if _, err := d.CheckForUpdate(context.Background(), true); err != nil {
		t.Fatalf("CheckForUpdate: %v", err)
	}

	// Cold / closed window (mainPageReady=false): event is buffered rather than dropped.
	d.handleTrayUpdateClick()
	if showCalls != 1 {
		t.Fatalf("showCalls = %d, want 1", showCalls)
	}
	if emitted != 0 {
		t.Fatalf("expected update-open deferred while mainPageReady=false, emitted=%d", emitted)
	}

	// Once initial snapshot settles, buffered update-open event flushes exactly once.
	d.notifyInitialSnapshotSettled()
	if emitted != 1 {
		t.Fatalf("expected deferred update-open flushed once on snapshot settle, emitted=%d", emitted)
	}
	d.notifyInitialSnapshotSettled()
	if emitted != 1 {
		t.Fatalf("expected buffered update-open consumed once, emitted=%d", emitted)
	}

	// Ready window (mainPageReady=true): subsequent tray click emits immediately.
	d.handleTrayUpdateClick()
	if emitted != 2 {
		t.Fatalf("expected immediate emit when mainPageReady=true, emitted=%d", emitted)
	}

	// ClearPendingMacOSRelaunch forwards cleanly through desktop helper.
	d.clearPendingMacOSRollbackRelaunch()
	if !backend.clearedMacOSRelaunch {
		t.Fatal("expected clearPendingMacOSRollbackRelaunch to invoke backend hook")
	}
}
