package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"image"
	"image/jpeg"
	_ "image/png"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"sync/atomic"
	"unicode/utf8"

	"github.com/egoist/mygo"
	"golang.org/x/image/draw"
	_ "golang.org/x/image/webp"
)

// Only native desktop bindings can choose a source, resolve its photo IDs,
// and delete a user-confirmed character subdirectory within that source.
// No path from a web client or from a portable project is ever opened.
type colabOneDramaLibrary struct {
	refresh   sync.Mutex
	picking   atomic.Bool
	mu        sync.RWMutex
	directory string
	files     map[string]colabOneDramaFile
	roles     map[string]colabOneDramaRoleSource
	pick      func(context.Context) (string, error)
}

type colabOneDramaFile struct {
	path string
	hash string
}

type colabOneDramaRoleSource struct {
	dir string
	id  string
}

type ColabOneDramaCatalog struct {
	Linked    bool                       `json:"linked"`
	Cancelled bool                       `json:"cancelled,omitempty"`
	Roles     []ColabOneDramaCatalogRole `json:"roles"`
	Skipped   int                        `json:"skipped"`
}

type ColabOneDramaCatalogRole struct {
	ID          string                      `json:"id"`
	Name        string                      `json:"name"`
	Age         int                         `json:"age"`
	Height      int                         `json:"heightCm"`
	Notes       string                      `json:"notes"`
	Personality string                      `json:"personality"`
	Photos      []ColabOneDramaCatalogPhoto `json:"photos"`
	CanDelete   bool                        `json:"canDelete,omitempty"`
}

type ColabOneDramaCatalogPhoto struct {
	ID    string `json:"id"`
	Label string `json:"label"`
}

type colabOneCostumeManifest struct {
	Name        string `json:"name"`
	Age         int    `json:"age"`
	Height      int    `json:"heightCm"`
	Notes       string `json:"notes"`
	Personality string `json:"personality"`
	Cover       string `json:"cover"`
	Photos      []struct {
		Path string `json:"path"`
		SHA  string `json:"sha256"`
	} `json:"photos"`
}

type colabOneDramaSource struct {
	Directory string `json:"directory"`
}

const colabOneMaxDramaImageBytes = 24 << 20

func colabOneDramaRead(root *os.Root, name string, maximum int64) ([]byte, error) {
	f, err := root.Open(name)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil || !info.Mode().IsRegular() || info.Size() <= 0 || info.Size() > maximum {
		return nil, errors.New("定妆资料大小或格式无效")
	}
	b, err := io.ReadAll(io.LimitReader(f, maximum+1))
	if err != nil || int64(len(b)) != info.Size() {
		return nil, errors.New("定妆资料读取不完整")
	}
	return b, nil
}

func colabOneDramaDigest(b []byte) string {
	digest := sha256.Sum256(b)
	return hex.EncodeToString(digest[:])
}

func colabOneDramaRoleID(dir, name string) string {
	return "cast_" + colabOneDramaDigest([]byte(dir+"\x00"+name))[:32]
}

func colabOneValidDramaRoleDir(dir string) bool {
	return dir != "" && dir != "." && dir != ".." &&
		!strings.HasPrefix(dir, ".") &&
		fs.ValidPath(dir) && filepath.IsLocal(dir) &&
		!strings.ContainsAny(dir, "/\\:\x00")
}

func colabOneReadDramaRole(root *os.Root, dir string, data []byte, files map[string]colabOneDramaFile) (ColabOneDramaCatalogRole, bool) {
	var m colabOneCostumeManifest
	var role ColabOneDramaCatalogRole
	if json.Unmarshal(data, &m) != nil || len(m.Photos) == 0 || len(m.Photos) > 4096 {
		return role, false
	}
	name := strings.TrimSpace(m.Name)
	if name == "" || utf8.RuneCountInString(name) > 50 {
		return role, false
	}
	role = ColabOneDramaCatalogRole{
		ID:   colabOneDramaRoleID(dir, name),
		Name: name, Age: m.Age, Height: m.Height, Notes: m.Notes, Personality: m.Personality,
	}
	// Validate the complete manifest before admitting any of its photos.
	pending := make(map[string]colabOneDramaFile)
	for _, photo := range m.Photos {
		if !fs.ValidPath(photo.Path) || strings.ContainsAny(photo.Path, "\\:") {
			return role, false
		}
		rel, err := filepath.Localize(photo.Path)
		if err != nil {
			return role, false
		}
		switch strings.ToLower(filepath.Ext(rel)) {
		case ".png", ".jpg", ".jpeg", ".webp":
		default:
			return role, false
		}
		path := filepath.Join(dir, rel)
		hash := strings.ToLower(photo.SHA)
		if hash == "" {
			b, err := colabOneDramaRead(root, path, colabOneMaxDramaImageBytes)
			if err != nil {
				return role, false
			}
			hash = colabOneDramaDigest(b)
		} else if b, err := hex.DecodeString(hash); err != nil || len(b) != sha256.Size {
			return role, false
		}
		// Different characters may use identical files or reuse an image for
		// multiple angle labels. Keep each listed view independently addressable.
		id := "ref_" + colabOneDramaDigest([]byte(filepath.ToSlash(path) + "\x00" + hash))[:48]
		if _, duplicate := pending[id]; duplicate {
			continue
		}
		pending[id] = colabOneDramaFile{path, hash}
		role.Photos = append(role.Photos, ColabOneDramaCatalogPhoto{id, photo.Path})
	}
	sort.SliceStable(role.Photos, func(i, j int) bool {
		return role.Photos[i].Label == m.Cover && role.Photos[j].Label != m.Cover
	})
	for id, f := range pending {
		files[id] = f
	}
	return role, true
}

func colabOneScanDramaLibrary(ctx context.Context, directory string) (ColabOneDramaCatalog, map[string]colabOneDramaFile, map[string]colabOneDramaRoleSource, error) {
	result := ColabOneDramaCatalog{Linked: directory != "", Roles: []ColabOneDramaCatalogRole{}}
	files := make(map[string]colabOneDramaFile)
	roles := make(map[string]colabOneDramaRoleSource)
	if directory == "" {
		return result, files, roles, nil
	}
	root, err := os.OpenRoot(directory)
	if err != nil {
		return result, nil, nil, errors.New("无法连接定妆库，请检查文件夹是否可用。")
	}
	defer root.Close()
	var dirs []string
	if _, err = root.Stat("profile.json"); err == nil {
		dirs = []string{"."}
	} else {
		entries, err := fs.ReadDir(root.FS(), ".")
		if err != nil {
			return result, nil, nil, errors.New("无法读取定妆库目录。")
		}
		for _, e := range entries {
			if e.IsDir() && !strings.HasPrefix(e.Name(), ".") {
				dirs = append(dirs, e.Name())
			}
		}
	}
	for _, dir := range dirs {
		if err := ctx.Err(); err != nil {
			return result, nil, nil, err
		}
		b, err := colabOneDramaRead(root, filepath.Join(dir, "profile.json"), 2<<20)
		if errors.Is(err, fs.ErrNotExist) {
			continue
		}
		if err != nil {
			result.Skipped++
			continue
		}
		role, ok := colabOneReadDramaRole(root, dir, b, files)
		if !ok {
			result.Skipped++
			continue
		}
		if colabOneValidDramaRoleDir(dir) {
			if info, err := root.Lstat(dir); err == nil && info.IsDir() && info.Mode()&os.ModeSymlink == 0 {
				role.CanDelete = true
				roles[role.ID] = colabOneDramaRoleSource{dir: dir, id: role.ID}
			}
		}
		result.Roles = append(result.Roles, role)
	}
	return result, files, roles, nil
}

// DramaLibrary refreshes a read-only catalog without importing a project or changing any cast.
func (d *ColabOneDesktop) DramaLibrary(ctx context.Context, action string) (ColabOneDramaCatalog, error) {
	l := &d.dramaLibrary
	var empty ColabOneDramaCatalog
	config := colabOneConfigDir()
	if config == "" {
		return empty, errors.New("无法访问本机配置。")
	}
	file := filepath.Join(config, "drama-library.json")
	var src colabOneDramaSource
	switch action {
	case "pick":
		if !l.picking.CompareAndSwap(false, true) {
			return ColabOneDramaCatalog{Cancelled: true}, nil
		}
		defer l.picking.Store(false)
		l.mu.RLock()
		pick := l.pick
		l.mu.RUnlock()
		if pick == nil {
			pick = func(ctx context.Context) (string, error) {
				paths, err := mygo.Dialog.Open(mygo.OpenDialogOptions{
					Parent: mygo.CallerWindow(ctx), Title: "选择定妆库文件夹", Directory: true,
				})
				if err != nil || len(paths) == 0 {
					return "", err
				}
				return paths[0], nil
			}
		}
		var err error
		src.Directory, err = pick(ctx)
		if err != nil {
			return empty, errors.New("无法选择定妆库。")
		}
		if src.Directory == "" {
			return ColabOneDramaCatalog{Cancelled: true}, nil
		}
	case "list", "unlink":
	default:
		return empty, errors.New("不支持的定妆库操作")
	}

	l.refresh.Lock()
	defer l.refresh.Unlock()
	if action == "list" {
		b, err := os.ReadFile(file)
		if err != nil && !errors.Is(err, fs.ErrNotExist) || err == nil && json.Unmarshal(b, &src) != nil {
			return empty, errors.New("请重新关联定妆库。")
		}
	}
	if src.Directory != "" && !filepath.IsAbs(src.Directory) {
		return empty, errors.New("请重新选择定妆库文件夹。")
	}
	catalog, files, roles, err := colabOneScanDramaLibrary(ctx, src.Directory)
	if err != nil {
		return empty, err
	}
	if action == "pick" && len(catalog.Roles) == 0 {
		return empty, errors.New("没有找到角色资料。请选包含角色 profile.json 的定妆库，普通照片可用「导入定妆文件夹」。")
	}
	if action != "list" {
		b, err := json.Marshal(src)
		if err != nil || writeColabOneFileAtomic(file, ".drama-library-*.tmp", b, 0600) != nil {
			return empty, errors.New("无法保存定妆库关联。")
		}
	}
	l.mu.Lock()
	l.directory = src.Directory
	l.files = files
	l.roles = roles
	l.mu.Unlock()
	return catalog, nil
}

func (d *ColabOneDesktop) canDeleteDramaLibraryRole(ctx context.Context) bool {
	win := d.mainWindow()
	return win != nil && win.Page() != nil && mygo.CallerWindow(ctx) == win && mygo.CallerPage(ctx) == win.Page()
}

// DeleteDramaLibraryRole permanently removes one character subdirectory from
// the linked costume library after explicit user confirmation in the desktop UI.
func (d *ColabOneDesktop) DeleteDramaLibraryRole(ctx context.Context, id string) (ColabOneDramaCatalog, error) {
	if !d.canDeleteDramaLibraryRole(ctx) {
		return ColabOneDramaCatalog{}, errors.New("仅限桌面主窗口删除定妆库角色文件夹。")
	}
	return d.deleteDramaLibraryRole(ctx, id)
}

func (d *ColabOneDesktop) deleteDramaLibraryRole(ctx context.Context, id string) (ColabOneDramaCatalog, error) {
	l := &d.dramaLibrary
	l.refresh.Lock()
	defer l.refresh.Unlock()
	var empty ColabOneDramaCatalog
	l.mu.RLock()
	dir := l.directory
	target, ok := l.roles[id]
	l.mu.RUnlock()
	if !ok || dir == "" || !filepath.IsAbs(dir) || !colabOneValidDramaRoleDir(target.dir) {
		return empty, errors.New("定妆库已变化或该角色目录不支持删除，请刷新后重试。")
	}
	if err := colabOneDeleteDramaRoleDir(dir, target); err != nil {
		return empty, err
	}
	catalog, files, roles, err := colabOneScanDramaLibrary(ctx, dir)
	if err != nil {
		return empty, err
	}
	l.mu.Lock()
	l.files = files
	l.roles = roles
	l.mu.Unlock()
	return catalog, nil
}

func colabOneDeleteDramaRoleDir(directory string, target colabOneDramaRoleSource) error {
	root, err := os.OpenRoot(directory)
	if err != nil {
		return errors.New("无法连接定妆库，请检查文件夹是否可用。")
	}
	defer root.Close()
	info, err := root.Lstat(target.dir)
	if err != nil {
		if errors.Is(err, fs.ErrNotExist) {
			return nil
		}
		return errors.New("无法访问角色文件夹。")
	}
	if !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return errors.New("角色文件夹类型不支持删除。")
	}
	// Verify the directory still belongs to the exact catalog role before removal.
	if err := colabOneVerifyDramaRoleDir(root, info, target); err != nil {
		return err
	}
	if err := root.RemoveAll(target.dir); err != nil {
		return errors.New("无法删除角色文件夹，请确认文件未被其他程序占用。")
	}
	return nil
}

func colabOneVerifyDramaRoleDir(root *os.Root, info fs.FileInfo, target colabOneDramaRoleSource) error {
	sub, err := root.OpenRoot(target.dir)
	if err != nil {
		return errors.New("无法打开角色文件夹。")
	}
	defer sub.Close()
	opened, err := sub.Stat(".")
	if err != nil || !os.SameFile(info, opened) {
		return errors.New("定妆库已变化，请刷新角色库后重试。")
	}
	b, err := colabOneDramaRead(sub, "profile.json", 2<<20)
	if err != nil {
		return errors.New("定妆资料已变化，请刷新角色库后重试。")
	}
	var m colabOneCostumeManifest
	if json.Unmarshal(b, &m) != nil {
		return errors.New("定妆资料格式无效，请刷新角色库后重试。")
	}
	name := strings.TrimSpace(m.Name)
	if name == "" || colabOneDramaRoleID(target.dir, name) != target.id {
		return errors.New("定妆库已变化，请刷新角色库后重试。")
	}
	return nil
}

// DramaLibraryPhoto returns the same 2048-pixel working size as a folder import.
// Resolve only a photo from the current catalog. Verify its contents before
// reusing the image key across immutable shot versions.
func (d *ColabOneDesktop) DramaLibraryPhoto(id string) (string, error) {
	l := &d.dramaLibrary
	l.mu.RLock()
	dir := l.directory
	photo, ok := l.files[id]
	l.mu.RUnlock()
	if !ok {
		return "", errors.New("定妆库已变化，请重新读取。")
	}
	root, err := os.OpenRoot(dir)
	if err != nil {
		return "", errors.New("无法连接定妆库。")
	}
	defer root.Close()
	b, err := colabOneDramaRead(root, photo.path, colabOneMaxDramaImageBytes)
	if err != nil || colabOneDramaDigest(b) != photo.hash {
		return "", errors.New("定妆照缺失或内容已变，请刷新定妆库。")
	}
	cfg, _, err := image.DecodeConfig(bytes.NewReader(b))
	if err != nil || cfg.Width <= 0 || cfg.Height <= 0 || cfg.Width > 32768 || cfg.Height > 32768 || cfg.Width*cfg.Height > 32<<20 {
		return "", errors.New("定妆照格式或尺寸不支持。")
	}
	img, _, err := image.Decode(bytes.NewReader(b))
	if err != nil {
		return "", errors.New("无法解码定妆照。")
	}
	w, h := cfg.Width, cfg.Height
	longer := max(w, h)
	if longer > 2048 {
		w = max(1, w*2048/longer)
		h = max(1, h*2048/longer)
	}
	dst := image.NewRGBA(image.Rect(0, 0, w, h))
	draw.Draw(dst, dst.Bounds(), image.White, image.Point{}, draw.Src)
	draw.ApproxBiLinear.Scale(dst, dst.Bounds(), img, img.Bounds(), draw.Over, nil)
	var data bytes.Buffer
	if err := jpeg.Encode(&data, dst, &jpeg.Options{Quality: 94}); err != nil {
		return "", errors.New("无法处理定妆照。")
	}
	return "data:image/jpeg;base64," + base64.StdEncoding.EncodeToString(data.Bytes()), nil
}
