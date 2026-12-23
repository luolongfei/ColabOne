package main

import (
	"context"
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"

	"github.com/egoist/mygo"
	"github.com/luolongfei/ColabOne/console/internal/controller"
)

const (
	colabOneCloseBehaviorAsk          = "ask"
	colabOneCloseBehaviorQuit         = "quit"
	colabOneCloseBehaviorBackground   = "background"
	colabOneCloseActionReleaseAndQuit = "release_and_quit"

	colabOneCloseBehaviorFileName = "close-behavior.json"
)

// ColabOneCloseBehaviorState reports the persisted main-window close policy
// and whether hiding to the system tray / background is available.
type ColabOneCloseBehaviorState struct {
	Behavior      string `json:"behavior"`
	DefaultChoice string `json:"default_choice"`
	CanBackground bool   `json:"can_background"`
}

// ColabOneCloseRequest asks the main window UI to prompt the user to choose
// between quitting immediately, running in the background, or releasing active
// managed GPUs before quitting.
type ColabOneCloseRequest struct {
	DefaultChoice          string  `json:"default_choice"`
	CanBackground          bool    `json:"can_background"`
	RunningGPUActive       bool    `json:"running_gpu_active,omitempty"`
	RunningGPUManagedCount int     `json:"running_gpu_managed_count,omitempty"`
	RunningGPURate         float64 `json:"running_gpu_rate,omitempty"`
	RunningGPUReleaseMode  string  `json:"running_gpu_release_mode,omitempty"`
}

// ColabOneCloseRequestEvent notifies the main window frontend to display the
// quit-vs-background close confirmation dialog.
var ColabOneCloseRequestEvent = mygo.NewEvent[ColabOneCloseRequest]("colabone-close-request")

// ColabOneCloseBehaviorEvent pushes persisted close behavior updates to open
// desktop pages so Settings stays synchronized immediately.
var ColabOneCloseBehaviorEvent = mygo.NewEvent[ColabOneCloseBehaviorState]("colabone-close-behavior")

type colabOneCloseDecision int

const (
	colabOneCloseDecisionQuit colabOneCloseDecision = iota
	colabOneCloseDecisionBackground
	colabOneCloseDecisionPrompt
)

func normalizeColabOneCloseBehavior(raw string) (string, bool) {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case colabOneCloseBehaviorAsk:
		return colabOneCloseBehaviorAsk, true
	case colabOneCloseBehaviorQuit:
		return colabOneCloseBehaviorQuit, true
	case colabOneCloseBehaviorBackground:
		return colabOneCloseBehaviorBackground, true
	default:
		return "", false
	}
}

func normalizeColabOneCloseAction(raw string) (string, bool) {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case colabOneCloseBehaviorQuit:
		return colabOneCloseBehaviorQuit, true
	case colabOneCloseBehaviorBackground:
		return colabOneCloseBehaviorBackground, true
	case colabOneCloseActionReleaseAndQuit:
		return colabOneCloseActionReleaseAndQuit, true
	default:
		return "", false
	}
}

func decideColabOneMainWindowClose(behavior string, canBackground, promptReady bool) colabOneCloseDecision {
	return decideColabOneMainWindowCloseWithGPU(behavior, canBackground, promptReady, false)
}

func decideColabOneMainWindowCloseWithGPU(behavior string, canBackground, promptReady, runningGPUActive bool) colabOneCloseDecision {
	norm, ok := normalizeColabOneCloseBehavior(behavior)
	if !ok {
		norm = colabOneCloseBehaviorAsk
	}
	switch norm {
	case colabOneCloseBehaviorQuit:
		if runningGPUActive && promptReady {
			return colabOneCloseDecisionPrompt
		}
		return colabOneCloseDecisionQuit
	case colabOneCloseBehaviorBackground:
		if canBackground {
			return colabOneCloseDecisionBackground
		}
		if runningGPUActive && promptReady {
			return colabOneCloseDecisionPrompt
		}
		return colabOneCloseDecisionQuit
	default:
		if (canBackground || runningGPUActive) && promptReady {
			return colabOneCloseDecisionPrompt
		}
		return colabOneCloseDecisionQuit
	}
}

// colabOneCloseBehaviorStore persists the user's chosen main-window close
// behavior in <configDir>/close-behavior.json so it is immediately available
// to native window-close handlers before WebView or controller startup finishes.
type colabOneCloseBehaviorStore struct {
	mu     sync.Mutex
	pathFn func() (string, error)
}

func defaultColabOneCloseBehaviorPath() (string, error) {
	dir := strings.TrimSpace(colabOneConfigDir())
	if dir == "" {
		var err error
		dir, err = mygo.App.Path(mygo.PathUserData)
		if err != nil {
			return "", err
		}
	}
	return filepath.Join(dir, colabOneCloseBehaviorFileName), nil
}

func newColabOneCloseBehaviorStore(pathFn func() (string, error)) *colabOneCloseBehaviorStore {
	if pathFn == nil {
		pathFn = defaultColabOneCloseBehaviorPath
	}
	return &colabOneCloseBehaviorStore{pathFn: pathFn}
}

func (s *colabOneCloseBehaviorStore) Load() string {
	if s == nil {
		return colabOneCloseBehaviorAsk
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	path, err := s.pathFn()
	if err != nil || strings.TrimSpace(path) == "" {
		return colabOneCloseBehaviorAsk
	}
	data, err := os.ReadFile(path)
	if errors.Is(err, fs.ErrNotExist) || err != nil {
		return colabOneCloseBehaviorAsk
	}
	var payload struct {
		Behavior string `json:"behavior"`
	}
	if json.Unmarshal(data, &payload) != nil {
		return colabOneCloseBehaviorAsk
	}
	if norm, ok := normalizeColabOneCloseBehavior(payload.Behavior); ok {
		return norm
	}
	return colabOneCloseBehaviorAsk
}

func (s *colabOneCloseBehaviorStore) Save(value string) error {
	if s == nil {
		return nil
	}
	norm, ok := normalizeColabOneCloseBehavior(value)
	if !ok {
		return errors.New(colabOneT("err.unsupportedCloseBehavior"))
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	path, err := s.pathFn()
	if err != nil || strings.TrimSpace(path) == "" {
		if err != nil {
			return err
		}
		return errors.New("close behavior store path is empty")
	}
	data, err := json.MarshalIndent(struct {
		Behavior string `json:"behavior"`
	}{Behavior: norm}, "", "  ")
	if err != nil {
		return err
	}
	data = append(data, '\n')
	return writeColabOneFileAtomic(path, ".close-behavior-*.tmp", data, 0o644)
}

func (d *ColabOneDesktop) initCloseBehavior(pathFn func() (string, error)) {
	store := newColabOneCloseBehaviorStore(pathFn)
	loaded := store.Load()
	d.closeBehaviorMu.Lock()
	d.closeBehaviorStore = store
	d.closeBehavior = loaded
	d.closeBehaviorMu.Unlock()
}

func (d *ColabOneDesktop) currentCloseBehavior() string {
	d.closeBehaviorMu.RLock()
	behavior := d.closeBehavior
	d.closeBehaviorMu.RUnlock()
	if norm, ok := normalizeColabOneCloseBehavior(behavior); ok {
		return norm
	}
	return colabOneCloseBehaviorAsk
}

func (d *ColabOneDesktop) canRunInBackground() bool {
	if d.canBackgroundFn != nil {
		return d.canBackgroundFn()
	}
	if runtime.GOOS == "darwin" {
		return true
	}
	d.trayMu.Lock()
	hasTray := d.tray != nil
	d.trayMu.Unlock()
	return hasTray
}

func (d *ColabOneDesktop) closeBehaviorState() ColabOneCloseBehaviorState {
	return ColabOneCloseBehaviorState{
		Behavior:      d.currentCloseBehavior(),
		DefaultChoice: colabOneCloseBehaviorQuit,
		CanBackground: d.canRunInBackground(),
	}
}

func (d *ColabOneDesktop) isStartupActive() bool {
	d.splashMu.Lock()
	startup := d.startup
	d.splashMu.Unlock()
	return startup != nil && startup.IsActive()
}

func (d *ColabOneDesktop) hideMainWindow() {
	if d.hideMainFn != nil {
		d.hideMainFn()
		return
	}
	if d.appQuitting.Load() || !d.isAppReady() {
		return
	}
	mygo.RunOnMain(func() {
		if d.appQuitting.Load() || !d.isAppReady() {
			return
		}
		win := d.mainWindow()
		if win != nil && !win.IsDestroyed() {
			win.Hide()
		}
	})
}

func (d *ColabOneDesktop) quitApplication() {
	if d.quitAppFn != nil {
		d.quitAppFn()
		return
	}
	mygo.App.Quit()
}

func (d *ColabOneDesktop) emitCloseRequest(win *mygo.Window, req ColabOneCloseRequest) error {
	if d.emitCloseReqFn != nil {
		return d.emitCloseReqFn(win, req)
	}
	if win == nil || win.IsDestroyed() {
		return errors.New("main window unavailable")
	}
	return ColabOneCloseRequestEvent.Emit(win, req)
}

func (d *ColabOneDesktop) runningGPUInfoForClose() controller.ColabOneCloseRunningGPUInfo {
	if d.runningGPUInfoFn != nil {
		return d.runningGPUInfoFn()
	}
	if d.bridge != nil {
		return d.bridge.runningGPUInfoIfStarted()
	}
	return controller.ColabOneCloseRunningGPUInfo{}
}

func (d *ColabOneDesktop) releaseManagedGPUsForClose(ctx context.Context) error {
	if d.releaseForCloseFn != nil {
		return d.releaseForCloseFn(ctx)
	}
	if d.bridge != nil {
		return d.bridge.releaseManagedGPUsForClose(ctx)
	}
	return nil
}

// handleMainWindowClose intercepts user-initiated main window close attempts
// (titlebar close button, Alt+F4, Windows taskbar "Close window", macOS Cmd+W)
// and enforces the configured close behavior. When a managed GPU is actively
// running and closing would exit the client, it prompts the user so cloud
// billing is never abandoned unintentionally. App-level quits (tray Quit,
// Cmd+Q, updater relaunch, OS shutdown) bypass this handler via appQuitting.
func (d *ColabOneDesktop) handleMainWindowClose(win *mygo.Window, e *mygo.CloseEvent) {
	if e == nil || d.appQuitting.Load() {
		return
	}
	canBg := d.canRunInBackground()
	promptReady := d.closePromptReady.Load() && !d.isStartupActive()
	gpuInfo := d.runningGPUInfoForClose()
	decision := decideColabOneMainWindowCloseWithGPU(d.currentCloseBehavior(), canBg, promptReady, gpuInfo.HasActive)
	switch decision {
	case colabOneCloseDecisionBackground:
		e.PreventDefault()
		if d.hideMainFn != nil {
			d.hideMainFn()
		} else if win != nil && !win.IsDestroyed() {
			win.Hide()
		}
	case colabOneCloseDecisionPrompt:
		e.PreventDefault()
		if win != nil && !win.IsDestroyed() {
			revealColabOneWindow(win)
		}
		defaultChoice := colabOneCloseBehaviorQuit
		if gpuInfo.HasActive {
			if canBg {
				defaultChoice = colabOneCloseBehaviorBackground
			} else if gpuInfo.ManagedCount > 0 {
				defaultChoice = colabOneCloseActionReleaseAndQuit
			}
		}
		err := d.emitCloseRequest(win, ColabOneCloseRequest{
			DefaultChoice:          defaultChoice,
			CanBackground:          canBg,
			RunningGPUActive:       gpuInfo.HasActive,
			RunningGPUManagedCount: gpuInfo.ManagedCount,
			RunningGPURate:         gpuInfo.Rate,
			RunningGPUReleaseMode:  gpuInfo.ReleaseMode,
		})
		if err != nil {
			d.quitApplication()
		}
	default:
		e.PreventDefault()
		d.quitApplication()
	}
}

// GetCloseBehavior returns the current main-window close policy and registers
// the calling main window as ready to display the close confirmation modal.
func (d *ColabOneDesktop) GetCloseBehavior(ctx context.Context) ColabOneCloseBehaviorState {
	if ctx != nil {
		if caller := mygo.CallerWindow(ctx); caller != nil && caller == d.mainWindow() {
			d.closePromptReady.Store(true)
		}
	}
	return d.closeBehaviorState()
}

// SetCloseBehavior updates and persists the main-window close policy ("ask",
// "quit", or "background").
func (d *ColabOneDesktop) SetCloseBehavior(value string) (ColabOneCloseBehaviorState, error) {
	norm, ok := normalizeColabOneCloseBehavior(value)
	if !ok {
		return d.closeBehaviorState(), errors.New(colabOneT("err.unsupportedCloseBehavior"))
	}
	if norm == colabOneCloseBehaviorBackground && !d.canRunInBackground() {
		return d.closeBehaviorState(), errors.New(colabOneT("err.backgroundUnavailable"))
	}
	d.closeBehaviorWriteMu.Lock()
	defer d.closeBehaviorWriteMu.Unlock()
	if norm == colabOneCloseBehaviorBackground && !d.canRunInBackground() {
		return d.closeBehaviorState(), errors.New(colabOneT("err.backgroundUnavailable"))
	}
	d.closeBehaviorMu.RLock()
	store := d.closeBehaviorStore
	d.closeBehaviorMu.RUnlock()
	if store != nil {
		if err := store.Save(norm); err != nil {
			return d.closeBehaviorState(), err
		}
	}
	d.closeBehaviorMu.Lock()
	d.closeBehavior = norm
	d.closeBehaviorMu.Unlock()
	state := d.closeBehaviorState()
	if !d.appQuitting.Load() && d.isAppReady() {
		_ = ColabOneCloseBehaviorEvent.Broadcast(state)
	}
	return state, nil
}

// ResolveCloseRequest executes the user's decision from the close prompt
// ("quit", "background", or "release_and_quit") and optionally persists
// "quit" or "background" as the future default.
func (d *ColabOneDesktop) ResolveCloseRequest(action string, remember bool) error {
	norm, ok := normalizeColabOneCloseAction(action)
	if !ok {
		return errors.New(colabOneT("err.unsupportedCloseAction"))
	}
	if norm == colabOneCloseBehaviorBackground && !d.canRunInBackground() {
		return errors.New(colabOneT("err.backgroundUnavailable"))
	}
	if norm == colabOneCloseActionReleaseAndQuit {
		if !d.closeReleaseInFlight.CompareAndSwap(false, true) {
			return nil
		}
		defer d.closeReleaseInFlight.Store(false)
		ctx, cancel := context.WithTimeout(context.Background(), colabOneMethodTimeout("runtime.release"))
		defer cancel()
		if err := d.releaseManagedGPUsForClose(ctx); err != nil {
			return err
		}
		d.quitApplication()
		return nil
	}
	if remember {
		if _, err := d.SetCloseBehavior(norm); err != nil {
			if norm != colabOneCloseBehaviorQuit {
				return err
			}
		}
	}
	if norm == colabOneCloseBehaviorBackground {
		d.hideMainWindow()
		return nil
	}
	d.quitApplication()
	return nil
}
