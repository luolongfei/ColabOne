package main

import (
	"context"
	"encoding/base64"
	"errors"
	"github.com/egoist/mygo"
	"github.com/luolongfei/ColabOne/console/internal/previs"
	"os"
	"sync"
	"time"
)

type colabOnePrevisJob struct {
	sync.Mutex
	id      string
	cancel  context.CancelFunc
	done    chan struct{}
	closing bool
}

func (d *ColabOneDesktop) canRenderPrevis(ctx context.Context) bool {
	win := d.mainWindow()
	return win != nil && win.Page() != nil && mygo.CallerWindow(ctx) == win && mygo.CallerPage(ctx) == win.Page()
}

// DramaPrevis runs a single fixed renderer, exclusively from the native main page.
func (d *ColabOneDesktop) DramaPrevis(ctx context.Context, id string, plan previs.ColabOnePrevisPlan) (string, error) {
	if !d.canRenderPrevis(ctx) || len(id) < 1 || len(id) > 64 || !plan.Valid() {
		return "", errors.New("仅限桌面片场使用有效的调度方案")
	}
	job := &d.previs
	job.Lock()
	if job.closing || d.appQuitting.Load() {
		job.Unlock()
		return "", errors.New("应用正在退出，已取消白模生成")
	}
	if job.cancel != nil {
		job.Unlock()
		return "", errors.New("另一镜正在生成白模")
	}
	ctx, cancel := context.WithCancel(ctx)
	done := make(chan struct{})
	job.cancel, job.id, job.done = cancel, id, done
	job.Unlock()
	defer func() {
		cancel()
		job.Lock()
		if job.done == done {
			job.cancel = nil
			job.id = ""
			job.done = nil
		}
		job.Unlock()
		close(done)
	}()
	dir, err := os.MkdirTemp("", "colabone-previs-")
	if err != nil {
		return "", errors.New("无法创建白模工作目录")
	}
	defer os.RemoveAll(dir)
	data, err := previs.Render(ctx, dir, plan)
	if err != nil {
		return "", err
	}
	return "data:video/mp4;base64," + base64.StdEncoding.EncodeToString(data), nil
}
func (d *ColabOneDesktop) CancelDramaPrevis(ctx context.Context, id string) {
	if !d.canRenderPrevis(ctx) {
		return
	}
	job := &d.previs
	job.Lock()
	defer job.Unlock()
	if job.cancel != nil && job.id == id {
		job.cancel()
	}
}

func (d *ColabOneDesktop) closePrevis(timeout time.Duration) {
	job := &d.previs
	job.Lock()
	job.closing = true
	cancel := job.cancel
	done := job.done
	job.Unlock()
	if cancel != nil {
		cancel()
	}
	if done == nil {
		return
	}
	if timeout <= 0 {
		<-done
		return
	}
	timer := time.NewTimer(timeout)
	defer timer.Stop()
	select {
	case <-done:
	case <-timer.C:
	}
}
