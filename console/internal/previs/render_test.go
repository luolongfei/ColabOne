package previs

import (
	"context"
	"os"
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
