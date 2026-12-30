package main

import (
	"bytes"
	"image"
	"image/png"
	"math"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/egoist/mygo"
	"github.com/egoist/mygo/ui"
)

func TestColabOneAppVersionFromManifest(t *testing.T) {
	v := colabOneAppVersion()
	if !strings.HasPrefix(v, "v") || len(v) < 2 {
		t.Fatalf("unexpected version string %q", v)
	}
}

func TestColabOneTrimIconImageCropsTransparentGutter(t *testing.T) {
	cropped, err := colabOneTrimIconImage(trayIcon)
	if err != nil {
		t.Fatalf("colabOneTrimIconImage failed: %v", err)
	}
	b := cropped.Bounds()
	if b.Dx() <= 0 || b.Dy() <= 0 {
		t.Fatalf("expected non-empty cropped icon, got %v", b)
	}
	if b.Dx() >= 1024 || b.Dy() >= 1024 {
		t.Fatalf("expected transparent desktop gutter to be trimmed, got %dx%d", b.Dx(), b.Dy())
	}
	if b.Dx() != b.Dy() {
		t.Fatalf("expected square tile after trimming, got %dx%d", b.Dx(), b.Dy())
	}
}

func TestColabOneAppearanceStoreRoundTripAndRecovery(t *testing.T) {
	path := filepath.Join(t.TempDir(), "nested", "appearance.json")
	store := newColabOneAppearanceStore(func() (string, error) { return path, nil })

	if got := store.Load(); got != "system" {
		t.Fatalf("initial appearance = %q, want system", got)
	}
	if err := store.Save("dark"); err != nil {
		t.Fatalf("Save(dark) error: %v", err)
	}
	if got := store.Load(); got != "dark" {
		t.Fatalf("reloaded appearance = %q, want dark", got)
	}
	if err := store.Save("light"); err != nil {
		t.Fatalf("Save(light) error: %v", err)
	}
	if got := store.Load(); got != "light" {
		t.Fatalf("reloaded appearance = %q, want light", got)
	}
	if err := store.Save("invalid-theme"); err == nil {
		t.Fatal("expected Save to reject unsupported appearance")
	}

	// Corrupt JSON falls back cleanly to system.
	if err := os.WriteFile(path, []byte("{broken"), 0o644); err != nil {
		t.Fatal(err)
	}
	if got := store.Load(); got != "system" {
		t.Fatalf("corrupt appearance = %q, want system", got)
	}
}

func TestColabOneSplashCopyCoversAllSupportedLocales(t *testing.T) {
	locales := []string{
		colabOneLocaleZhCN,
		colabOneLocaleEnUS,
		colabOneLocaleZhTW,
		colabOneLocaleZhHK,
		colabOneLocaleJaJP,
		colabOneLocaleKoKR,
	}
	for _, loc := range locales {
		cp := colabOneSplashCopy(loc)
		if cp.Brand != "ColabOne" {
			t.Fatalf("locale %s: Brand = %q, want ColabOne", loc, cp.Brand)
		}
		if cp.Tagline == "" || cp.Status == "" || cp.Pillars == "" || cp.Version == "" || cp.A11yBusy == "" {
			t.Fatalf("locale %s: incomplete splash copy %+v", loc, cp)
		}
	}
}

type fakeSplashTimerScheduler struct {
	mu      sync.Mutex
	entries []struct {
		delay time.Duration
		fn    func()
		fired bool
	}
}

func (s *fakeSplashTimerScheduler) after(d time.Duration, fn func()) *time.Timer {
	s.mu.Lock()
	idx := len(s.entries)
	s.entries = append(s.entries, struct {
		delay time.Duration
		fn    func()
		fired bool
	}{delay: d, fn: fn})
	s.mu.Unlock()
	// Return a stopped real timer so Stop() is always safe.
	tm := time.NewTimer(time.Hour)
	tm.Stop()
	_ = idx
	return tm
}

func (s *fakeSplashTimerScheduler) fireDelay(d time.Duration) int {
	s.mu.Lock()
	var toRun []func()
	for i := range s.entries {
		if !s.entries[i].fired && s.entries[i].delay == d {
			s.entries[i].fired = true
			toRun = append(toRun, s.entries[i].fn)
		}
	}
	s.mu.Unlock()
	for _, fn := range toRun {
		fn()
	}
	return len(toRun)
}

func TestColabOneStartupCoordinatorWaitsForReadyAndMinDisplay(t *testing.T) {
	sched := &fakeSplashTimerScheduler{}
	var reveals atomic.Int32
	coord := newColabOneStartupCoordinator(colabOneStartupConfig{
		MinDisplay:   1200 * time.Millisecond,
		PaintGrace:   180 * time.Millisecond,
		PageFailSafe: 4500 * time.Millisecond,
		HardFailSafe: 7500 * time.Millisecond,
		AfterFunc:    sched.after,
		OnReveal:     func() { reveals.Add(1) },
	})

	coord.Start()
	if !coord.IsActive() {
		t.Fatal("expected coordinator active after Start")
	}

	// Fast page + fast snapshot settle must NOT flash off before MinDisplay.
	coord.MarkPageReady()
	coord.MarkSnapshotSettled()
	if sched.fireDelay(180*time.Millisecond) != 1 {
		t.Fatal("expected paint grace timer")
	}
	if reveals.Load() != 0 {
		t.Fatalf("revealed prematurely before MinDisplay: %d", reveals.Load())
	}

	// Once MinDisplay elapses, main window reveals exactly once.
	if sched.fireDelay(1200*time.Millisecond) != 1 {
		t.Fatal("expected min display timer")
	}
	if reveals.Load() != 1 {
		t.Fatalf("expected 1 reveal after MinDisplay, got %d", reveals.Load())
	}
	if coord.IsActive() {
		t.Fatal("expected coordinator inactive after reveal")
	}

	// Later failsafe timers are idempotent no-ops.
	sched.fireDelay(4500 * time.Millisecond)
	sched.fireDelay(7500 * time.Millisecond)
	if reveals.Load() != 1 {
		t.Fatalf("expected idempotent reveal count 1, got %d", reveals.Load())
	}
}

func TestColabOneStartupCoordinatorWaitsForSlowSnapshot(t *testing.T) {
	sched := &fakeSplashTimerScheduler{}
	var reveals atomic.Int32
	coord := newColabOneStartupCoordinator(colabOneStartupConfig{
		MinDisplay:   1200 * time.Millisecond,
		PaintGrace:   180 * time.Millisecond,
		PageFailSafe: 4500 * time.Millisecond,
		HardFailSafe: 7500 * time.Millisecond,
		AfterFunc:    sched.after,
		OnReveal:     func() { reveals.Add(1) },
	})

	coord.Start()
	coord.MarkPageReady()
	sched.fireDelay(1200 * time.Millisecond)
	if reveals.Load() != 0 {
		t.Fatalf("should still show splash while initial snapshot is pending, got %d reveals", reveals.Load())
	}

	coord.MarkSnapshotSettled()
	if reveals.Load() != 0 {
		t.Fatalf("should wait for paint grace before reveal, got %d reveals", reveals.Load())
	}
	sched.fireDelay(180 * time.Millisecond)
	if reveals.Load() != 1 {
		t.Fatalf("expected reveal after slow snapshot + paint grace, got %d", reveals.Load())
	}
}

func TestColabOneStartupCoordinatorFailSafeGuaranteesReveal(t *testing.T) {
	sched := &fakeSplashTimerScheduler{}
	var reveals atomic.Int32
	coord := newColabOneStartupCoordinator(colabOneStartupConfig{
		MinDisplay:   1200 * time.Millisecond,
		PaintGrace:   180 * time.Millisecond,
		PageFailSafe: 4500 * time.Millisecond,
		HardFailSafe: 7500 * time.Millisecond,
		AfterFunc:    sched.after,
		OnReveal:     func() { reveals.Add(1) },
	})

	coord.Start()
	sched.fireDelay(7500 * time.Millisecond)
	if reveals.Load() != 1 {
		t.Fatalf("expected hard failsafe to guarantee reveal, got %d", reveals.Load())
	}
}

func TestColabOneStartupCoordinatorCancelPreventsReveal(t *testing.T) {
	sched := &fakeSplashTimerScheduler{}
	var reveals atomic.Int32
	coord := newColabOneStartupCoordinator(colabOneStartupConfig{
		MinDisplay:   1200 * time.Millisecond,
		PaintGrace:   180 * time.Millisecond,
		PageFailSafe: 4500 * time.Millisecond,
		HardFailSafe: 7500 * time.Millisecond,
		AfterFunc:    sched.after,
		OnReveal:     func() { reveals.Add(1) },
	})

	coord.Start()
	coord.Cancel()
	if coord.IsActive() {
		t.Fatal("expected coordinator inactive after Cancel")
	}
	coord.MarkPageReady()
	coord.MarkSnapshotSettled()
	coord.ForceReveal()
	sched.fireDelay(1200 * time.Millisecond)
	sched.fireDelay(7500 * time.Millisecond)
	if reveals.Load() != 0 {
		t.Fatalf("expected 0 reveals after Cancel, got %d", reveals.Load())
	}
}

func TestColabOneSplashRenderLightAndDarkSnapshots(t *testing.T) {
	renderTheme := func(dark bool, locale string, filename string) (centerLum float64, cornerAlpha uint8) {
		flag := dark
		state := &colabOneSplashViewState{
			forceDark:   &flag,
			forceLocale: locale,
			staticFrame: true,
		}
		img := ui.Render(state.render, colabOneSplashWindowWidth, colabOneSplashWindowHeight, 2)
		if img == nil {
			t.Fatal("ui.Render returned nil")
		}
		b := img.Bounds()
		if b.Dx() != colabOneSplashWindowWidth*2 || b.Dy() != colabOneSplashWindowHeight*2 {
			t.Fatalf("unexpected rendered dimensions %dx%d", b.Dx(), b.Dy())
		}

		// Optional developer preview export when COLABONE_SPLASH_PREVIEW_DIR is set.
		if dir := strings.TrimSpace(os.Getenv("COLABONE_SPLASH_PREVIEW_DIR")); dir != "" {
			if f, err := os.Create(filepath.Join(dir, filename)); err == nil {
				_ = png.Encode(f, img)
				_ = f.Close()
			}
		}

		corner := img.RGBAAt(2, 2)
		// Sample background area inside the card near bottom-left of body (away from text/logo).
		sample := img.RGBAAt(b.Dx()/4, b.Dy()*3/4)
		if sample.A < 250 {
			t.Fatalf("dark=%v: expected opaque card interior at sample point, got alpha=%d", dark, sample.A)
		}
		lum := 0.2126*float64(sample.R) + 0.7152*float64(sample.G) + 0.0722*float64(sample.B)
		return lum, corner.A
	}

	lightLum, lightCornerA := renderTheme(false, colabOneLocaleEnUS, "splash-light.png")
	darkLum, darkCornerA := renderTheme(true, colabOneLocaleEnUS, "splash-dark.png")
	_, _ = renderTheme(false, colabOneLocaleZhCN, "splash-zh-light.png")
	_, _ = renderTheme(true, colabOneLocaleZhCN, "splash-zh-dark.png")

	if lightCornerA != 0 || darkCornerA != 0 {
		t.Fatalf("expected transparent outer corners, got light=%d dark=%d", lightCornerA, darkCornerA)
	}
	if lightLum <= darkLum+120 {
		t.Fatalf("expected clear luminance separation between light (%.1f) and dark (%.1f) splash cards", lightLum, darkLum)
	}
}

func TestColabOneSplashSpinnerDuration(t *testing.T) {
	if colabOneSplashSpinnerDuration != 3*time.Second {
		t.Fatalf("colabOneSplashSpinnerDuration = %v, want 3s", colabOneSplashSpinnerDuration)
	}
	if colabOneSplashSpinnerArcSpan != 0.75 {
		t.Fatalf("colabOneSplashSpinnerArcSpan = %v, want 0.75 (3/4 arc)", colabOneSplashSpinnerArcSpan)
	}
	// Visual hierarchy: #1 Avatar (largest) > #2 3/4 Arc Loading Icon (second largest).
	if !(colabOneSplashAvatarPedestalSize > colabOneSplashAvatarTileSize &&
		colabOneSplashAvatarTileSize > colabOneSplashSpinnerSize &&
		colabOneSplashSpinnerSize >= 60) {
		t.Fatalf(
			"unexpected splash hierarchy: avatarPedestal=%.1f avatarTile=%.1f spinner=%.1f",
			colabOneSplashAvatarPedestalSize,
			colabOneSplashAvatarTileSize,
			colabOneSplashSpinnerSize,
		)
	}

	// Phase math completes one full revolution every 3 seconds.
	origin := time.Unix(1700000000, 0)
	cases := []struct {
		offset time.Duration
		want   float64
	}{
		{-15 * time.Millisecond, 0.0},
		{0, 0.0},
		{750 * time.Millisecond, 0.25},
		{1500 * time.Millisecond, 0.50},
		{2250 * time.Millisecond, 0.75},
		{3000 * time.Millisecond, 0.0},
	}
	for _, tc := range cases {
		got := colabOneSplashSpinPhase(origin.Add(tc.offset), origin, colabOneSplashSpinnerDuration)
		if math.Abs(got-tc.want) > 1e-6 {
			t.Fatalf("offset=%v: spin phase = %.6f, want %.6f", tc.offset, got, tc.want)
		}
	}

	// Render live frames 750ms apart (90° clockwise per step) well past the enter fade-in
	// and prove the rendered 3/4 arc pixels visibly rotate and complete one full turn in 3s.
	dark := true
	shownAt := origin
	baseTime := origin.Add(time.Second) // past 280ms enter animation so card opacity/scale are steady
	renderAt := func(offset time.Duration) *image.RGBA {
		now := baseTime.Add(offset)
		state := &colabOneSplashViewState{
			shownAt:     shownAt,
			forceDark:   &dark,
			forceLocale: colabOneLocaleEnUS,
			forceNow:    &now,
		}
		return ui.Render(state.render, colabOneSplashWindowWidth, colabOneSplashWindowHeight, 2)
	}
	f0 := renderAt(0)
	f1 := renderAt(750 * time.Millisecond)
	f2 := renderAt(1500 * time.Millisecond)
	f3 := renderAt(2250 * time.Millisecond)
	f4 := renderAt(3000 * time.Millisecond)

	if bytes.Equal(f0.Pix, f1.Pix) || bytes.Equal(f1.Pix, f2.Pix) || bytes.Equal(f2.Pix, f3.Pix) {
		t.Fatal("expected splash 3/4 loading arc pixels to visibly rotate every 750ms")
	}
	if !bytes.Equal(f0.Pix, f4.Pix) {
		t.Fatal("expected splash 3/4 loading arc to return to exact starting angle after 3000ms (1 full revolution)")
	}
}

func TestColabOneSplashReactiveLifecycleWithTester(t *testing.T) {
	origLocale := colabOneGetLocale()
	t.Cleanup(func() { colabOneSetLocaleState(origLocale) })
	colabOneSetLocaleState(colabOneLocaleEnUS)

	startAt := time.Unix(1_700_000_000, 0)

	for _, reduceMotion := range []bool{false, true} {
		state := &colabOneSplashViewState{shownAt: startAt}
		tt := ui.NewTesterWith(state.render, colabOneSplashWindowWidth, colabOneSplashWindowHeight, ui.TesterOptions{
			Now:          startAt,
			Dark:         false,
			ReduceMotion: reduceMotion,
			Preferences:  ui.Preferences{ReduceMotion: reduceMotion},
		})
		t.Cleanup(tt.Close)

		if !tt.HasText("ColabOne") || !tt.HasText("Starting workspace") {
			t.Fatalf("reduceMotion=%v: missing expected English splash texts: %v", reduceMotion, tt.Texts())
		}

		// Complete enter animation (280ms) and verify card interior is opaque and bright in light theme.
		tt.Advance(350 * time.Millisecond)
		imgLight := tt.Image()
		b := imgLight.Bounds()
		lightSample := imgLight.RGBAAt(b.Dx()/4, b.Dy()*3/4)
		if lightSample.A < 250 {
			t.Fatalf("reduceMotion=%v: expected opaque light card after enter, alpha=%d", reduceMotion, lightSample.A)
		}
		lightLum := 0.2126*float64(lightSample.R) + 0.7152*float64(lightSample.G) + 0.0722*float64(lightSample.B)

		// Live theme switch to dark updates rendered palette reactively.
		tt.SetDark(true)
		imgDark := tt.Image()
		darkSample := imgDark.RGBAAt(b.Dx()/4, b.Dy()*3/4)
		darkLum := 0.2126*float64(darkSample.R) + 0.7152*float64(darkSample.G) + 0.0722*float64(darkSample.B)
		if lightLum <= darkLum+120 {
			t.Fatalf("reduceMotion=%v: expected live dark theme switch luminance drop (light=%.1f dark=%.1f)", reduceMotion, lightLum, darkLum)
		}

		// Live locale update refreshes copy reactively through notifyChanged.
		colabOneSetLocaleState(colabOneLocaleZhCN)
		state.notifyChanged()
		tt.Frame()
		if !tt.HasText("正在启动工作空间") {
			t.Fatalf("reduceMotion=%v: expected Chinese splash text after locale update, got %v", reduceMotion, tt.Texts())
		}
		colabOneSetLocaleState(colabOneLocaleEnUS)
		state.notifyChanged()
		tt.Frame()

		// Exit fade-out works cleanly even when ReduceMotion had stopped the idle aura loop.
		state.markClosing(tt.Now())
		state.notifyChanged()
		tt.Advance(colabOneSplashExitDuration + 50*time.Millisecond)
		imgClosed := tt.Image()
		closedSample := imgClosed.RGBAAt(b.Dx()/4, b.Dy()*3/4)
		if closedSample.A > 5 {
			t.Fatalf("reduceMotion=%v: expected splash card faded out to alpha ~0, got alpha=%d", reduceMotion, closedSample.A)
		}

		if got := tt.Untracked(); len(got) > 0 {
			t.Fatalf("reduceMotion=%v: unexpected untracked reactive reads: %v", reduceMotion, got)
		}
		if got := tt.OwnedWrites(); len(got) > 0 {
			t.Fatalf("reduceMotion=%v: unexpected owned signal writes: %v", reduceMotion, got)
		}
		if got := tt.StaticEffects(); len(got) > 0 {
			t.Fatalf("reduceMotion=%v: unexpected static effects: %v", reduceMotion, got)
		}
		if got := tt.StoreWrites(); len(got) > 0 {
			t.Fatalf("reduceMotion=%v: unexpected store writes: %v", reduceMotion, got)
		}
	}
}

func TestColabOneSplashPositionForDisplaysReachabilityAndFallback(t *testing.T) {
	displays := []mygo.Display{
		{
			ID:       1,
			Primary:  true,
			WorkArea: mygo.Rectangle{X: 0, Y: 0, Width: 1920, Height: 1040},
		},
		{
			ID:       2,
			Primary:  false,
			WorkArea: mygo.Rectangle{X: 1920, Y: 0, Width: 2560, Height: 1400},
		},
	}

	// 1. Primary display match returns (0, 0) for native DPI-aware centering.
	if x, y := colabOneSplashPositionForDisplays(mygo.WindowState{X: 200, Y: 100, Width: 1200, Height: 820}, displays, 448, 516); x != 0 || y != 0 {
		t.Fatalf("primary display match = (%d, %d), want (0, 0)", x, y)
	}

	// 2. Secondary display match centers on the secondary display's work area.
	wantX := 1920 + (2560-448)/2
	wantY := 0 + (1400-516)/2
	if x, y := colabOneSplashPositionForDisplays(mygo.WindowState{X: 2200, Y: 200, Width: 1200, Height: 820}, displays, 448, 516); x != wantX || y != wantY {
		t.Fatalf("secondary display match = (%d, %d), want (%d, %d)", x, y, wantX, wantY)
	}

	// 3. Disconnected / off-screen saved bounds return (0, 0) instead of snapping to adjacent secondary display.
	if x, y := colabOneSplashPositionForDisplays(mygo.WindowState{X: 5000, Y: 200, Width: 1200, Height: 820}, displays, 448, 516); x != 0 || y != 0 {
		t.Fatalf("off-screen bounds = (%d, %d), want (0, 0)", x, y)
	}

	// 4. Tiny sliver overlap below MyGo's 100x50 reachability threshold returns (0, 0).
	if x, y := colabOneSplashPositionForDisplays(mygo.WindowState{X: 1920 + 2560 - 60, Y: 200, Width: 1200, Height: 820}, displays, 448, 516); x != 0 || y != 0 {
		t.Fatalf("sub-threshold sliver overlap = (%d, %d), want (0, 0)", x, y)
	}

	// 5. Spanning two monitors picks the display with larger intersection area.
	if x, y := colabOneSplashPositionForDisplays(mygo.WindowState{X: 1620, Y: 100, Width: 1200, Height: 820}, displays, 448, 516); x != wantX || y != wantY {
		t.Fatalf("mostly-secondary spanning window = (%d, %d), want (%d, %d)", x, y, wantX, wantY)
	}
	if x, y := colabOneSplashPositionForDisplays(mygo.WindowState{X: 1020, Y: 100, Width: 1200, Height: 820}, displays, 448, 516); x != 0 || y != 0 {
		t.Fatalf("mostly-primary spanning window = (%d, %d), want (0, 0)", x, y)
	}
}
