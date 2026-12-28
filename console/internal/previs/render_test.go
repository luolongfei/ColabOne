package previs

import (
	"context"
	"os"
	"strings"
	"testing"
)

func TestColabOnePlanBounds(t *testing.T) {
	p := ColabOnePrevisPlan{Count: 2, Lead: 2, Partner: 1, Action: "handoff", Seconds: 5, Portrait: true,
		Side: "right", Camera: "push", Framing: "full", Setting: "hall", Prop: "box", Gap: 116, Travel: 0, Move: 35, Start: 47, End: 58}
	if !p.Valid() {
		t.Fatal("valid plan rejected")
	}
	for _, change := range []func(*ColabOnePrevisPlan){
		func(v *ColabOnePrevisPlan) { v.Count = 5 }, func(v *ColabOnePrevisPlan) { v.Partner = v.Lead },
		func(v *ColabOnePrevisPlan) { v.Lead = 0 }, func(v *ColabOnePrevisPlan) { v.Start = 55 },
		func(v *ColabOnePrevisPlan) { v.End = 96 }, func(v *ColabOnePrevisPlan) { v.Seconds = 15 },
		func(v *ColabOnePrevisPlan) { v.Travel = -1 }, func(v *ColabOnePrevisPlan) { v.Move = 101 },
		func(v *ColabOnePrevisPlan) { v.Gap = 135 }, func(v *ColabOnePrevisPlan) { v.Action = "../action" },
		func(v *ColabOnePrevisPlan) { v.Camera = "--python" }, func(v *ColabOnePrevisPlan) { v.Setting = "file:///script" },
		func(v *ColabOnePrevisPlan) { v.Prop = "video.mp4" }, func(v *ColabOnePrevisPlan) { v.Side = "other" },
	} {
		v := p
		change(&v)
		if v.Valid() {
			t.Errorf("invalid plan accepted %+v", v)
		}
	}
	p.Count, p.Lead, p.Partner = 1, 1, 0
	if p.Valid() {
		t.Fatal("single actor cannot hand off to self")
	}
	p.Action = "walk"
	if !p.Valid() {
		t.Fatal("single actor walking rejected")
	}
	dir := t.TempDir()
	t.Setenv("COLABONE_BLENDER_PATH", "relative/unsafe")
	if _, err := Render(context.Background(), dir, p); err == nil {
		t.Fatal("relative executable accepted")
	}
	entries, err := os.ReadDir(dir)
	if err != nil || len(entries) != 0 {
		t.Fatal("unexpected work artifacts")
	}
}

func TestColabOneEmptySetRequiresScript(t *testing.T) {
	p := ColabOnePrevisPlan{Seconds: 3, Start: 25, End: 65, Script: "camera((0,-3,1),(0,0,1),48)"}
	if !p.Valid() || !strings.Contains(p.renderer(), "colabone_timeline(plan)") {
		t.Fatal("empty set must use the scripted renderer")
	}
	p.Count = -1
	if p.Valid() {
		t.Fatal("negative cast size accepted")
	}
	p.Count, p.Script = 0, ""
	if p.Valid() {
		t.Fatal("a preset requires a performer")
	}
}

func TestColabOneCustomTimelineIsData(t *testing.T) {
	p := ColabOnePrevisPlan{Count: 2, Seconds: 5, Start: 47, End: 58, Script: "x = 11.0234812"}
	if !p.Valid() || strings.Contains(p.renderer(), p.Script) || !strings.Contains(p.renderer(), "colabone_timeline(plan)") || strings.Contains(p.renderer(), "def object_center") {
		t.Fatal("custom choreography must remain outside of executable source and independent of presets")
	}
	for _, src := range []string{" ", "a\x00b", strings.Repeat("x", 16001), strings.Repeat("a\n", 257)} {
		p.Script = src
		if p.Valid() {
			t.Fatal("bad script bounds")
		}
	}
}

func TestColabOneActorSlots(t *testing.T) {
	p := ColabOnePrevisPlan{Seconds: 3, Count: 2, Start: 25, End: 65, Script: "camera((0,-3,1),(0,0,1),48)"}
	for _, slots := range [][]int{nil, {1, 2}, {256, 11}} {
		p.ActorSlots = slots
		if !p.Valid() {
			t.Errorf("unexpected invalid cast mapping %v", slots)
		}
	}
	for _, slots := range [][]int{{}, {1}, {2, 2}, {0, 1}, {1, -2}, {1, 2, 3}, {1, 257}} {
		p.ActorSlots = slots
		if p.Valid() {
			t.Errorf("accepted invalid cast mapping %v", slots)
		}
	}
}
