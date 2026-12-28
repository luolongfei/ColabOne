// Package previs renders bounded, declarative shot plans in an installed Blender.
package previs

import (
	"context"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"time"
	"unicode/utf8"
)

//go:embed contacts.py
var contacts string

//go:embed inspection.py
var inspection string

//go:embed studio.py
var studio string

//go:embed scene.py
var scene string

//go:embed timeline.py
var timeline string

//go:embed choreography.py
var choreography string

func (p ColabOnePrevisPlan) renderer() string {
	base := contacts + "\n" + inspection + "\n" + studio + "\n"
	if p.Script != "" {
		return base + timeline + "\n" + choreography
	}
	return base + scene
}

// The only data that crosses into Blender. Actor numbers are one-based in cast order.
type ColabOnePrevisPlan struct {
	ActorSlots []int  `json:"actorSlots,omitempty"`
	Script     string `json:"script,omitempty"`
	Seconds    int    `json:"seconds"`
	Portrait   bool   `json:"portrait"`
	Count      int    `json:"count"`
	Lead       int    `json:"lead"`
	Partner    int    `json:"partner"`
	Action     string `json:"action"`
	Side       string `json:"side"`
	Camera     string `json:"camera"`
	Framing    string `json:"framing"`
	Setting    string `json:"setting"`
	Prop       string `json:"prop"`
	Gap        int    `json:"gap"`
	Travel     int    `json:"travel"`
	Move       int    `json:"move"`
	Start      int    `json:"start"`
	End        int    `json:"end"`
}

func (p ColabOnePrevisPlan) Valid() bool {
	if p.Count < 0 || p.Count > 4 || p.Seconds < 2 || p.Seconds > 14 ||
		p.Start < 10 || p.Start > 86 || p.End > 90 || p.End < p.Start+4 {
		return false
	}
	if p.ActorSlots != nil {
		if len(p.ActorSlots) != p.Count {
			return false
		}
		for i, slot := range p.ActorSlots {
			if slot < 1 || slot > 256 || slices.Contains(p.ActorSlots[:i], slot) {
				return false
			}
		}
	}
	if p.Script != "" {
		return len(p.Script) <= 16000 && utf8.ValidString(p.Script) &&
			!strings.ContainsRune(p.Script, 0) && strings.TrimSpace(p.Script) != "" &&
			strings.Count(p.Script, "\n") < 256
	}
	if p.Count == 0 || p.Lead < 1 || p.Lead > p.Count || p.Gap < 85 || p.Gap > 220 ||
		p.Travel < 0 || p.Travel > 250 || p.Move < 0 || p.Move > 100 {
		return false
	}
	if p.Count == 1 && p.Partner != 0 || p.Count > 1 && (p.Partner < 1 || p.Partner > p.Count || p.Partner == p.Lead) {
		return false
	}
	switch p.Action {
	case "handoff", "embrace", "impact", "kick", "protect":
		if p.Count < 2 || p.Action == "handoff" && p.Gap > 125 {
			return false
		}
	case "walk", "cross", "dodge", "place", "draw", "turn", "hold":
	default:
		return false
	}
	return slices.Contains([]string{"left", "right"}, p.Side) &&
		slices.Contains([]string{"static", "push", "pull", "track", "arc", "pan"}, p.Camera) &&
		slices.Contains([]string{"wide", "full", "medium", "close"}, p.Framing) &&
		slices.Contains([]string{"hall", "room", "street", "studio"}, p.Setting) &&
		slices.Contains([]string{"box", "envelope", "cup", "phone", "parcel"}, p.Prop)
}

func (p ColabOnePrevisPlan) contactError(data []byte) error {
	var issue struct {
		Frame, Actor, Side int
		Part, Other        string
		Miss               bool
	}
	if json.Unmarshal(data, &issue) != nil || issue.Frame < 1 || issue.Frame > p.Seconds*24 ||
		issue.Actor < 1 || issue.Actor > p.Count || (issue.Side != -1 && issue.Side != 1) {
		return errors.New("白模手部检查未完成，请检查手势和道具后重新预演")
	}
	side := "右手"
	if issue.Side == 1 {
		side = "左手"
	}
	part := map[string]string{
		"Wrist": "腕部", "Palm": "掌心", "Knuckles": "掌指关节", "Thumb": "拇指", "Index": "食指",
		"Middle": "中指", "Ring": "无名指", "Little": "小指",
	}[strings.SplitN(issue.Part, " ", 2)[0]]
	other := issue.Other
	if other == "" || len(other) > 48 || strings.IndexFunc(other, func(r rune) bool {
		return !(r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z' || r >= '0' && r <= '9' || strings.ContainsRune(" ._-", r))
	}) != -1 {
		other = "邻近物体"
	}
	if issue.Miss {
		return fmt.Errorf("白模接触落空，第 %d 帧（%.2f 秒）角色 %d 的%s没有碰到 %s，请调整手部与目标的距离",
			issue.Frame, float64(issue.Frame-1)/24, issue.Actor, side, other)
	}
	return fmt.Errorf("白模手部穿模，第 %d 帧（%.2f 秒）角色 %d 的%s%s与 %s 相交，请调整动作或道具后重新预演",
		issue.Frame, float64(issue.Frame-1)/24, issue.Actor, side, part, other)
}

func executable() string {
	if path := os.Getenv("COLABONE_BLENDER_PATH"); path != "" {
		if filepath.IsAbs(path) {
			return path
		}
		return ""
	}
	for _, root := range []string{os.Getenv("ProgramFiles"), filepath.Join(os.Getenv("LOCALAPPDATA"), "Programs")} {
		if !filepath.IsAbs(root) {
			continue
		}
		files, _ := filepath.Glob(filepath.Join(root, "Blender Foundation", "*", "blender.exe"))
		if len(files) > 0 {
			return files[len(files)-1]
		}
	}
	for _, path := range []string{"/Applications/Blender.app/Contents/MacOS/Blender", "/usr/bin/blender", "/opt/homebrew/bin/blender"} {
		if f, e := os.Stat(path); e == nil && f.Mode().IsRegular() {
			return path
		}
	}
	path, err := exec.LookPath("blender")
	if err == nil && filepath.IsAbs(path) {
		return path
	}
	return ""
}

// Render owns an empty, private work directory supplied by the desktop. Only
// trusted embedded code is passed to Blender. Shot expressions stay in plan.json.
func Render(ctx context.Context, dir string, p ColabOnePrevisPlan) ([]byte, error) {
	if !p.Valid() {
		return nil, errors.New("白模调度参数无效，请检查角色、距离和动作时间")
	}
	program := executable()
	if program == "" {
		return nil, errors.New("未找到 Blender。请安装 Blender 或设置 COLABONE_BLENDER_PATH 后重启，也可导入白模视频。")
	}
	spec, err := json.Marshal(p)
	if err != nil {
		return nil, err
	}
	script := filepath.Join(dir, "scene.py")
	if err = os.WriteFile(script, []byte(p.renderer()), 0600); err != nil {
		return nil, err
	}
	if err = os.WriteFile(filepath.Join(dir, "plan.json"), spec, 0600); err != nil {
		return nil, err
	}
	ctx, cancel := context.WithTimeout(ctx, 5*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(ctx, program, "--background", "--factory-startup", "--disable-autoexec", "-noaudio", "--threads", "8", "--python-exit-code", "3", "--python", script)
	cmd.Dir = dir
	cmd.WaitDelay = 3 * time.Second
	hideWindow(cmd)
	log, err := os.Create(filepath.Join(dir, "render.log"))
	if err != nil {
		return nil, err
	}
	cmd.Stdout = log
	cmd.Stderr = log
	err = cmd.Run()
	log.Close()
	if ctx.Err() != nil {
		return nil, errors.New("白模渲染已停止或超时，已保留原镜头")
	}
	if err != nil {
		if report, e := os.ReadFile(filepath.Join(dir, "contact.json")); e == nil && len(report) <= 512 {
			return nil, p.contactError(report)
		}
		if p.Script != "" {
			if reason, e := os.ReadFile(filepath.Join(dir, "invalid.txt")); e == nil && len(reason) < 256 {
				return nil, fmt.Errorf("白模脚本校验失败，行号 %s", reason)
			}
		}
		return nil, fmt.Errorf("Blender 渲染失败（%s）。请检查 Blender 的后台渲染及视频编码支持。", strings.TrimSpace(filepath.Base(program)))
	}
	path := filepath.Join(dir, "preview.mp4")
	info, err := os.Lstat(path)
	if err != nil || !info.Mode().IsRegular() || info.Size() < 32 || info.Size() > 12<<20 {
		return nil, errors.New("白模视频缺失或超过 12 MB")
	}
	data, err := os.ReadFile(path)
	if err != nil || len(data) < 32 || string(data[4:8]) != "ftyp" {
		return nil, errors.New("白模视频无法解码")
	}
	return data, nil
}
