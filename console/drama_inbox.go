package main

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"strings"

	"github.com/egoist/mygo"
)

const (
	colabOneDramaInboxDir   = "drama-inbox"
	colabOneDramaFileLimit  = 192 << 20 // COLABONE_DRAMA_FILE_BYTES
	colabOneDramaInboxChunk = 512 << 10
)

type ColabOneDramaInboxFile struct {
	Name   string `json:"name"`
	Size   int64  `json:"size"`
	SHA256 string `json:"sha256"`
}

type ColabOneDramaInbox struct {
	Files   []ColabOneDramaInboxFile `json:"files"`
	Skipped int                      `json:"skipped"`
}

var errColabOneDramaInbox = errors.New("无法读取本机短剧工程，请检查文件后重新打开短剧片场。")

// Only the native main page can read portable projects. No web routes, paths
// from a project or client-selected directories participate in this transfer.
func (d *ColabOneDesktop) dramaInboxRoot(ctx context.Context) (*os.Root, error) {
	win := d.mainWindow()
	if win == nil || win.Page() == nil || mygo.CallerWindow(ctx) != win || mygo.CallerPage(ctx) != win.Page() {
		return nil, errColabOneDramaInbox
	}
	return colabOneOpenDramaInbox(colabOneConfigDir())
}

func colabOneOpenDramaInbox(config string) (*os.Root, error) {
	if config == "" {
		return nil, errColabOneDramaInbox
	}
	parent, err := os.OpenRoot(config)
	if err != nil {
		return nil, err
	}
	defer parent.Close()
	info, err := parent.Lstat(colabOneDramaInboxDir)
	if err != nil {
		return nil, err
	}
	if !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return nil, errColabOneDramaInbox
	}
	root, err := parent.OpenRoot(colabOneDramaInboxDir)
	if err != nil {
		return nil, err
	}
	if opened, err := root.Stat("."); err != nil || !os.SameFile(info, opened) {
		root.Close()
		return nil, errColabOneDramaInbox
	}
	return root, nil
}

func colabOneDramaInboxName(name string) bool {
	return fs.ValidPath(name) && filepath.IsLocal(name) &&
		!strings.HasPrefix(name, ".") && !strings.ContainsAny(name, "/\\:\x00") &&
		strings.HasSuffix(strings.ToLower(name), ".colabone.json")
}

func colabOneDramaInboxFile(root *os.Root, name string) (*os.File, int64, error) {
	if !colabOneDramaInboxName(name) {
		return nil, 0, errColabOneDramaInbox
	}
	info, err := root.Lstat(name)
	if err != nil || !info.Mode().IsRegular() || info.Size() <= 0 || info.Size() > colabOneDramaFileLimit {
		return nil, 0, errColabOneDramaInbox
	}
	file, err := root.Open(name)
	if err != nil {
		return nil, 0, errColabOneDramaInbox
	}
	if opened, err := file.Stat(); err != nil || !os.SameFile(info, opened) || opened.Size() != info.Size() {
		file.Close()
		return nil, 0, errColabOneDramaInbox
	}
	return file, info.Size(), nil
}

func (d *ColabOneDesktop) DramaInbox(ctx context.Context) (ColabOneDramaInbox, error) {
	root, err := d.dramaInboxRoot(ctx)
	if errors.Is(err, fs.ErrNotExist) {
		return ColabOneDramaInbox{Files: []ColabOneDramaInboxFile{}}, nil
	}
	if err != nil {
		return ColabOneDramaInbox{}, errColabOneDramaInbox
	}
	defer root.Close()
	return colabOneListDramaInbox(ctx, root)
}

func colabOneListDramaInbox(ctx context.Context, root *os.Root) (ColabOneDramaInbox, error) {
	result := ColabOneDramaInbox{Files: []ColabOneDramaInboxFile{}}
	entries, err := fs.ReadDir(root.FS(), ".")
	if err != nil {
		return result, errColabOneDramaInbox
	}
	for _, entry := range entries {
		if err := ctx.Err(); err != nil {
			return result, err
		}
		if !colabOneDramaInboxName(entry.Name()) {
			continue
		}
		file, size, err := colabOneDramaInboxFile(root, entry.Name())
		if err != nil {
			result.Skipped++
			continue
		}
		h := sha256.New()
		n, err := io.Copy(h, io.LimitReader(file, size+1))
		file.Close()
		if err != nil || n != size {
			result.Skipped++
			continue
		}
		result.Files = append(result.Files, ColabOneDramaInboxFile{
			Name: entry.Name(), Size: size, SHA256: hex.EncodeToString(h.Sum(nil)),
		})
	}
	return result, nil
}

func (d *ColabOneDesktop) DramaInboxChunk(ctx context.Context, name string, offset int64) (string, error) {
	root, err := d.dramaInboxRoot(ctx)
	if err != nil {
		return "", errColabOneDramaInbox
	}
	defer root.Close()
	return colabOneReadDramaInboxChunk(root, name, offset)
}

func colabOneReadDramaInboxChunk(root *os.Root, name string, offset int64) (string, error) {
	file, size, err := colabOneDramaInboxFile(root, name)
	if err != nil {
		return "", err
	}
	defer file.Close()
	if offset < 0 || offset >= size || offset%colabOneDramaInboxChunk != 0 {
		return "", errColabOneDramaInbox
	}
	b := make([]byte, min(size-offset, colabOneDramaInboxChunk))
	if _, err := file.ReadAt(b, offset); err != nil {
		return "", errColabOneDramaInbox
	}
	return base64.StdEncoding.EncodeToString(b), nil
}
