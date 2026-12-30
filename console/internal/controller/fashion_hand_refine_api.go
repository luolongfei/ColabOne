package controller

import (
	"bytes"
	"context"
	"encoding/base64"
	"errors"
	"fmt"
	"image"
	"image/draw"
	_ "image/jpeg"
	"image/png"
	"math"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"

	_ "golang.org/x/image/webp"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
	"github.com/luolongfei/ColabOne/console/internal/live"
)

const (
	colabOneGoHandRefineCropSide     = 1024
	colabOneGoHandRefineMaxHands     = 2
	colabOneHandRefineRelayMaxQueued = 2048
)

type colabOneHandAuditHand struct {
	BBox          [4]float64
	HasWrist      bool
	Wrist         [2]float64
	HasPalmCenter bool
	PalmCenter    [2]float64
	Handedness    string
	Flagged       bool
}

type colabOneHandAuditMeta struct {
	Width          int
	Height         int
	Audience       string
	Backend        string
	RefinerEngine  string
	RefinerPending bool
	HasFace        bool
	FaceBBox       [4]float64
	Hands          []colabOneHandAuditHand
}

type colabOneHandRefineRelayItem struct {
	OutputID      string
	ProviderID    string
	Audience      string
	AccountKey    string
	AccountGen    uint64
	HasAccountGen bool
}

func parseBBox4(raw any) ([4]float64, bool) {
	var out [4]float64
	items := asAnySlice(raw)
	if len(items) != 4 {
		return out, false
	}
	for i := 0; i < 4; i++ {
		v, ok := asFloat(items[i])
		if !ok || math.IsNaN(v) || math.IsInf(v, 0) {
			return out, false
		}
		out[i] = v
	}
	if out[2] <= out[0]+2 || out[3] <= out[1]+2 {
		return out, false
	}
	return out, true
}

func parseColabOneHandAuditMeta(raw any) *colabOneHandAuditMeta {
	m := asMap(raw)
	if len(m) == 0 {
		return nil
	}
	meta := &colabOneHandAuditMeta{
		Audience:       strings.ToLower(strings.TrimSpace(asString(m["audience"]))),
		Backend:        strings.TrimSpace(asString(m["backend"])),
		RefinerEngine:  strings.ToLower(strings.TrimSpace(asString(m["refiner_engine"]))),
		RefinerPending: asBool(m["refiner_pending"]),
	}
	if w, ok := asInt64(m["width"]); ok && w > 0 {
		meta.Width = int(w)
	}
	if h, ok := asInt64(m["height"]); ok && h > 0 {
		meta.Height = int(h)
	}
	if fb, ok := parseBBox4(m["face_bbox"]); ok {
		meta.HasFace = true
		meta.FaceBBox = fb
	}
	for _, rawHand := range asAnySlice(m["hands"]) {
		hm := asMap(rawHand)
		if len(hm) == 0 {
			continue
		}
		hb, ok := parseBBox4(hm["bbox"])
		if !ok {
			continue
		}
		item := colabOneHandAuditHand{
			BBox:       hb,
			Handedness: strings.ToLower(strings.TrimSpace(asString(hm["handedness"]))),
			Flagged:    asBool(hm["flagged"]),
		}
		if wSlice := asAnySlice(hm["wrist"]); len(wSlice) == 2 {
			wx, okX := asFloat(wSlice[0])
			wy, okY := asFloat(wSlice[1])
			if okX && okY && !math.IsNaN(wx) && !math.IsNaN(wy) {
				item.HasWrist = true
				item.Wrist = [2]float64{wx, wy}
			}
		}
		if pSlice := asAnySlice(hm["palm_center"]); len(pSlice) == 2 {
			px, okX := asFloat(pSlice[0])
			py, okY := asFloat(pSlice[1])
			if okX && okY && !math.IsNaN(px) && !math.IsNaN(py) {
				item.HasPalmCenter = true
				item.PalmCenter = [2]float64{px, py}
			}
		}
		meta.Hands = append(meta.Hands, item)
	}
	return meta
}

func normalizeHandRefineProviderID(raw string) string {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case "openai", "api_openai", "gpt_image":
		return aiprovider.ColabOneProviderOpenAI
	case "volcengine", "api_volcengine", "seedream":
		return aiprovider.ColabOneProviderVolcengine
	default:
		return ""
	}
}

func cloneImageToRGBA(src image.Image) *image.RGBA {
	b := src.Bounds()
	dst := image.NewRGBA(image.Rect(0, 0, b.Dx(), b.Dy()))
	draw.Draw(dst, dst.Bounds(), src, b.Min, draw.Src)
	return dst
}

func resizeRGBABilinear(src *image.RGBA, dstW, dstH int) *image.RGBA {
	if dstW <= 0 || dstH <= 0 {
		return image.NewRGBA(image.Rect(0, 0, 1, 1))
	}
	sb := src.Bounds()
	srcW, srcH := sb.Dx(), sb.Dy()
	if srcW == dstW && srcH == dstH {
		out := image.NewRGBA(image.Rect(0, 0, dstW, dstH))
		draw.Draw(out, out.Bounds(), src, sb.Min, draw.Src)
		return out
	}
	dst := image.NewRGBA(image.Rect(0, 0, dstW, dstH))
	scaleX := float64(srcW) / float64(dstW)
	scaleY := float64(srcH) / float64(dstH)
	for y := 0; y < dstH; y++ {
		sy := (float64(y)+0.5)*scaleY - 0.5
		if sy < 0 {
			sy = 0
		}
		if sy > float64(srcH-1) {
			sy = float64(srcH - 1)
		}
		y0 := int(math.Floor(sy))
		y1 := y0 + 1
		if y1 >= srcH {
			y1 = srcH - 1
		}
		fy := sy - float64(y0)
		oneMinusFy := 1.0 - fy
		row0 := src.Pix[src.PixOffset(sb.Min.X, sb.Min.Y+y0):]
		row1 := src.Pix[src.PixOffset(sb.Min.X, sb.Min.Y+y1):]
		dstRow := dst.Pix[y*dst.Stride:]
		for x := 0; x < dstW; x++ {
			sx := (float64(x)+0.5)*scaleX - 0.5
			if sx < 0 {
				sx = 0
			}
			if sx > float64(srcW-1) {
				sx = float64(srcW - 1)
			}
			x0 := int(math.Floor(sx))
			x1 := x0 + 1
			if x1 >= srcW {
				x1 = srcW - 1
			}
			fx := sx - float64(x0)
			oneMinusFx := 1.0 - fx

			o0 := x0 * 4
			o1 := x1 * 4
			w00 := oneMinusFx * oneMinusFy
			w10 := fx * oneMinusFy
			w01 := oneMinusFx * fy
			w11 := fx * fy

			do := x * 4
			dstRow[do+0] = uint8(float64(row0[o0+0])*w00 + float64(row0[o1+0])*w10 + float64(row1[o0+0])*w01 + float64(row1[o1+0])*w11 + 0.5)
			dstRow[do+1] = uint8(float64(row0[o0+1])*w00 + float64(row0[o1+1])*w10 + float64(row1[o0+1])*w01 + float64(row1[o1+1])*w11 + 0.5)
			dstRow[do+2] = uint8(float64(row0[o0+2])*w00 + float64(row0[o1+2])*w10 + float64(row1[o0+2])*w01 + float64(row1[o1+2])*w11 + 0.5)
			dstRow[do+3] = uint8(float64(row0[o0+3])*w00 + float64(row0[o1+3])*w10 + float64(row1[o0+3])*w01 + float64(row1[o1+3])*w11 + 0.5)
		}
	}
	return dst
}

// computeColabOneGoAPIRenderSize selects an OpenAI-supported canvas resolution matching
// the crop aspect ratio (1024x1536 portrait, 1536x1024 landscape, or 1024x1024 square).
func computeColabOneGoAPIRenderSize(cropBox image.Rectangle) (int, int) {
	cw := float64(cropBox.Dx())
	ch := float64(cropBox.Dy())
	if cw <= 0 || ch <= 0 {
		return colabOneGoHandRefineCropSide, colabOneGoHandRefineCropSide
	}
	if ch > cw*1.15 {
		return 1024, 1536
	}
	if cw > ch*1.15 {
		return 1536, 1024
	}
	return colabOneGoHandRefineCropSide, colabOneGoHandRefineCropSide
}

// computeColabOneGoAPIRenderSizeForProvider returns provider-compliant output dimensions for cropBox.
// OpenAI natively supports 1024x1536 / 1536x1024 / 1024x1024; Volcengine Ark Seedream 4.5/5.0/5.5
// enforces a strict >= 3,686,400 pixel floor, so it uses official 2K sizes (1664x2496, 2496x1664, 2048x2048).
func computeColabOneGoAPIRenderSizeForProvider(providerID string, cropBox image.Rectangle) (int, int) {
	baseW, baseH := computeColabOneGoAPIRenderSize(cropBox)
	if providerID == aiprovider.ColabOneProviderVolcengine {
		if baseH > baseW {
			return 1664, 2496
		}
		if baseW > baseH {
			return 2496, 1664
		}
		return 2048, 2048
	}
	return baseW, baseH
}

// computeColabOneGoJointHandsCropBox computes an aspect-adaptive crop box covering 1 or 2 hands
// jointly and includes faceBBox as a live scale & skin-tone anchor whenever the smallest target
// hand still spans >= 9.5% of the long crop axis (supporting 3:4 portrait close-ups natively).
func computeColabOneGoJointHandsCropBox(imgW, imgH int, handBBoxes [][4]float64, faceBBox *[4]float64) (image.Rectangle, bool) {
	if imgW < 64 || imgH < 64 || len(handBBoxes) == 0 {
		return image.Rect(0, 0, imgW, imgH), faceBBox != nil
	}
	clampAspectRect := func(cx, cy, reqW, reqH float64) image.Rectangle {
		minW := math.Min(512.0, float64(imgW))
		minH := math.Min(512.0, float64(imgH))
		w := math.Max(reqW, minW)
		h := math.Max(reqH, minH)
		if h > 0 && w/h < 0.62 {
			w = h * 0.62
		} else if h > 0 && w/h > 1.60 {
			h = w / 1.60
		}
		iw := int(math.Round(w))
		ih := int(math.Round(h))
		if iw < 1 {
			iw = 1
		}
		if ih < 1 {
			ih = 1
		}
		if iw > imgW {
			iw = imgW
		}
		if ih > imgH {
			ih = imgH
		}
		x0 := int(math.Round(cx - float64(iw)*0.5))
		y0 := int(math.Round(cy - float64(ih)*0.5))
		if x0 < 0 {
			x0 = 0
		}
		if y0 < 0 {
			y0 = 0
		}
		if x0+iw > imgW {
			x0 = imgW - iw
		}
		if y0+ih > imgH {
			y0 = imgH - ih
		}
		return image.Rect(x0, y0, x0+iw, y0+ih)
	}

	hx0, hy0, hx1, hy1 := handBBoxes[0][0], handBBoxes[0][1], handBBoxes[0][2], handBBoxes[0][3]
	minSpan := math.Max(16.0, math.Max(hx1-hx0, hy1-hy0))
	maxSpan := minSpan
	for _, hb := range handBBoxes[1:] {
		if hb[0] < hx0 {
			hx0 = hb[0]
		}
		if hb[1] < hy0 {
			hy0 = hb[1]
		}
		if hb[2] > hx1 {
			hx1 = hb[2]
		}
		if hb[3] > hy1 {
			hy1 = hb[3]
		}
		sp := math.Max(16.0, math.Max(hb[2]-hb[0], hb[3]-hb[1]))
		if sp < minSpan {
			minSpan = sp
		}
		if sp > maxSpan {
			maxSpan = sp
		}
	}

	padH := maxSpan * 0.45
	hux0, huy0 := hx0-padH, hy0-padH
	hux1, huy1 := hx1+padH, hy1+padH
	reqHandsW := math.Max(hux1-hux0, maxSpan*2.8)
	reqHandsH := math.Max(huy1-huy0, maxSpan*2.8)

	if faceBBox != nil {
		fx0, fy0, fx1, fy1 := faceBBox[0], faceBBox[1], faceBBox[2], faceBBox[3]
		faceSpan := math.Max(16.0, math.Max(fx1-fx0, fy1-fy0))
		ux0 := math.Min(hux0, fx0-faceSpan*0.22)
		uy0 := math.Min(huy0, fy0-faceSpan*0.18)
		ux1 := math.Max(hux1, fx1+faceSpan*0.22)
		uy1 := math.Max(huy1, fy1+faceSpan*0.18)
		reqW := math.Max(ux1-ux0, reqHandsW)
		reqH := math.Max(uy1-uy0, reqHandsH)
		minClamped := math.Min(512.0, math.Min(float64(imgW), float64(imgH)))
		longAxis := math.Max(math.Max(reqW, reqH), minClamped)
		minFrac := 0.095
		if len(handBBoxes) == 1 {
			minFrac = 0.12
		}
		if reqW <= float64(imgW) && reqH <= float64(imgH) && (minSpan/math.Max(1.0, longAxis)) >= minFrac {
			r := clampAspectRect((ux0+ux1)*0.5, (uy0+uy1)*0.5, reqW, reqH)
			incFace := fx0 >= float64(r.Min.X)-16 && fy0 >= float64(r.Min.Y)-16 &&
				fx1 <= float64(r.Max.X)+16 && fy1 <= float64(r.Max.Y)+16
			return r, incFace
		}
	}

	reqFallbackW := math.Max(hux1-hux0, maxSpan*3.1)
	reqFallbackH := math.Max(huy1-huy0, maxSpan*3.1)
	r := clampAspectRect((hux0+hux1)*0.5, (huy0+huy1)*0.5, reqFallbackW, reqFallbackH)
	incFace := false
	if faceBBox != nil {
		incFace = faceBBox[0] >= float64(r.Min.X)-16 && faceBBox[1] >= float64(r.Min.Y)-16 &&
			faceBBox[2] <= float64(r.Max.X)+16 && faceBBox[3] <= float64(r.Max.Y)+16
	}
	return r, incFace
}

// groupColabOneGoHandsForJointRefine merges 2 detected hands into ONE joint single-pass refinement
// whenever both hands fit cleanly inside one aspect-adaptive crop (halving API calls, eliminating
// overlapping stitch ghosts between touching fingers, and enforcing left-right bilateral symmetry).
func groupColabOneGoHandsForJointRefine(imgW, imgH int, hands []colabOneHandAuditHand, faceBBox *[4]float64) [][]colabOneHandAuditHand {
	if len(hands) <= 1 {
		if len(hands) == 0 {
			return nil
		}
		return [][]colabOneHandAuditHand{{hands[0]}}
	}
	pair := hands[:2]
	sp0 := math.Max(16.0, math.Max(pair[0].BBox[2]-pair[0].BBox[0], pair[0].BBox[3]-pair[0].BBox[1]))
	sp1 := math.Max(16.0, math.Max(pair[1].BBox[2]-pair[1].BBox[0], pair[1].BBox[3]-pair[1].BBox[1]))
	minSpan := math.Min(sp0, sp1)
	maxSpan := math.Max(sp0, sp1)
	hx0 := math.Min(pair[0].BBox[0], pair[1].BBox[0])
	hy0 := math.Min(pair[0].BBox[1], pair[1].BBox[1])
	hx1 := math.Max(pair[0].BBox[2], pair[1].BBox[2])
	hy1 := math.Max(pair[0].BBox[3], pair[1].BBox[3])
	pad := maxSpan * 0.45
	reqHandsW := math.Max((hx1-hx0)+pad*2.0, maxSpan*2.8)
	reqHandsH := math.Max((hy1-hy0)+pad*2.0, maxSpan*2.8)

	minClamped := math.Min(512.0, math.Min(float64(imgW), float64(imgH)))
	canJoint := false
	if faceBBox != nil {
		fx0, fy0, fx1, fy1 := faceBBox[0], faceBBox[1], faceBBox[2], faceBBox[3]
		faceSpan := math.Max(16.0, math.Max(fx1-fx0, fy1-fy0))
		ux0 := math.Min(hx0-pad, fx0-faceSpan*0.22)
		uy0 := math.Min(hy0-pad, fy0-faceSpan*0.18)
		ux1 := math.Max(hx1+pad, fx1+faceSpan*0.22)
		uy1 := math.Max(hy1+pad, fy1+faceSpan*0.18)
		reqAllW := math.Max(ux1-ux0, reqHandsW)
		reqAllH := math.Max(uy1-uy0, reqHandsH)
		longAll := math.Max(math.Max(reqAllW, reqAllH), minClamped)
		if reqAllW <= float64(imgW) && reqAllH <= float64(imgH) && (minSpan/math.Max(1.0, longAll)) >= 0.095 {
			canJoint = true
		}
	}
	longHands := math.Max(math.Max(reqHandsW, reqHandsH), minClamped)
	if !canJoint && reqHandsW <= float64(imgW) && reqHandsH <= float64(imgH) && (minSpan/math.Max(1.0, longHands)) >= 0.11 {
		canJoint = true
	}
	if canJoint {
		return [][]colabOneHandAuditHand{{pair[0], pair[1]}}
	}
	return [][]colabOneHandAuditHand{{pair[0]}, {pair[1]}}
}

// computeColabOneGoHandCropBox computes a square crop box around handBBox that includes
// faceBBox as a live scale & skin-tone anchor whenever the hand still spans >= 12% of the crop.
func computeColabOneGoHandCropBox(imgW, imgH int, handBBox [4]float64, faceBBox *[4]float64) (image.Rectangle, bool) {
	return computeColabOneGoJointHandsCropBox(imgW, imgH, [][4]float64{handBBox}, faceBBox)
}

func distPointToSegment2D(px, py, ax, ay, bx, by float64) float64 {
	dx, dy := bx-ax, by-ay
	lenSq := dx*dx + dy*dy
	if lenSq <= 1e-6 {
		return math.Hypot(px-ax, py-ay)
	}
	t := ((px-ax)*dx + (py-ay)*dy) / lenSq
	if t < 0 {
		t = 0
	} else if t > 1 {
		t = 1
	}
	projX := ax + t*dx
	projY := ay + t*dy
	return math.Hypot(px-projX, py-projY)
}

// buildColabOneGoJointHandsMaskAlphaWithHands computes unified per-pixel edit strength in [0, 1]
// inside cropBox across 1 or 2 hands with per-hand wrist sleeve-cuff half-plane hard locking
// whenever wrist landmarks exist (keeping velvet/tulle sleeve cuffs 100% untouched).
func buildColabOneGoJointHandsMaskAlphaWithHands(
	imgW, imgH int,
	cropBox image.Rectangle,
	hands []colabOneHandAuditHand,
	faceBBox *[4]float64,
	outW, outH int,
) []float64 {
	alpha := make([]float64, outW*outH)
	cropW := float64(cropBox.Dx())
	cropH := float64(cropBox.Dy())
	if cropW <= 0 || cropH <= 0 || outW <= 0 || outH <= 0 || len(hands) == 0 {
		return alpha
	}

	type handOval struct {
		cx, cy, rx, ry   float64
		hasCuff          bool
		wx, wy, ux, uy   float64
		plen, latHalf    float64
		bridgeX, bridgeY float64
	}
	ovals := make([]handOval, 0, len(hands))
	handBBoxes := make([][4]float64, 0, len(hands))
	for _, h := range hands {
		hb := h.BBox
		handBBoxes = append(handBBoxes, hb)
		hw := math.Max(12.0, hb[2]-hb[0])
		hh := math.Max(12.0, hb[3]-hb[1])
		span := math.Max(hw, hh)
		cx := (hb[0] + hb[2]) * 0.5
		cy := (hb[1] + hb[3]) * 0.5
		ov := handOval{
			cx:      cx,
			cy:      cy,
			rx:      math.Max(hw, span*0.74) * 0.72,
			ry:      math.Max(hh, span*0.74) * 0.72,
			bridgeX: cx,
			bridgeY: cy,
		}
		if h.HasWrist {
			kx, ky := cx, cy
			if h.HasPalmCenter {
				kx, ky = h.PalmCenter[0], h.PalmCenter[1]
			}
			dx, dy := kx-h.Wrist[0], ky-h.Wrist[1]
			plen := math.Hypot(dx, dy)
			// Guard against heavily foreshortened camera-facing hands with tiny noisy wrist-to-palm vector.
			if plen >= math.Max(10.0, span*0.16) {
				ov.hasCuff = true
				ov.wx, ov.wy = h.Wrist[0], h.Wrist[1]
				ov.ux, ov.uy = dx/plen, dy/plen
				ov.plen = plen
				ov.latHalf = math.Max(span*0.65, plen*1.5)
				ov.bridgeX = cx + ov.ux*(plen*0.08)
				ov.bridgeY = cy + ov.uy*(plen*0.08)
			}
		}
		ovals = append(ovals, ov)
	}

	hasBridge := false
	var brAX, brAY, brBX, brBY, brRad float64
	if len(ovals) >= 2 {
		cDist := math.Hypot(ovals[1].cx-ovals[0].cx, ovals[1].cy-ovals[0].cy)
		rSum := math.Max(ovals[0].rx, ovals[0].ry) + math.Max(ovals[1].rx, ovals[1].ry)
		if cDist <= rSum*1.32 {
			hasBridge = true
			brAX, brAY = ovals[0].bridgeX, ovals[0].bridgeY
			brBX, brBY = ovals[1].bridgeX, ovals[1].bridgeY
			brRad = math.Min(math.Min(ovals[0].rx, ovals[0].ry), math.Min(ovals[1].rx, ovals[1].ry)) * 0.74
			if brRad < 8.0 {
				brRad = 8.0
			}
		}
	}

	hasFaceProtect := false
	var pfx0, pfy0, pfx1, pfy1 float64
	if faceBBox != nil {
		hasFaceProtect = true
		fx0, fy0, fx1, fy1 := faceBBox[0], faceBBox[1], faceBBox[2], faceBBox[3]
		overlaps := false
		for _, hb := range handBBoxes {
			if !(hb[2] < fx0 || hb[0] > fx1 || hb[3] < fy0 || hb[1] > fy1) {
				overlaps = true
				break
			}
		}
		protY1 := fy1
		if overlaps {
			protY1 = fy0 + (fy1-fy0)*0.80
		}
		pfx0, pfy0, pfx1, pfy1 = fx0, fy0, fx1, protY1
	}

	interiorLeft := cropBox.Min.X > 0
	interiorTop := cropBox.Min.Y > 0
	interiorRight := cropBox.Max.X < imgW
	interiorBottom := cropBox.Max.Y < imgH
	minOutDim := math.Min(float64(outW), float64(outH))
	borderPx := math.Max(6.0, math.Min(16.0, minOutDim*0.015))

	smoothWeight := func(dist float64) float64 {
		if dist <= 0.78 {
			return 1.0
		}
		if dist < 1.15 {
			t := (dist - 0.78) / (1.15 - 0.78)
			return 0.5 * (1.0 + math.Cos(math.Pi*t))
		}
		return 0.0
	}

	for y := 0; y < outH; y++ {
		imgY := float64(cropBox.Min.Y) + (float64(y)+0.5)*(cropH/float64(outH))
		for x := 0; x < outW; x++ {
			imgX := float64(cropBox.Min.X) + (float64(x)+0.5)*(cropW/float64(outW))
			w := 0.0
			for _, ov := range ovals {
				dx := (imgX - ov.cx) / ov.rx
				dy := (imgY - ov.cy) / ov.ry
				ow := smoothWeight(math.Sqrt(dx*dx + dy*dy))
				if ow > 0 && ov.hasCuff {
					signedDist := (imgX-ov.wx)*ov.ux + (imgY-ov.wy)*ov.uy
					if signedDist <= -0.02*ov.plen {
						ow = 0.0
					} else if signedDist < 0.10*ov.plen {
						ow *= (signedDist + 0.02*ov.plen) / (0.12 * ov.plen)
					}
				}
				if ow > w {
					w = ow
				}
			}
			if hasBridge && w < 1.0 {
				dSeg := distPointToSegment2D(imgX, imgY, brAX, brAY, brBX, brBY)
				bw := smoothWeight(dSeg / brRad)
				if bw > 0 {
					for _, ov := range ovals {
						if !ov.hasCuff {
							continue
						}
						signedDist := (imgX-ov.wx)*ov.ux + (imgY-ov.wy)*ov.uy
						latDist := math.Abs(-(imgX-ov.wx)*ov.uy + (imgY-ov.wy)*ov.ux)
						if signedDist <= -0.02*ov.plen && latDist <= ov.latHalf {
							bw = 0.0
							break
						}
					}
				}
				if bw > w {
					w = bw
				}
			}
			if w <= 0 {
				continue
			}

			// Hard-lock protected facial pixels (zero face drift).
			if hasFaceProtect && imgX >= pfx0 && imgX <= pfx1 && imgY >= pfy0 && imgY <= pfy1 {
				w = 0.0
			} else if hasFaceProtect {
				dxF := 0.0
				if imgX < pfx0 {
					dxF = pfx0 - imgX
				} else if imgX > pfx1 {
					dxF = imgX - pfx1
				}
				dyF := 0.0
				if imgY < pfy0 {
					dyF = pfy0 - imgY
				} else if imgY > pfy1 {
					dyF = imgY - pfy1
				}
				dFace := math.Hypot(dxF, dyF)
				if dFace < 6.0 {
					w *= dFace / 6.0
				}
			}

			// Keep interior crop edges strictly alpha=0 so stitching has zero seam.
			if interiorLeft && float64(x) < borderPx {
				w *= float64(x) / borderPx
			}
			if interiorRight && float64(outW-1-x) < borderPx {
				w *= float64(outW-1-x) / borderPx
			}
			if interiorTop && float64(y) < borderPx {
				w *= float64(y) / borderPx
			}
			if interiorBottom && float64(outH-1-y) < borderPx {
				w *= float64(outH-1-y) / borderPx
			}
			if w < 0 {
				w = 0
			} else if w > 1 {
				w = 1
			}
			alpha[y*outW+x] = w
		}
	}
	return alpha
}

// buildColabOneGoJointHandsMaskAlpha computes unified per-pixel edit strength in [0, 1] inside
// cropBox across 1 or 2 hands (with a smooth capsule bridge when two hands are close/touching).
// 1.0 = editable hand core, 0.0 = strictly preserved background/garment/face/border.
func buildColabOneGoJointHandsMaskAlpha(
	imgW, imgH int,
	cropBox image.Rectangle,
	handBBoxes [][4]float64,
	faceBBox *[4]float64,
	outW, outH int,
) []float64 {
	hands := make([]colabOneHandAuditHand, len(handBBoxes))
	for i, hb := range handBBoxes {
		hands[i] = colabOneHandAuditHand{BBox: hb}
	}
	return buildColabOneGoJointHandsMaskAlphaWithHands(imgW, imgH, cropBox, hands, faceBBox, outW, outH)
}

// buildColabOneGoHandMaskAlpha computes per-pixel edit strength in [0, 1] inside cropBox for one hand.
func buildColabOneGoHandMaskAlpha(
	imgW, imgH int,
	cropBox image.Rectangle,
	handBBox [4]float64,
	faceBBox *[4]float64,
	outW, outH int,
) []float64 {
	return buildColabOneGoJointHandsMaskAlpha(imgW, imgH, cropBox, [][4]float64{handBBox}, faceBBox, outW, outH)
}

func encodeOpenAIAlphaMaskPNG(editAlpha []float64, w, h int) ([]byte, error) {
	// OpenAI /v1/images/edits contract: transparent pixels (A=0) mark the editable region;
	// opaque pixels (A=255) mark regions that must stay preserved.
	maskImg := image.NewNRGBA(image.Rect(0, 0, w, h))
	pix := maskImg.Pix
	for y := 0; y < h; y++ {
		rowOff := y * maskImg.Stride
		alphaRow := y * w
		for x := 0; x < w; x++ {
			if editAlpha[alphaRow+x] < 0.45 {
				pix[rowOff+x*4+3] = 255
			}
		}
	}
	var buf bytes.Buffer
	enc := png.Encoder{CompressionLevel: png.BestSpeed}
	if err := enc.Encode(&buf, maskImg); err != nil {
		return nil, err
	}
	return buf.Bytes(), nil
}

func matchColabOneGoBorderColor(
	base *image.RGBA,
	refRGBA *image.RGBA,
	cropBox image.Rectangle,
	blendAlpha []float64,
) {
	cropW, cropH := cropBox.Dx(), cropBox.Dy()
	totalPx := cropW * cropH
	if totalPx <= 0 || len(blendAlpha) < totalPx {
		return
	}
	step := totalPx / 25000
	if step < 1 {
		step = 1
	}
	var sumO, sumR, sqO, sqR [3]float64
	count := 0
	for idx := 0; idx < totalPx; idx += step {
		if blendAlpha[idx] >= 0.05 {
			continue
		}
		y := idx / cropW
		x := idx % cropW
		bo := base.PixOffset(cropBox.Min.X+x, cropBox.Min.Y+y)
		ro := refRGBA.PixOffset(x, y)
		for ch := 0; ch < 3; ch++ {
			ov := float64(base.Pix[bo+ch])
			rv := float64(refRGBA.Pix[ro+ch])
			sumO[ch] += ov
			sumR[ch] += rv
			sqO[ch] += ov * ov
			sqR[ch] += rv * rv
		}
		count++
	}
	if count < 64 {
		return
	}
	var lut [3][256]uint8
	fc := float64(count)
	for ch := 0; ch < 3; ch++ {
		meanO := sumO[ch] / fc
		meanR := sumR[ch] / fc
		varO := math.Max(1.0, sqO[ch]/fc-meanO*meanO)
		varR := math.Max(1.0, sqR[ch]/fc-meanR*meanR)
		gain := math.Sqrt(varO / varR)
		if gain < 0.88 {
			gain = 0.88
		} else if gain > 1.12 {
			gain = 1.12
		}
		shift := meanO - meanR*gain
		if shift < -18.0 {
			shift = -18.0
		} else if shift > 18.0 {
			shift = 18.0
		}
		for v := 0; v < 256; v++ {
			mapped := math.Round(float64(v)*gain + shift)
			if mapped < 0 {
				mapped = 0
			} else if mapped > 255 {
				mapped = 255
			}
			lut[ch][v] = uint8(mapped)
		}
	}
	for y := 0; y < cropH; y++ {
		row := refRGBA.Pix[y*refRGBA.Stride:]
		for x := 0; x < cropW; x++ {
			off := x * 4
			row[off+0] = lut[0][row[off+0]]
			row[off+1] = lut[1][row[off+1]]
			row[off+2] = lut[2][row[off+2]]
		}
	}
}

func stitchColabOneGoJointHandsPatchWithHands(
	base *image.RGBA,
	refined image.Image,
	cropBox image.Rectangle,
	hands []colabOneHandAuditHand,
	faceBBox *[4]float64,
) *image.RGBA {
	out := cloneImageToRGBA(base)
	cropW, cropH := cropBox.Dx(), cropBox.Dy()
	if cropW <= 0 || cropH <= 0 || len(hands) == 0 {
		return out
	}
	refRGBA := resizeRGBABilinear(cloneImageToRGBA(refined), cropW, cropH)
	blendAlpha := buildColabOneGoJointHandsMaskAlphaWithHands(
		out.Bounds().Dx(),
		out.Bounds().Dy(),
		cropBox,
		hands,
		faceBBox,
		cropW,
		cropH,
	)
	matchColabOneGoBorderColor(base, refRGBA, cropBox, blendAlpha)

	for y := 0; y < cropH; y++ {
		for x := 0; x < cropW; x++ {
			a := blendAlpha[y*cropW+x]
			if a <= 0.001 {
				continue
			}
			dstOff := out.PixOffset(cropBox.Min.X+x, cropBox.Min.Y+y)
			refOff := refRGBA.PixOffset(x, y)
			if a >= 0.999 {
				out.Pix[dstOff+0] = refRGBA.Pix[refOff+0]
				out.Pix[dstOff+1] = refRGBA.Pix[refOff+1]
				out.Pix[dstOff+2] = refRGBA.Pix[refOff+2]
				out.Pix[dstOff+3] = 255
				continue
			}
			inv := 1.0 - a
			out.Pix[dstOff+0] = uint8(math.Round(float64(out.Pix[dstOff+0])*inv + float64(refRGBA.Pix[refOff+0])*a))
			out.Pix[dstOff+1] = uint8(math.Round(float64(out.Pix[dstOff+1])*inv + float64(refRGBA.Pix[refOff+1])*a))
			out.Pix[dstOff+2] = uint8(math.Round(float64(out.Pix[dstOff+2])*inv + float64(refRGBA.Pix[refOff+2])*a))
			out.Pix[dstOff+3] = 255
		}
	}
	return out
}

func stitchColabOneGoJointHandsPatch(
	base *image.RGBA,
	refined image.Image,
	cropBox image.Rectangle,
	handBBoxes [][4]float64,
	faceBBox *[4]float64,
) *image.RGBA {
	hands := make([]colabOneHandAuditHand, len(handBBoxes))
	for i, hb := range handBBoxes {
		hands[i] = colabOneHandAuditHand{BBox: hb}
	}
	return stitchColabOneGoJointHandsPatchWithHands(base, refined, cropBox, hands, faceBBox)
}

func stitchColabOneGoHandPatch(
	base *image.RGBA,
	refined image.Image,
	cropBox image.Rectangle,
	handBBox [4]float64,
	faceBBox *[4]float64,
) *image.RGBA {
	return stitchColabOneGoJointHandsPatch(base, refined, cropBox, [][4]float64{handBBox}, faceBBox)
}

func buildColabOneGoAPIHandRefinePrompt(audience string, localized bool, includesFace bool, useNativeMask bool, handCount int) string {
	ageGuidance := fashionTryonHandAgeGuidance(audience, false)
	jointTwo := handCount >= 2
	var b strings.Builder
	if localized && useNativeMask {
		if jointTwo {
			b.WriteString("Localized surgical joint two-hand inpainting strictly inside the transparent masked region. ")
		} else {
			b.WriteString("Localized surgical hand inpainting strictly inside the transparent masked region. ")
		}
	} else if localized {
		if jointTwo {
			b.WriteString("Localized surgical joint two-hand retouching of ONLY both hands, sleeve-cuff wrist transitions, and all fingers in this cropped studio fashion photograph. ")
		} else {
			b.WriteString("Localized surgical hand retouching of ONLY the hand, wrist transition, and five fingers in this cropped studio fashion photograph. ")
		}
	} else {
		b.WriteString("Localized surgical hand-only retouching of this studio fashion lookbook photograph. ")
	}
	b.WriteString("Keep EVERY pixel outside the model's hand(s) (including the face, expression, hair, clothing fabric, tulle, embroidery, sequins, lighting, shadows, pose, and background) 100% pixel-identical to the input photo. ")
	if includesFace {
		b.WriteString("Use the visible face in the frame as the exact ground-truth biological age, petite scale anchor, and luminous skin-tone reference. ")
	}
	if jointTwo {
		b.WriteString("BILATERAL SYMMETRY LOCK (CRITICAL): Redraw BOTH left and right hands together emerging naturally from both sleeve cuffs at STRICTLY IDENTICAL, symmetrically matched proportions, palm width, finger length, and luminous skin tone, NEVER making one hand larger or more adult than the other. ")
	}
	b.WriteString("Redraw the hand(s) emerging naturally from the sleeve cuff so they are anatomically natural, five-fingered with a natural visible thumb, properly proportioned, and cleanly restoring any uncovered dress fabric or studio backdrop where oversized adult fingers previously overlapped. ")
	b.WriteString("SLEEVE CUFF & NATURAL POSE LOCK: Preserve the exact original sleeve cuff fabric, color, hem edge, and crisp boundary 100% untouched; NEVER invent extra white lace, tulle ruffles, mesh trim, mist, or glowing halos around the wrist or cuff; keep fingers gently relaxed in a natural resting posture (NEVER stiffly splayed forward-facing flat palms). ")
	b.WriteString(ageGuidance)
	b.WriteString(" Photorealistic commercial studio photography, zero dark contour halos around fingers, zero extra or fused fingers, zero artifacts, zero text.")
	return b.String()
}

func buildRefinedHandFilename(origName string, ext string) string {
	cleanExt := strings.ToLower(strings.TrimPrefix(strings.TrimSpace(ext), "."))
	if cleanExt == "" || cleanExt == "jpeg" {
		if cleanExt == "jpeg" {
			cleanExt = "jpg"
		} else {
			cleanExt = "png"
		}
	}
	clean := strings.TrimSpace(origName)
	if clean == "" {
		return "hand_refined." + cleanExt
	}
	origExt := filepath.Ext(clean)
	stem := strings.TrimSuffix(clean, origExt)
	if stem == "" {
		stem = "hand_refined"
	}
	const suffix = "_手部精修"
	if strings.HasSuffix(stem, suffix) {
		stem = stem + "_2"
	} else if idx := strings.LastIndex(stem, suffix+"_"); idx >= 0 {
		numPart := stem[idx+len(suffix)+1:]
		if n, err := strconv.Atoi(numPart); err == nil && n >= 2 && n < 999 {
			stem = stem[:idx+len(suffix)+1] + strconv.Itoa(n+1)
		} else {
			stem += suffix
		}
	} else {
		stem += suffix
	}
	return stem + "." + cleanExt
}

func scaleColabOneHandAuditMeta(meta *colabOneHandAuditMeta, imgW, imgH int) *colabOneHandAuditMeta {
	if meta == nil || meta.Width <= 0 || meta.Height <= 0 || imgW <= 0 || imgH <= 0 {
		return meta
	}
	if meta.Width == imgW && meta.Height == imgH {
		return meta
	}
	sx := float64(imgW) / float64(meta.Width)
	sy := float64(imgH) / float64(meta.Height)
	scaled := *meta
	scaled.Width = imgW
	scaled.Height = imgH
	if scaled.HasFace {
		scaled.FaceBBox = [4]float64{
			scaled.FaceBBox[0] * sx,
			scaled.FaceBBox[1] * sy,
			scaled.FaceBBox[2] * sx,
			scaled.FaceBBox[3] * sy,
		}
	}
	scaled.Hands = make([]colabOneHandAuditHand, len(meta.Hands))
	for i, h := range meta.Hands {
		h.BBox = [4]float64{
			h.BBox[0] * sx,
			h.BBox[1] * sy,
			h.BBox[2] * sx,
			h.BBox[3] * sy,
		}
		if h.HasWrist {
			h.Wrist = [2]float64{h.Wrist[0] * sx, h.Wrist[1] * sy}
		}
		if h.HasPalmCenter {
			h.PalmCenter = [2]float64{h.PalmCenter[0] * sx, h.PalmCenter[1] * sy}
		}
		scaled.Hands[i] = h
	}
	return &scaled
}

func (c *ColabOneController) findOutputRecordAndAuditMeta(outputID string) (map[string]any, *colabOneHandAuditMeta, string) {
	cleanID := strings.ToLower(strings.TrimSpace(outputID))
	c.mu.Lock()
	outputs := asAnySlice(c.data["comfy_outputs"])
	var found map[string]any
	ownerEP := ""
	for _, raw := range outputs {
		item := asMap(raw)
		if item == nil {
			continue
		}
		if strings.EqualFold(strings.TrimSpace(asString(item["id"])), cleanID) {
			found = deepCopyMap(item)
			ownerEP = asTrimmedString(asMap(c.data["runtime"])["id"])
			break
		}
	}
	if found == nil && len(c.instanceStates) > 0 {
		eps := make([]string, 0, len(c.instanceStates))
		for ep := range c.instanceStates {
			eps = append(eps, ep)
		}
		sort.Strings(eps)
		for _, ep := range eps {
			st := c.instanceStates[ep]
			if st == nil {
				continue
			}
			for _, raw := range st.ComfyOutputs {
				item := asMap(raw)
				if item == nil {
					continue
				}
				if strings.EqualFold(strings.TrimSpace(asString(item["id"])), cleanID) {
					found = deepCopyMap(item)
					ownerEP = ep
					break
				}
			}
			if found != nil {
				break
			}
		}
	}
	if found == nil && c.driveOutputs != nil {
		acctKey := c.currentDriveAccountKeyLocked()
		if acctKey != "" {
			if rec := c.driveOutputs[acctKey][cleanID]; rec != nil {
				found = map[string]any{
					"id":            rec.ID,
					"workflow_id":   rec.WorkflowID,
					"workflow_name": rec.WorkflowName,
					"filename":      rec.Filename,
					"task_id":       rec.TaskID,
				}
			}
		}
	}
	c.mu.Unlock()
	if found == nil {
		c.localOutputsMu.Lock()
		if c.localOutputsIndex != nil {
			if rec := c.localOutputsIndex.Items[cleanID]; rec != nil {
				found = rec.toOutputMap()
			}
		}
		c.localOutputsMu.Unlock()
	}
	if found == nil {
		return nil, nil, ""
	}
	return found, parseColabOneHandAuditMeta(found["hand_audit"]), ownerEP
}

func (c *ColabOneController) tryRemoteCPUInspectHands(ctx context.Context, imgBytes []byte, audience, endpoint string) *colabOneHandAuditMeta {
	if len(imgBytes) == 0 || len(imgBytes) > 20*1024*1024 {
		return nil
	}
	targetEP := strings.TrimSpace(endpoint)
	c.mu.Lock()
	rtState := ""
	ep := ""
	if targetEP != "" {
		if st := c.instanceStates[targetEP]; st != nil && asString(asMap(st.Runtime)["state"]) == "ready" {
			rtState = "ready"
			ep = targetEP
		}
	}
	if rtState != "ready" {
		rt := asMap(c.data["runtime"])
		rtState = asString(rt["state"])
		ep = asString(rt["id"])
	}
	c.mu.Unlock()
	if rtState != "ready" || strings.TrimSpace(ep) == "" {
		return nil
	}
	inspectCtx, cancel := context.WithTimeout(ctx, 20*time.Second)
	defer cancel()
	payload := map[string]any{
		"data":     base64.StdEncoding.EncodeToString(imgBytes),
		"audience": strings.TrimSpace(audience),
	}
	res, err := c.remote(inspectCtx, "POST", "comfyui/fashion/inspect-hands", payload, ep, 20*time.Second)
	if err != nil {
		return nil
	}
	return parseColabOneHandAuditMeta(res)
}

func (c *ColabOneController) refineOutputHandsWithAPI(
	ctx context.Context,
	outputID string,
	providerID string,
	audienceHint string,
	shareID string,
	allowHostAPIKeys bool,
	allowLoopback bool,
	taskID string,
	replaceSource bool,
	progressCb func(progress float64, msg string),
) (*ColabOneLocalAPIOutputRecord, int, error) {
	startedAt := time.Now()
	cleanID := strings.ToLower(strings.TrimSpace(outputID))
	if !reHex32ID.MatchString(cleanID) {
		return nil, 0, errors.New("产物编号不合法")
	}
	pid := normalizeHandRefineProviderID(providerID)
	if pid == "" {
		return nil, 0, errors.New("请选择有效的手部精修 API 服务商（OpenAI 或 字节火山方舟 Seedream）")
	}

	resolved := c.resolveAIProviderForScope(shareID, pid, allowHostAPIKeys)
	prof := resolved.Profile
	if !allowLoopback && !resolved.UsingHostKey {
		if _, urlErr := aiprovider.ValidateColabOneProviderBaseURLWithOptions(prof.BaseURL, false); urlErr != nil {
			return nil, 0, urlErr
		}
	}
	if prof.APIKey == "" && ((!allowLoopback && !resolved.UsingHostKey) || !live.IsColabOneLoopbackURL(prof.BaseURL)) {
		return nil, 0, fmt.Errorf("请先在本机配置 %s 官方 API Key 后再执行手部精修", fashionTryonProviderLabel(pid))
	}

	if progressCb != nil {
		progressCb(0.08, "正在读取原成片图像...")
	}
	outRec, auditMeta, ownerEP := c.findOutputRecordAndAuditMeta(cleanID)
	mediaOpts := ColabOneOutputMediaOptions{
		RuntimeOnly:   shareID != "",
		AllowLocalAPI: true,
		Endpoint:      ownerEP,
	}
	preMeta, metaErr := c.ResolveOutputMediaMetaWithOptions(ctx, cleanID, mediaOpts)
	if metaErr != nil {
		return nil, 0, fmt.Errorf("读取待精修成片失败：%w", metaErr)
	}
	if preMeta == nil || !strings.HasPrefix(strings.ToLower(strings.TrimSpace(preMeta.Mime)), "image/") {
		return nil, 0, errors.New("仅支持对图像成片执行手部精修")
	}
	if preMeta.Size <= 0 || preMeta.Size > colabOneFashionModelMaxImageBytes {
		return nil, 0, errors.New("待精修图像为空或超过 24 MB 上限")
	}
	imgBuf := &colabOneBoundedBufferWriter{
		maxBytes: colabOneFashionModelMaxImageBytes,
		errLimit: errors.New("待精修图像超过 24 MB 上限"),
	}
	mediaMeta, err := c.StreamOutputMediaToWriter(ctx, cleanID, imgBuf, mediaOpts)
	if err != nil {
		return nil, 0, fmt.Errorf("读取待精修成片失败：%w", err)
	}
	origBytes := imgBuf.buf.Bytes()
	if len(origBytes) == 0 {
		return nil, 0, errors.New("待精修图像数据为空")
	}
	if _, valErr := validateFashionImageBytes(origBytes); valErr != nil {
		return nil, 0, fmt.Errorf("待精修图像校验失败：%w", valErr)
	}
	srcImg, _, decErr := image.Decode(bytes.NewReader(origBytes))
	if decErr != nil {
		return nil, 0, fmt.Errorf("解码待精修图像失败：%w", decErr)
	}
	workRGBA := cloneImageToRGBA(srcImg)
	imgW, imgH := workRGBA.Bounds().Dx(), workRGBA.Bounds().Dy()
	if imgW < 64 || imgH < 64 {
		return nil, 0, errors.New("图像分辨率过低，无法进行手部精修")
	}

	effectiveAudience := strings.ToLower(strings.TrimSpace(audienceHint))
	if (effectiveAudience == "" || effectiveAudience == "auto") && auditMeta != nil && auditMeta.Audience != "" {
		effectiveAudience = auditMeta.Audience
	}
	if effectiveAudience == "" {
		effectiveAudience = "auto"
	}

	// If no hand landmarks were persisted on the record and Colab runtime is online,
	// perform a lightweight CPU-only MediaPipe 468-pt + 21-pt inspection (~0.3s, zero VRAM).
	if (auditMeta == nil || len(auditMeta.Hands) == 0) && shareID == "" {
		if progressCb != nil {
			progressCb(0.15, "正在通过 MediaPipe 定位人脸与手部坐标...")
		}
		if remoteAudit := c.tryRemoteCPUInspectHands(ctx, origBytes, effectiveAudience, ownerEP); remoteAudit != nil && len(remoteAudit.Hands) > 0 {
			auditMeta = remoteAudit
			if (effectiveAudience == "" || effectiveAudience == "auto") && remoteAudit.Audience != "" {
				effectiveAudience = remoteAudit.Audience
			}
		}
	}

	if auditMeta != nil {
		auditMeta = scaleColabOneHandAuditMeta(auditMeta, imgW, imgH)
	}

	client := c.aiProviderClient()
	refinedHandsCount := 0
	var finalBytes []byte
	outExt := "png"
	outMime := "image/png"

	if auditMeta != nil && len(auditMeta.Hands) > 0 {
		var facePtr *[4]float64
		if auditMeta.HasFace {
			fb := auditMeta.FaceBBox
			facePtr = &fb
		}
		// Prioritize flagged hands first, capped at 2 hands per shot.
		ordered := make([]colabOneHandAuditHand, 0, len(auditMeta.Hands))
		for _, h := range auditMeta.Hands {
			if h.Flagged {
				ordered = append(ordered, h)
			}
		}
		for _, h := range auditMeta.Hands {
			if !h.Flagged {
				ordered = append(ordered, h)
			}
		}
		if len(ordered) > colabOneGoHandRefineMaxHands {
			ordered = ordered[:colabOneGoHandRefineMaxHands]
		}

		// Cluster 2 hands into ONE joint single-pass refinement whenever they fit in one square crop
		// (halves API cost/latency, guarantees bilateral left-right symmetry, and eliminates
		// overlapping stitch ghosting between adjacent or touching fingers).
		groups := groupColabOneGoHandsForJointRefine(imgW, imgH, ordered, facePtr)
		for gIdx, grp := range groups {
			if err := ctx.Err(); err != nil {
				return nil, 0, err
			}
			handBoxes := make([][4]float64, 0, len(grp))
			for _, h := range grp {
				handBoxes = append(handBoxes, h.BBox)
			}
			if progressCb != nil {
				p := 0.22 + 0.68*(float64(gIdx)/float64(len(groups)))
				if len(grp) >= 2 {
					progressCb(p, fmt.Sprintf("正在通过 %s 执行双手联合单次精修（保持左右对称）...", fashionTryonProviderLabel(pid)))
				} else {
					progressCb(p, fmt.Sprintf("正在通过 %s 局部精修第 %d/%d 处手部...", fashionTryonProviderLabel(pid), gIdx+1, len(groups)))
				}
			}
			cropBox, includesFace := computeColabOneGoJointHandsCropBox(imgW, imgH, handBoxes, facePtr)
			uploadW, uploadH := computeColabOneGoAPIRenderSize(cropBox)
			reqW, reqH := computeColabOneGoAPIRenderSizeForProvider(pid, cropBox)
			sub := image.NewRGBA(image.Rect(0, 0, cropBox.Dx(), cropBox.Dy()))
			draw.Draw(sub, sub.Bounds(), workRGBA, cropBox.Min, draw.Src)
			resizedCrop := resizeRGBABilinear(sub, uploadW, uploadH)

			var cropPNG bytes.Buffer
			if encErr := png.Encode(&cropPNG, resizedCrop); encErr != nil {
				return nil, 0, encErr
			}

			var maskPNG []byte
			useNativeMask := pid == aiprovider.ColabOneProviderOpenAI
			if useNativeMask {
				alpha := buildColabOneGoJointHandsMaskAlphaWithHands(
					imgW, imgH, cropBox, grp, facePtr,
					uploadW, uploadH,
				)
				var maskErr error
				maskPNG, maskErr = encodeOpenAIAlphaMaskPNG(alpha, uploadW, uploadH)
				if maskErr != nil {
					return nil, 0, maskErr
				}
			}

			prompt := buildColabOneGoAPIHandRefinePrompt(effectiveAudience, true, includesFace, useNativeMask, len(grp))
			imgs, apiErr := client.GenerateOrEditImages(ctx, prof, aiprovider.ColabOneImageGenRequest{
				Prompt:  prompt,
				Width:   reqW,
				Height:  reqH,
				Quality: "high",
				Count:   1,
				References: []aiprovider.ColabOneReferenceImage{
					{
						Filename: fmt.Sprintf("hand_crop_%d.png", gIdx+1),
						MIME:     "image/png",
						Data:     cropPNG.Bytes(),
						Role:     "source",
					},
				},
				Mask:         maskPNG,
				MaskFilename: fmt.Sprintf("hand_mask_%d.png", gIdx+1),
			})
			if apiErr != nil {
				if resolved.UsingHostKey {
					return nil, 0, sanitizeShareHostProviderError(apiErr, prof)
				}
				return nil, 0, apiErr
			}
			if len(imgs) == 0 || len(imgs[0].Data) == 0 {
				return nil, 0, errors.New("API 未返回精修后的手部图像")
			}
			patchImg, _, pDecErr := image.Decode(bytes.NewReader(imgs[0].Data))
			if pDecErr != nil {
				return nil, 0, fmt.Errorf("解码手部精修结果失败：%w", pDecErr)
			}
			workRGBA = stitchColabOneGoJointHandsPatchWithHands(workRGBA, patchImg, cropBox, grp, facePtr)
			refinedHandsCount += len(grp)
		}
		var outBuf bytes.Buffer
		if encErr := png.Encode(&outBuf, workRGBA); encErr != nil {
			return nil, 0, encErr
		}
		finalBytes = outBuf.Bytes()
	} else {
		// Fallback when Colab is offline and image has no stored hand landmarks:
		// high-fidelity localized hand-only instruction edit on the full frame.
		if progressCb != nil {
			progressCb(0.35, fmt.Sprintf("正在通过 %s 执行整图手部定向精修...", fashionTryonProviderLabel(pid)))
		}
		prompt := buildColabOneGoAPIHandRefinePrompt(effectiveAudience, false, true, false, 2)
		fullReqW, fullReqH := imgW, imgH
		if pid == aiprovider.ColabOneProviderVolcengine && imgW*imgH < 3686400 {
			fullReqW, fullReqH = computeColabOneGoAPIRenderSizeForProvider(pid, image.Rect(0, 0, imgW, imgH))
		}
		imgs, apiErr := client.GenerateOrEditImages(ctx, prof, aiprovider.ColabOneImageGenRequest{
			Prompt:  prompt,
			Width:   fullReqW,
			Height:  fullReqH,
			Quality: "high",
			Count:   1,
			References: []aiprovider.ColabOneReferenceImage{
				{
					Filename: "source_shot.png",
					MIME:     mediaMeta.Mime,
					Data:     origBytes,
					Role:     "source",
				},
			},
		})
		if apiErr != nil {
			if resolved.UsingHostKey {
				return nil, 0, sanitizeShareHostProviderError(apiErr, prof)
			}
			return nil, 0, apiErr
		}
		if len(imgs) == 0 || len(imgs[0].Data) == 0 {
			return nil, 0, errors.New("API 未返回精修后的图像")
		}
		finalBytes = imgs[0].Data
		if ext := strings.ToLower(strings.TrimPrefix(strings.TrimSpace(imgs[0].Ext), ".")); ext != "" {
			outExt = ext
		}
		if m := strings.TrimSpace(imgs[0].MIME); m != "" {
			outMime = m
		}
		refinedHandsCount = 1
	}

	if progressCb != nil {
		progressCb(0.92, "正在保存手部精修成片...")
	}
	origFilename := mediaMeta.Filename
	wfID := "fashion-tryon-h3"
	wfName := "AI 模特换装棚拍 · 手部精修"
	recTaskID := taskID
	origEngine := ""
	origEngineLabel := ""
	origModelName := ""
	origGPUName := ""
	var origCreatedAt, origElapsed, origCU, origCURate float64
	var origCUEstimated bool
	if outRec != nil {
		if fn := asTrimmedString(outRec["filename"]); fn != "" {
			origFilename = fn
		}
		if wid := asTrimmedString(outRec["workflow_id"]); wid != "" {
			wfID = wid
		}
		if wn := asTrimmedString(outRec["workflow_name"]); wn != "" {
			wfName = wn
		}
		if origTID := asTrimmedString(outRec["task_id"]); origTID != "" {
			recTaskID = origTID
		}
		origEngine = asTrimmedString(outRec["engine"])
		origEngineLabel = asTrimmedString(outRec["engine_label"])
		origModelName = asTrimmedString(outRec["model_name"])
		origGPUName = asTrimmedString(outRec["gpu_name"])
		origCreatedAt, _ = asFloat(outRec["created_at"])
		origElapsed, _ = asFloat(outRec["elapsed"])
		origCU, _ = asFloat(outRec["cu_consumed"])
		origCURate, _ = asFloat(outRec["cu_rate"])
		origCUEstimated = asBool(outRec["cu_estimated"])
		if rcMap := asMap(outRec["run_config"]); len(rcMap) > 0 {
			if origEngine == "" {
				origEngine = asTrimmedString(rcMap["engine"])
			}
			if origEngineLabel == "" {
				origEngineLabel = asTrimmedString(rcMap["engine_label"])
			}
			if origModelName == "" {
				origModelName = asTrimmedString(rcMap["model_name"])
			}
			if origGPUName == "" {
				origGPUName = asTrimmedString(rcMap["gpu_name"])
			}
		}
	}
	refineElapsed := time.Since(startedAt).Seconds()
	totalElapsed := refineElapsed
	if replaceSource && origElapsed > 0 {
		totalElapsed = origElapsed + refineElapsed
	}
	saveRec := ColabOneLocalAPIOutputRecord{
		WorkflowID:           wfID,
		WorkflowName:         wfName,
		Kind:                 "image",
		Filename:             buildRefinedHandFilename(origFilename, outExt),
		Extension:            outExt,
		Mime:                 outMime,
		Elapsed:              totalElapsed,
		CUConsumed:           origCU,
		CURate:               origCURate,
		CUEstimated:          origCUEstimated,
		GPUName:              origGPUName,
		ProviderName:         fashionTryonProviderLabel(pid) + " · 手部精修",
		Engine:               origEngine,
		EngineLabel:          origEngineLabel,
		ModelName:            origModelName,
		HandRefiner:          "api_" + pid,
		HandRefinerLabel:     canonicalHandRefinerLabel("api_" + pid),
		TaskID:               recTaskID,
		RefinedFromOutputID:  cleanID,
		ReplacesSourceOutput: replaceSource,
	}
	if replaceSource && origCreatedAt > 0 {
		saveRec.CreatedAt = origCreatedAt
	}
	saved, saveErr := c.saveLocalTaskOutputWithOptions(ctx, taskID, saveRec, finalBytes, shareID != "")
	if saveErr != nil {
		return nil, 0, fmt.Errorf("保存手部精修结果失败：%w", saveErr)
	}
	if outRec != nil {
		if rcMap := asMap(outRec["run_config"]); len(rcMap) > 0 && recTaskID != "" {
			if parsedRC, ok := runConfigFromMap(rcMap); ok {
				c.recordTaskRunProvenance(recTaskID, parsedRC)
			}
		}
	}
	c.linkOutputToProvenanceGroup(saved.ID, recTaskID, cleanID)
	c.updateTaskHandRefinerProvenance(recTaskID, cleanID, "api_"+pid)
	if replaceSource {
		c.cleanupSupersededHandRefineSource(ctx, cleanID, ownerEP)
	}
	return saved, refinedHandsCount, nil
}

// cleanupSupersededHandRefineSource removes the pre-refinement unrefined source output after
// a third-party API relay hand refinement has durably saved its replacement, so only the
// refined artifact remains on disk, in snapshots, and (best-effort) on the remote runtime.
func (c *ColabOneController) cleanupSupersededHandRefineSource(ctx context.Context, sourceOutputID, endpoint string) {
	cleanID := strings.ToLower(strings.TrimSpace(sourceOutputID))
	if !reHex32ID.MatchString(cleanID) {
		return
	}
	if c.hasLocalAPIOutput(cleanID) {
		_, _ = c.deleteLocalAPIOutput(cleanID)
	}
	c.evictLocalOutputCache(cleanID)
	c.pruneOutputFromSnapshot(cleanID)
	c.removeDriveOutputRecord(cleanID)

	targetEP := strings.TrimSpace(endpoint)
	delEP := ""
	gpuReady := false
	c.mu.Lock()
	activeRT := asMap(c.data["runtime"])
	activeEP := asTrimmedString(activeRT["id"])
	if targetEP != "" && targetEP != activeEP {
		if st := c.instanceStates[targetEP]; st != nil {
			if len(st.ComfyOutputs) > 0 {
				kept := make([]any, 0, len(st.ComfyOutputs))
				for _, raw := range st.ComfyOutputs {
					if strings.EqualFold(strings.TrimSpace(asString(asMap(raw)["id"])), cleanID) {
						continue
					}
					kept = append(kept, raw)
				}
				st.ComfyOutputs = kept
			}
			if asString(asMap(st.Runtime)["state"]) == "ready" {
				gpuReady = true
				delEP = targetEP
			}
		}
	} else {
		gpuReady = asString(activeRT["state"]) == "ready"
	}
	c.mu.Unlock()
	if gpuReady && c.provider != nil {
		delCtx, cancel := context.WithTimeout(ctx, 15*time.Second)
		defer cancel()
		_, _ = c.remote(delCtx, "DELETE", "comfyui/outputs/"+cleanID, nil, delEP, 15*time.Second)
	}
}

// handleFashionOutputRefineHands handles on-demand single-image hand refinement from the
// Output Gallery lightbox using the user's local OpenAI or Volcengine API key (never sent to Colab).
func (c *ColabOneController) handleFashionOutputRefineHands(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	if shareID != "" {
		return nil, errors.New("分享访问模式暂不支持手部精修")
	}
	allowLoopback := !asBool(payload["_forbid_loopback"])
	outputID := strings.ToLower(strings.TrimSpace(asString(payload["output_id"])))
	providerID := normalizeHandRefineProviderID(asString(payload["provider_id"]))
	audience := asTrimmedString(payload["audience"])

	if !reHex32ID.MatchString(outputID) {
		return nil, errors.New("产物编号不合法")
	}
	if providerID == "" {
		return nil, errors.New("请选择有效的手部精修 API 服务商（OpenAI 或 字节火山方舟 Seedream）")
	}

	reqCtx, cancel := context.WithTimeout(ctx, 180*time.Second)
	defer cancel()

	providerLabel := fashionTryonProviderLabel(providerID)
	task, taskCtx := c.startLocalTask("comfyui_run", "fashion-tryon-h3", "手部精修 · "+providerLabel, "单图局部手部精修")
	combinedCtx, stopCombine := context.WithCancel(reqCtx)
	defer stopCombine()
	stopWatch := context.AfterFunc(taskCtx, stopCombine)
	defer stopWatch()

	c.log(fmt.Sprintf("已启动单图手部精修（%s · 产物 %s）", providerLabel, outputID[:8]), "AI 换装", "info")
	saved, refinedHands, refineErr := c.refineOutputHandsWithAPI(
		combinedCtx,
		outputID,
		providerID,
		audience,
		shareID,
		false,
		allowLoopback,
		task.ID,
		false,
		func(progress float64, msg string) {
			c.updateLocalTask(task.ID, progress, msg, msg, "info")
		},
	)
	if refineErr != nil {
		if errors.Is(refineErr, context.Canceled) {
			c.finishLocalTask(task.ID, "cancelled", "手部精修已取消", "")
		} else {
			c.finishLocalTask(task.ID, "failed", "手部精修失败", refineErr.Error())
		}
		return nil, refineErr
	}

	doneMsg := fmt.Sprintf("手部精修完成（%s · 已保存 %s）", providerLabel, saved.Filename)
	c.finishLocalTask(task.ID, "completed", doneMsg, "")
	c.log(doneMsg, "AI 换装", "info")
	return map[string]any{
		"ok":            true,
		"output_id":     saved.ID,
		"output":        saved.toOutputMap(),
		"provider_id":   providerID,
		"refined_hands": refinedHands,
	}, nil
}

// collectPendingAPIHandRefinementsLocked inspects incoming remote comfy_outputs for
// Scheme B outputs marked `hand_audit.refiner_pending = true` so the local Go desktop
// controller automatically refines them using local vault.enc API keys.
func (c *ColabOneController) collectPendingAPIHandRefinementsLocked(outputs []any) {
	if len(outputs) == 0 {
		return
	}
	accountGen := c.accountGen.Load()
	accountKey := c.currentDriveAccountKeyLocked()
	for _, raw := range outputs {
		item := asMap(raw)
		if item == nil {
			continue
		}
		id := strings.ToLower(strings.TrimSpace(asString(item["id"])))
		if !reHex32ID.MatchString(id) {
			continue
		}
		audit := parseColabOneHandAuditMeta(item["hand_audit"])
		if audit == nil || !audit.RefinerPending {
			continue
		}
		pid := normalizeHandRefineProviderID(audit.RefinerEngine)
		if pid == "" {
			continue
		}
		c.pendingHandRefineRelay = append(c.pendingHandRefineRelay, colabOneHandRefineRelayItem{
			OutputID:      id,
			ProviderID:    pid,
			Audience:      audit.Audience,
			AccountKey:    accountKey,
			AccountGen:    accountGen,
			HasAccountGen: true,
		})
	}
}

func (c *ColabOneController) resetAPIHandRefineRelayForAccountSwitch() {
	c.handRefineRelayMu.Lock()
	c.handRefineRelayQueue = nil
	c.handRefineRelayQueued = nil
	cancel := c.handRefineRelayCancel
	c.handRefineRelayCancel = nil
	c.handRefineRelayMu.Unlock()
	if cancel != nil {
		cancel()
	}
}

func (c *ColabOneController) triggerBackgroundAPIHandRefineRelay(items []colabOneHandRefineRelayItem) {
	if len(items) == 0 {
		return
	}
	if (c.stop != nil && c.stop.IsSet()) || (c.rootCtx != nil && c.rootCtx.Err() != nil) {
		return
	}
	accountGen := c.accountGen.Load()
	accountKey := c.currentDriveAccountKey()
	if c.accountGen.Load() != accountGen {
		return
	}

	// Filter already-refined outputs before acquiring handRefineRelayMu so lock ordering stays flat.
	filtered := make([]colabOneHandRefineRelayItem, 0, len(items))
	for _, raw := range items {
		if raw.HasAccountGen && raw.AccountGen != accountGen {
			continue
		}
		if raw.AccountKey != "" && accountKey != "" && raw.AccountKey != accountKey {
			continue
		}
		cleanID := strings.ToLower(strings.TrimSpace(raw.OutputID))
		pid := normalizeHandRefineProviderID(raw.ProviderID)
		if !reHex32ID.MatchString(cleanID) || pid == "" {
			continue
		}
		if c.hasLocalRefinedOutputForSource(cleanID) {
			continue
		}
		filtered = append(filtered, colabOneHandRefineRelayItem{
			OutputID:      cleanID,
			ProviderID:    pid,
			Audience:      raw.Audience,
			AccountKey:    accountKey,
			AccountGen:    accountGen,
			HasAccountGen: true,
		})
	}
	if len(filtered) == 0 {
		return
	}

	startWorker := false
	addedKeys := make([]string, 0, len(filtered))
	addedItems := make([]colabOneHandRefineRelayItem, 0, len(filtered))
	c.handRefineRelayMu.Lock()
	if c.accountGen.Load() != accountGen {
		c.handRefineRelayMu.Unlock()
		return
	}
	if c.handRefineRelayQueued == nil {
		c.handRefineRelayQueued = make(map[string]bool)
	}
	if len(c.handRefineRelayQueued)+len(filtered) > colabOneHandRefineRelayMaxQueued {
		inQueue := make(map[string]bool, len(c.handRefineRelayQueue))
		for _, qi := range c.handRefineRelayQueue {
			inQueue[fmt.Sprintf("%d|%s|%s|%s", qi.AccountGen, qi.AccountKey, qi.ProviderID, qi.OutputID)] = true
		}
		evictTarget := len(c.handRefineRelayQueued) + len(filtered) - colabOneHandRefineRelayMaxQueued
		if evictTarget > 0 {
			evictable := make([]string, 0, len(c.handRefineRelayQueued))
			for k := range c.handRefineRelayQueued {
				if !inQueue[k] {
					evictable = append(evictable, k)
				}
			}
			sort.Strings(evictable)
			for i := 0; i < len(evictable) && i < evictTarget; i++ {
				delete(c.handRefineRelayQueued, evictable[i])
			}
		}
	}
	for _, item := range filtered {
		qKey := fmt.Sprintf("%d|%s|%s|%s", accountGen, accountKey, item.ProviderID, item.OutputID)
		if c.handRefineRelayQueued[qKey] {
			continue
		}
		c.handRefineRelayQueued[qKey] = true
		c.handRefineRelayQueue = append(c.handRefineRelayQueue, item)
		addedKeys = append(addedKeys, qKey)
		addedItems = append(addedItems, item)
	}
	if len(c.handRefineRelayQueue) > 0 && !c.handRefineRelayActive {
		c.handRefineRelayActive = true
		startWorker = true
	}
	c.handRefineRelayMu.Unlock()

	if startWorker {
		if !c.spawn(func() {
			c.runAPIHandRefineRelayWorker()
		}) {
			c.handRefineRelayMu.Lock()
			c.handRefineRelayActive = false
			for _, qKey := range addedKeys {
				delete(c.handRefineRelayQueued, qKey)
			}
			for _, added := range addedItems {
				for i, qItem := range c.handRefineRelayQueue {
					if qItem == added {
						c.handRefineRelayQueue = append(c.handRefineRelayQueue[:i], c.handRefineRelayQueue[i+1:]...)
						break
					}
				}
			}
			c.handRefineRelayMu.Unlock()
		}
	}
}

func (c *ColabOneController) runAPIHandRefineRelayWorker() {
	released := false
	defer func() {
		if !released {
			c.handRefineRelayMu.Lock()
			c.handRefineRelayCancel = nil
			c.handRefineRelayActive = false
			c.handRefineRelayMu.Unlock()
		}
	}()

	for {
		c.handRefineRelayMu.Lock()
		if (c.stop != nil && c.stop.IsSet()) || (c.rootCtx != nil && c.rootCtx.Err() != nil) {
			c.handRefineRelayQueue = nil
			c.handRefineRelayQueued = nil
			c.handRefineRelayCancel = nil
			c.handRefineRelayActive = false
			released = true
			c.handRefineRelayMu.Unlock()
			return
		}
		if len(c.handRefineRelayQueue) == 0 {
			c.handRefineRelayCancel = nil
			c.handRefineRelayActive = false
			released = true
			c.handRefineRelayMu.Unlock()
			return
		}
		item := c.handRefineRelayQueue[0]
		c.handRefineRelayQueue = c.handRefineRelayQueue[1:]
		baseCtx := c.rootCtx
		if baseCtx == nil {
			baseCtx = context.Background()
		}
		runCtx, cancel := context.WithTimeout(baseCtx, 180*time.Second)
		c.handRefineRelayCancel = cancel
		c.handRefineRelayMu.Unlock()

		if c.accountGen.Load() != item.AccountGen {
			cancel()
			continue
		}
		if c.hasLocalRefinedOutputForSource(item.OutputID) {
			cancel()
			continue
		}
		providerLabel := fashionTryonProviderLabel(item.ProviderID)
		relayShareID := ""
		relayShareLabel := ""
		relayAllowHostKeys := false
		relayAllowLoopback := true
		srcTID := ""
		if srcRec, _, _ := c.findOutputRecordAndAuditMeta(item.OutputID); srcRec != nil {
			srcTID = asTrimmedString(srcRec["task_id"])
		}
		if sid, sLabel, isExt := c.lookupShareOriginForNotification(srcTID, []string{item.OutputID}); isExt {
			if sid == "" {
				c.log(fmt.Sprintf("跳过外部分享的 %s 自动接力手部精修（%s）：无法确认所属分享权限", providerLabel, item.OutputID[:8]), "AI 换装", "warning")
				cancel()
				continue
			}
			allowExt, allowHost, ok := c.lookupShareExternalAPIPolicy(sid)
			if !ok || !allowExt {
				c.log(fmt.Sprintf("跳过分享 %s 的 %s 自动接力手部精修（%s）：该分享未开放外部 API 权限", sid, providerLabel, item.OutputID[:8]), "AI 换装", "warning")
				cancel()
				continue
			}
			relayShareID = sid
			relayShareLabel = sLabel
			relayAllowHostKeys = allowHost
			relayAllowLoopback = false
		}
		resolved := c.resolveAIProviderForScope(relayShareID, item.ProviderID, relayAllowHostKeys)
		prof := resolved.Profile
		if prof.APIKey == "" && ((!relayAllowLoopback && !resolved.UsingHostKey) || !live.IsColabOneLoopbackURL(prof.BaseURL)) {
			c.log(fmt.Sprintf("跳过本机 %s 自动接力手部精修（%s）：尚未配置可用官方 API Key", providerLabel, item.OutputID[:8]), "AI 换装", "warning")
			cancel()
			continue
		}
		task, taskCtx := c.startLocalTask(
			"comfyui_run",
			"fashion-tryon-h3",
			"自动接力手部精修 · "+providerLabel,
			fmt.Sprintf("正在为远端成片 %s 执行本机 %s 手部精修", item.OutputID[:8], providerLabel),
		)
		if relayShareID != "" {
			c.recordShareTaskOrigin(task.ID, relayShareID, relayShareLabel)
		}
		combinedCtx, stopCombine := context.WithCancel(runCtx)
		stopWatch := context.AfterFunc(taskCtx, stopCombine)

		saved, _, err := c.refineOutputHandsWithAPI(
			combinedCtx,
			item.OutputID,
			item.ProviderID,
			item.Audience,
			relayShareID,
			relayAllowHostKeys,
			relayAllowLoopback,
			task.ID,
			true,
			func(progress float64, msg string) {
				c.updateLocalTask(task.ID, progress, msg, msg, "info")
			},
		)
		stopWatch()
		stopCombine()
		cancel()

		if err != nil {
			c.finishLocalTask(task.ID, "failed", "自动接力手部精修失败", err.Error())
			c.log(fmt.Sprintf("本机 %s 自动接力手部精修失败（%s）：%v", providerLabel, item.OutputID[:8], err), "AI 换装", "warning")
			continue
		}
		doneMsg := fmt.Sprintf("本机 %s 自动接力手部精修完成：%s", providerLabel, saved.Filename)
		c.finishLocalTask(task.ID, "completed", doneMsg, "")
		c.log(doneMsg, "AI 换装", "info")
	}
}
