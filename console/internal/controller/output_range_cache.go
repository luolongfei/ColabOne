package controller

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
)

const (
	colabOneRangeCacheVersion                  = 1
	colabOneRangeCacheDirName                  = "blocks"
	colabOneRangeCacheIndexName                = "blocks-index.json"
	colabOneMediaRangeCacheMinFileBytes  int64 = 4 << 20   // Strictly > 4 MiB activates block cache
	colabOneMediaRangeBlockBytes         int64 = 2 << 20   // 2 MiB aligned blocks
	colabOneRangeCacheMaxBytes           int64 = 512 << 20 // 512 MiB total across cached blocks
	colabOneRangeCacheMaxEntries               = 512       // Max cached blocks
	colabOneRangeCachePrefetchConcurrency      = 2         // Global concurrent prefetch cap
	colabOneRangeCachePrefetchMinWindow  int64 = 512 << 10 // Minimum served range for lookahead prefetch
	colabOneRangeCacheBlockFetchTimeout        = 60 * time.Second
	colabOneRangeCachePrefetchTimeout          = 45 * time.Second
	colabOneRangeCacheTouchFlushInterval       = 5 * time.Second
)

type colabOneOutputRangeBlockEntry struct {
	ID         string  `json:"id"`
	BlockIdx   int64   `json:"block_idx"`
	FileSize   int64   `json:"file_size"`
	BlockLen   int64   `json:"block_len"`
	SHA256     string  `json:"sha256,omitempty"`
	LastAccess float64 `json:"last_access"`
	CreatedAt  float64 `json:"created_at"`
}

func (e *colabOneOutputRangeBlockEntry) clone() *colabOneOutputRangeBlockEntry {
	if e == nil {
		return nil
	}
	cp := *e
	return &cp
}

type colabOneOutputRangeCacheIndex struct {
	Version int                                       `json:"version"`
	Entries map[string]*colabOneOutputRangeBlockEntry `json:"entries"`
}

type colabOneOutputRangeBlockFlight struct {
	done       chan struct{}
	cancel     context.CancelFunc
	waiters    int
	prefetch   bool
	cancelled  bool
	evicted    bool
	finished   bool
	actualSize int64
	usedSource string
	err        error
}

func newEmptyOutputRangeCacheIndex() *colabOneOutputRangeCacheIndex {
	return &colabOneOutputRangeCacheIndex{
		Version: colabOneRangeCacheVersion,
		Entries: make(map[string]*colabOneOutputRangeBlockEntry),
	}
}

func outputRangeBlockKey(cleanID string, blockIdx int64) string {
	return fmt.Sprintf("%s:%d", cleanID, blockIdx)
}

func outputRangeBlockFilename(cleanID string, blockIdx int64) string {
	return fmt.Sprintf("%s-%d.blk", cleanID, blockIdx)
}

func outputRangeBlockFlightKey(source, cleanID string, blockIdx int64) string {
	if source == "drive" {
		return fmt.Sprintf("drive:%s:%d", cleanID, blockIdx)
	}
	return fmt.Sprintf("runtime:%s:%d", cleanID, blockIdx)
}

func parseOutputRangeBlockFilename(name string) (cleanID string, blockIdx int64, ok bool) {
	lower := strings.ToLower(strings.TrimSpace(name))
	if !strings.HasSuffix(lower, ".blk") {
		return "", 0, false
	}
	stem := lower[:len(lower)-4]
	dash := strings.IndexByte(stem, '-')
	if dash <= 0 || dash+1 >= len(stem) {
		return "", 0, false
	}
	id := stem[:dash]
	if !reHex32ID.MatchString(id) {
		return "", 0, false
	}
	idx, err := strconv.ParseInt(stem[dash+1:], 10, 64)
	if err != nil || idx < 0 {
		return "", 0, false
	}
	return id, idx, true
}

func expectedRangeBlockBounds(fileSize, blockIdx int64) (blockStart, blockEnd, blockLen int64, ok bool) {
	if fileSize <= 0 || blockIdx < 0 || blockIdx > math.MaxInt64/colabOneMediaRangeBlockBytes {
		return 0, 0, 0, false
	}
	blockStart = blockIdx * colabOneMediaRangeBlockBytes
	if blockStart < 0 || blockStart >= fileSize {
		return 0, 0, 0, false
	}
	blockEnd = blockStart + colabOneMediaRangeBlockBytes - 1
	if blockEnd >= fileSize {
		blockEnd = fileSize - 1
	}
	blockLen = blockEnd - blockStart + 1
	if blockLen <= 0 || blockLen > colabOneMediaRangeBlockBytes {
		return 0, 0, 0, false
	}
	return blockStart, blockEnd, blockLen, true
}

func isOpenEndedByteRange(hdr string) bool {
	trimmed := strings.TrimSpace(hdr)
	const prefix = "bytes="
	if len(trimmed) < len(prefix) || !strings.EqualFold(trimmed[:len(prefix)], prefix) {
		return false
	}
	spec := strings.TrimSpace(trimmed[len(prefix):])
	if spec == "" || strings.Contains(spec, ",") {
		return false
	}
	dash := strings.IndexByte(spec, '-')
	if dash <= 0 {
		return false
	}
	startStr := strings.TrimSpace(spec[:dash])
	endStr := strings.TrimSpace(spec[dash+1:])
	return startStr != "" && endStr == ""
}

func (c *ColabOneController) outputRangeCacheDir() string {
	parent := c.outputCacheDir()
	if parent == "" {
		return ""
	}
	return filepath.Join(parent, colabOneRangeCacheDirName)
}

func (c *ColabOneController) outputRangeCacheIndexPath() string {
	dir := c.outputRangeCacheDir()
	if dir == "" {
		return ""
	}
	return filepath.Join(dir, colabOneRangeCacheIndexName)
}

func (c *ColabOneController) isSafeRangeCacheDirs() (parentDir, blocksDir string, ok bool) {
	parentDir = c.outputCacheDir()
	if parentDir == "" || !isSafeCacheDir(parentDir) {
		return "", "", false
	}
	blocksDir = filepath.Join(parentDir, colabOneRangeCacheDirName)
	if !isSafeCacheDir(blocksDir) {
		return "", "", false
	}
	return parentDir, blocksDir, true
}

func (c *ColabOneController) outputRangeCacheLimits() (maxBytes int64, maxEntries int) {
	maxBytes = c.outputRangeCacheMaxBytes
	if maxBytes <= 0 {
		maxBytes = colabOneRangeCacheMaxBytes
	}
	maxEntries = c.outputRangeCacheMaxEntries
	if maxEntries <= 0 {
		maxEntries = colabOneRangeCacheMaxEntries
	}
	return maxBytes, maxEntries
}

func (c *ColabOneController) outputRangeCacheMinFileSize() int64 {
	if c.outputRangeCacheMinFileBytes > 0 {
		return c.outputRangeCacheMinFileBytes
	}
	return colabOneMediaRangeCacheMinFileBytes
}

func (c *ColabOneController) outputRangePrefetchSemaphoreLocked() chan struct{} {
	if c.outputRangeCachePrefetchSem == nil {
		c.outputRangeCachePrefetchSem = make(chan struct{}, colabOneRangeCachePrefetchConcurrency)
	}
	return c.outputRangeCachePrefetchSem
}

func (c *ColabOneController) canUseOutputRangeCache(
	meta *ColabOneOutputMediaMeta,
	opts ColabOneOutputMediaOptions,
	isRange bool,
) bool {
	if !isRange || opts.RuntimeOnly || meta == nil {
		return false
	}
	if meta.Source != "drive" && meta.Source != "runtime" {
		return false
	}
	if !reHex32ID.MatchString(meta.ID) {
		return false
	}
	if meta.Size <= c.outputRangeCacheMinFileSize() {
		return false
	}
	if c.outputCacheDir() == "" || c.isControllerClosed() {
		return false
	}
	return true
}

func (c *ColabOneController) sweepUnindexedRangeCacheFilesLocked(idx *colabOneOutputRangeCacheIndex) {
	_, blocksDir, ok := c.isSafeRangeCacheDirs()
	if !ok {
		return
	}
	entries, err := os.ReadDir(blocksDir)
	if err != nil {
		return
	}
	for _, de := range entries {
		name := de.Name()
		if strings.HasPrefix(name, ".save-") || strings.HasPrefix(name, ".rngblk-") {
			continue
		}
		cleanID, blockIdx, parsed := parseOutputRangeBlockFilename(name)
		if !parsed {
			continue
		}
		key := outputRangeBlockKey(cleanID, blockIdx)
		if idx != nil && idx.Entries != nil {
			if entry, exists := idx.Entries[key]; exists && entry != nil {
				continue
			}
		}
		removeRegularNonSymlinkFile(filepath.Join(blocksDir, name))
	}
}

func (c *ColabOneController) sweepStaleRangeCacheTempFilesLocked(skipBase string) {
	if len(c.outputRangeCacheInflight) > 0 {
		return
	}
	_, blocksDir, ok := c.isSafeRangeCacheDirs()
	if !ok {
		return
	}
	entries, err := os.ReadDir(blocksDir)
	if err != nil {
		return
	}
	for _, de := range entries {
		name := de.Name()
		if skipBase != "" && name == skipBase {
			continue
		}
		if (strings.HasPrefix(name, ".rngblk-") || strings.HasPrefix(name, ".save-")) && strings.HasSuffix(name, ".tmp") {
			removeRegularNonSymlinkFile(filepath.Join(blocksDir, name))
		}
	}
}

func (c *ColabOneController) loadOutputRangeCacheIndexLocked() *colabOneOutputRangeCacheIndex {
	return c.loadOutputRangeCacheIndexLockedSkipTemp("")
}

func (c *ColabOneController) loadOutputRangeCacheIndexLockedSkipTemp(skipTmpBase string) *colabOneOutputRangeCacheIndex {
	if c.outputRangeCacheIndex != nil {
		return c.outputRangeCacheIndex
	}
	idx := newEmptyOutputRangeCacheIndex()
	_, blocksDir, ok := c.isSafeRangeCacheDirs()
	idxPath := c.outputRangeCacheIndexPath()
	if !ok || blocksDir == "" || idxPath == "" {
		c.outputRangeCacheIndex = idx
		return idx
	}
	c.sweepStaleRangeCacheTempFilesLocked(skipTmpBase)
	if !isSafeCacheFileTarget(idxPath) {
		c.outputRangeCacheIndex = idx
		return idx
	}
	lfi, lstatErr := os.Lstat(idxPath)
	if lstatErr != nil || lfi.Mode()&os.ModeSymlink != 0 || !lfi.Mode().IsRegular() {
		c.outputRangeCacheIndex = idx
		return idx
	}
	f, err := os.Open(idxPath)
	if err != nil {
		c.outputRangeCacheIndex = idx
		return idx
	}
	ffi, fstatErr := f.Stat()
	if fstatErr != nil || !ffi.Mode().IsRegular() || !os.SameFile(lfi, ffi) {
		_ = f.Close()
		c.outputRangeCacheIndex = idx
		return idx
	}
	raw, readErr := io.ReadAll(io.LimitReader(f, 8<<20))
	_ = f.Close()
	if readErr != nil {
		c.outputRangeCacheIndex = idx
		return idx
	}
	var parsed colabOneOutputRangeCacheIndex
	if err := json.Unmarshal(raw, &parsed); err != nil {
		c.outputRangeCacheIndex = idx
		c.sweepUnindexedRangeCacheFilesLocked(idx)
		c.saveOutputRangeCacheIndexLocked(idx)
		return idx
	}
	cleanEntries := make(map[string]*colabOneOutputRangeBlockEntry, len(parsed.Entries))
	for _, e := range parsed.Entries {
		if e == nil {
			continue
		}
		cleanID := strings.ToLower(strings.TrimSpace(e.ID))
		if !reHex32ID.MatchString(cleanID) || e.BlockIdx < 0 || e.FileSize <= 0 {
			continue
		}
		_, _, wantLen, boundsOK := expectedRangeBlockBounds(e.FileSize, e.BlockIdx)
		if !boundsOK || e.BlockLen != wantLen {
			continue
		}
		cp := e.clone()
		cp.ID = cleanID
		cp.SHA256 = sanitizeDriveSHA256(cp.SHA256)
		cleanEntries[outputRangeBlockKey(cleanID, cp.BlockIdx)] = cp
	}
	idx.Entries = cleanEntries
	c.outputRangeCacheIndex = idx
	return c.outputRangeCacheIndex
}

func (c *ColabOneController) saveOutputRangeCacheIndexLocked(idx *colabOneOutputRangeCacheIndex) {
	parentDir, blocksDir, ok := c.isSafeRangeCacheDirs()
	idxPath := c.outputRangeCacheIndexPath()
	if !ok || blocksDir == "" || idxPath == "" {
		return
	}
	if err := os.MkdirAll(blocksDir, 0o700); err != nil {
		return
	}
	if !isSafeCacheDir(parentDir) || !isSafeCacheDir(blocksDir) || !isSafeCacheFileTarget(idxPath) {
		return
	}
	if err := AtomicJSON(idxPath, idx); err == nil {
		c.outputRangeCacheIndexDirty = false
		c.outputRangeCacheLastFlushed = time.Now()
	}
}

func (c *ColabOneController) pruneOutputRangeCacheLocked(idx *colabOneOutputRangeCacheIndex, keepKey string) {
	maxBytes, maxEntries := c.outputRangeCacheLimits()
	var totalBytes int64
	entries := make([]*colabOneOutputRangeBlockEntry, 0, len(idx.Entries))
	for _, e := range idx.Entries {
		if e == nil {
			continue
		}
		totalBytes += e.BlockLen
		entries = append(entries, e)
	}
	if len(entries) <= maxEntries && totalBytes <= maxBytes {
		c.sweepUnindexedRangeCacheFilesLocked(idx)
		return
	}
	sort.Slice(entries, func(i, j int) bool {
		if entries[i].LastAccess != entries[j].LastAccess {
			return entries[i].LastAccess < entries[j].LastAccess
		}
		if entries[i].CreatedAt != entries[j].CreatedAt {
			return entries[i].CreatedAt < entries[j].CreatedAt
		}
		if entries[i].ID != entries[j].ID {
			return entries[i].ID < entries[j].ID
		}
		return entries[i].BlockIdx < entries[j].BlockIdx
	})
	_, blocksDir, dirsOK := c.isSafeRangeCacheDirs()
	remaining := len(entries)
	for _, e := range entries {
		if remaining <= maxEntries && totalBytes <= maxBytes {
			break
		}
		key := outputRangeBlockKey(e.ID, e.BlockIdx)
		if key == keepKey {
			continue
		}
		if dirsOK {
			removeRegularNonSymlinkFile(filepath.Join(blocksDir, outputRangeBlockFilename(e.ID, e.BlockIdx)))
		}
		delete(idx.Entries, key)
		totalBytes -= e.BlockLen
		remaining--
	}
	c.sweepUnindexedRangeCacheFilesLocked(idx)
}

func (c *ColabOneController) evictMismatchedRangeBlocksLocked(
	idx *colabOneOutputRangeCacheIndex,
	blocksDir string,
	cleanID string,
	expectedFileSize int64,
	wantSHA string,
) {
	keyPrefix := cleanID + ":"
	for k, e := range idx.Entries {
		if !strings.HasPrefix(k, keyPrefix) || e == nil {
			continue
		}
		entrySHA := sanitizeDriveSHA256(e.SHA256)
		sizeMismatch := e.FileSize != expectedFileSize
		shaMismatch := wantSHA != "" && entrySHA != "" && !strings.EqualFold(entrySHA, wantSHA)
		if sizeMismatch || shaMismatch {
			if blocksDir != "" {
				removeRegularNonSymlinkFile(filepath.Join(blocksDir, outputRangeBlockFilename(cleanID, e.BlockIdx)))
			}
			delete(idx.Entries, k)
		}
	}
}

func (c *ColabOneController) openRangeCacheBlockFileCheckedLocked(
	cleanID string,
	blockIdx int64,
	expectedFileSize int64,
	expectedSHA256 string,
) (*os.File, *colabOneOutputRangeBlockEntry, bool) {
	if !reHex32ID.MatchString(cleanID) || blockIdx < 0 || expectedFileSize <= 0 {
		return nil, nil, false
	}
	_, _, expectedBlockLen, boundsOK := expectedRangeBlockBounds(expectedFileSize, blockIdx)
	if !boundsOK {
		return nil, nil, false
	}
	_, blocksDir, dirsOK := c.isSafeRangeCacheDirs()
	if !dirsOK {
		return nil, nil, false
	}
	idx := c.loadOutputRangeCacheIndexLocked()
	key := outputRangeBlockKey(cleanID, blockIdx)
	entry, ok := idx.Entries[key]
	if !ok || entry == nil {
		return nil, nil, false
	}
	blkPath := filepath.Join(blocksDir, outputRangeBlockFilename(cleanID, blockIdx))
	evictBad := func(removeFile bool) {
		if removeFile {
			removeRegularNonSymlinkFile(blkPath)
		}
		delete(idx.Entries, key)
		c.saveOutputRangeCacheIndexLocked(idx)
	}

	wantSHA := sanitizeDriveSHA256(expectedSHA256)
	entrySHA := sanitizeDriveSHA256(entry.SHA256)
	if entry.FileSize != expectedFileSize || (wantSHA != "" && entrySHA != "" && !strings.EqualFold(entrySHA, wantSHA)) {
		c.evictMismatchedRangeBlocksLocked(idx, blocksDir, cleanID, expectedFileSize, wantSHA)
		c.saveOutputRangeCacheIndexLocked(idx)
		return nil, nil, false
	}
	if entry.BlockLen != expectedBlockLen {
		evictBad(true)
		return nil, nil, false
	}

	lfi, lstatErr := os.Lstat(blkPath)
	if lstatErr != nil {
		evictBad(false)
		return nil, nil, false
	}
	if lfi.Mode()&os.ModeSymlink != 0 || !lfi.Mode().IsRegular() {
		return nil, nil, false
	}
	if lfi.Size() != expectedBlockLen {
		evictBad(true)
		return nil, nil, false
	}
	f, openErr := os.Open(blkPath)
	if openErr != nil {
		return nil, nil, false
	}
	ffi, fstatErr := f.Stat()
	if fstatErr != nil || !ffi.Mode().IsRegular() || !os.SameFile(lfi, ffi) {
		_ = f.Close()
		return nil, nil, false
	}
	if ffi.Size() != expectedBlockLen {
		_ = f.Close()
		evictBad(true)
		return nil, nil, false
	}

	entry.LastAccess = nowUnixFloat()
	c.outputRangeCacheIndexDirty = true
	if c.outputRangeCacheLastFlushed.IsZero() || time.Since(c.outputRangeCacheLastFlushed) >= colabOneRangeCacheTouchFlushInterval {
		c.saveOutputRangeCacheIndexLocked(idx)
	}
	return f, entry.clone(), true
}

func (c *ColabOneController) openRangeCacheBlockFileChecked(
	cleanID string,
	blockIdx int64,
	expectedFileSize int64,
	expectedSHA256 string,
) (*os.File, *colabOneOutputRangeBlockEntry, bool) {
	c.outputCacheMu.Lock()
	defer c.outputCacheMu.Unlock()
	return c.openRangeCacheBlockFileCheckedLocked(cleanID, blockIdx, expectedFileSize, expectedSHA256)
}

func (c *ColabOneController) evictOutputRangeCacheLocked(cleanID string) {
	drivePrefix := "drive:" + cleanID + ":"
	rtPrefix := "runtime:" + cleanID + ":"
	for fk, flight := range c.outputRangeCacheInflight {
		if strings.HasPrefix(fk, drivePrefix) || strings.HasPrefix(fk, rtPrefix) {
			if flight != nil {
				flight.cancelled = true
				flight.evicted = true
				if flight.cancel != nil {
					flight.cancel()
				}
			}
			delete(c.outputRangeCacheInflight, fk)
		}
	}

	_, blocksDir, dirsOK := c.isSafeRangeCacheDirs()
	idx := c.loadOutputRangeCacheIndexLocked()
	keyPrefix := cleanID + ":"
	changed := false
	for k, e := range idx.Entries {
		if strings.HasPrefix(k, keyPrefix) || (e != nil && e.ID == cleanID) {
			if dirsOK && e != nil {
				removeRegularNonSymlinkFile(filepath.Join(blocksDir, outputRangeBlockFilename(cleanID, e.BlockIdx)))
			}
			delete(idx.Entries, k)
			changed = true
		}
	}
	if dirsOK {
		filePrefix := cleanID + "-"
		if entries, err := os.ReadDir(blocksDir); err == nil {
			for _, de := range entries {
				name := de.Name()
				lower := strings.ToLower(name)
				if strings.HasPrefix(lower, filePrefix) && strings.HasSuffix(lower, ".blk") {
					removeRegularNonSymlinkFile(filepath.Join(blocksDir, name))
				}
			}
		}
	}
	if changed {
		c.saveOutputRangeCacheIndexLocked(idx)
	}
}

func (c *ColabOneController) resetOutputRangeCacheForAccountSwitchLocked(bumped map[string]bool) {
	if c.outputCacheEvictGen == nil {
		c.outputCacheEvictGen = make(map[string]uint64)
	}
	for fk, flight := range c.outputRangeCacheInflight {
		if flight != nil {
			flight.cancelled = true
			flight.evicted = true
			if flight.cancel != nil {
				flight.cancel()
			}
		}
		// Flight key format: "<source>:<cleanID>:<blockIdx>"
		parts := strings.Split(fk, ":")
		if len(parts) >= 2 && reHex32ID.MatchString(parts[1]) && !bumped[parts[1]] {
			c.outputCacheEvictGen[parts[1]]++
			bumped[parts[1]] = true
		}
		delete(c.outputRangeCacheInflight, fk)
	}
	if c.outputRangeCacheIndex != nil {
		for _, e := range c.outputRangeCacheIndex.Entries {
			if e != nil && reHex32ID.MatchString(e.ID) && !bumped[e.ID] {
				c.outputCacheEvictGen[e.ID]++
				bumped[e.ID] = true
			}
		}
	}
	c.outputRangeCacheIndex = newEmptyOutputRangeCacheIndex()
	c.outputRangeCacheIndexDirty = false

	_, blocksDir, dirsOK := c.isSafeRangeCacheDirs()
	if dirsOK {
		if entries, err := os.ReadDir(blocksDir); err == nil {
			for _, de := range entries {
				name := de.Name()
				lower := strings.ToLower(name)
				if strings.HasSuffix(lower, ".blk") ||
					name == colabOneRangeCacheIndexName ||
					strings.HasPrefix(name, ".rngblk-") ||
					strings.HasPrefix(name, ".save-") {
					removeRegularNonSymlinkFile(filepath.Join(blocksDir, name))
				}
			}
		}
	}
}

func (c *ColabOneController) commitTempToRangeCacheWithResetGen(
	cleanID string,
	blockIdx int64,
	tmpPath string,
	fileSize int64,
	blockLen int64,
	sha256Hex string,
	startGen uint64,
	startResetGen uint64,
) (bool, error) {
	if !reHex32ID.MatchString(cleanID) || blockIdx < 0 || fileSize <= 0 || blockLen <= 0 {
		_ = os.Remove(tmpPath)
		return false, errOutputCacheSkipped
	}
	_, _, expectedLen, boundsOK := expectedRangeBlockBounds(fileSize, blockIdx)
	if !boundsOK || expectedLen != blockLen {
		_ = os.Remove(tmpPath)
		return false, errOutputCacheSkipped
	}

	c.outputCacheMu.Lock()
	defer c.outputCacheMu.Unlock()

	if c.outputCacheResetGen != startResetGen {
		_ = os.Remove(tmpPath)
		return false, errOutputCacheSkipped
	}
	if c.outputCacheEvictGen != nil && c.outputCacheEvictGen[cleanID] != startGen {
		_ = os.Remove(tmpPath)
		return false, errOutputCacheSkipped
	}
	parentDir, blocksDir, dirsOK := c.isSafeRangeCacheDirs()
	if !dirsOK {
		_ = os.Remove(tmpPath)
		return false, errOutputCacheSkipped
	}
	if err := os.MkdirAll(blocksDir, 0o700); err != nil || !isSafeCacheDir(parentDir) || !isSafeCacheDir(blocksDir) {
		_ = os.Remove(tmpPath)
		return false, errOutputCacheSkipped
	}
	blkPath := filepath.Join(blocksDir, outputRangeBlockFilename(cleanID, blockIdx))
	if !isSafeCacheFileTarget(blkPath) {
		_ = os.Remove(tmpPath)
		return false, errOutputCacheSkipped
	}

	cleanSHA := sanitizeDriveSHA256(sha256Hex)
	now := nowUnixFloat()
	key := outputRangeBlockKey(cleanID, blockIdx)
	idx := c.loadOutputRangeCacheIndexLockedSkipTemp(filepath.Base(tmpPath))

	if existing := idx.Entries[key]; existing != nil && existing.FileSize == fileSize && existing.BlockLen == blockLen {
		existingSHA := sanitizeDriveSHA256(existing.SHA256)
		if existingSHA == "" || cleanSHA == "" || strings.EqualFold(existingSHA, cleanSHA) {
			if lfi, lErr := os.Lstat(blkPath); lErr == nil && lfi.Mode()&os.ModeSymlink == 0 && lfi.Mode().IsRegular() && lfi.Size() == blockLen {
				_ = os.Remove(tmpPath)
				if existingSHA == "" && cleanSHA != "" {
					existing.SHA256 = cleanSHA
				}
				existing.LastAccess = now
				c.pruneOutputRangeCacheLocked(idx, key)
				c.saveOutputRangeCacheIndexLocked(idx)
				return true, nil
			}
		}
	}

	if err := os.Rename(tmpPath, blkPath); err != nil {
		_ = os.Remove(tmpPath)
		return false, errOutputCacheSkipped
	}
	c.evictMismatchedRangeBlocksLocked(idx, blocksDir, cleanID, fileSize, cleanSHA)
	idx.Entries[key] = &colabOneOutputRangeBlockEntry{
		ID:         cleanID,
		BlockIdx:   blockIdx,
		FileSize:   fileSize,
		BlockLen:   blockLen,
		SHA256:     cleanSHA,
		LastAccess: now,
		CreatedAt:  now,
	}
	c.pruneOutputRangeCacheLocked(idx, key)
	c.saveOutputRangeCacheIndexLocked(idx)
	return true, nil
}

func (c *ColabOneController) populateRangeBlockFromDrive(
	ctx context.Context,
	meta *ColabOneOutputMediaMeta,
	blockIdx int64,
	startGen uint64,
	startResetGen uint64,
) (int64, error) {
	if _, _, _, boundsOK := expectedRangeBlockBounds(meta.Size, blockIdx); !boundsOK {
		return meta.Size, &colabOneUnsatisfiableMediaRangeError{totalSize: meta.Size}
	}
	parentDir, blocksDir, dirsOK := c.isSafeRangeCacheDirs()
	if !dirsOK {
		return 0, errOutputCacheSkipped
	}
	if err := os.MkdirAll(blocksDir, 0o700); err != nil {
		return 0, errOutputCacheSkipped
	}
	if !isSafeCacheDir(parentDir) || !isSafeCacheDir(blocksDir) {
		return 0, errOutputCacheSkipped
	}
	if !isSafeCacheFileTarget(filepath.Join(blocksDir, outputRangeBlockFilename(meta.ID, blockIdx))) {
		return 0, errOutputCacheSkipped
	}
	// Create temp file before issuing upstream Drive request so read-only / unsafe dirs skip immediately.
	tmp, err := os.CreateTemp(blocksDir, ".rngblk-*.tmp")
	if err != nil {
		return 0, errOutputCacheSkipped
	}
	tmpPath := tmp.Name()
	closed := false
	committed := false
	defer func() {
		if !closed {
			_ = tmp.Close()
		}
		if !committed {
			_ = os.Remove(tmpPath)
		}
	}()
	_ = tmp.Chmod(0o600)

	reqCtx, cancelReq := c.withRootContext(ctx)
	defer cancelReq()

	token, err := c.driveAccessToken(reqCtx)
	if err != nil {
		return 0, err
	}
	reqURL := c.driveAPIBase() + "/files/" + url.PathEscape(meta.DriveFileID) + "?alt=media"

	doAttempt := func(curSize int64, allowRetry bool) (actualFileSize int64, retrySize int64, written int64, attemptErr error) {
		blockStart, blockEnd, expectedLen, boundsOK := expectedRangeBlockBounds(curSize, blockIdx)
		if !boundsOK {
			return curSize, 0, 0, &colabOneUnsatisfiableMediaRangeError{totalSize: curSize}
		}
		req, reqErr := http.NewRequestWithContext(reqCtx, http.MethodGet, reqURL, nil)
		if reqErr != nil {
			return 0, 0, 0, reqErr
		}
		req.Header.Set("Authorization", "Bearer "+token)
		if meta.QuotaProject != "" {
			req.Header.Set("X-Goog-User-Project", meta.QuotaProject)
		}
		req.Header.Set("Range", fmt.Sprintf("bytes=%d-%d", blockStart, blockEnd))

		if err := reqCtx.Err(); err != nil {
			return 0, 0, 0, err
		}
		resp, doErr := c.driveStreamClient().Do(req)
		if doErr != nil {
			return 0, 0, 0, doErr
		}
		defer resp.Body.Close()

		if resp.StatusCode == http.StatusNotFound {
			return 0, 0, 0, ErrNotFound
		}
		if resp.StatusCode == http.StatusRequestedRangeNotSatisfiable {
			if total := parseContentRangeTotal(resp.Header.Get("Content-Range")); total > 0 {
				c.backfillDriveOutputSize(meta.ID, total)
				return total, 0, 0, &colabOneUnsatisfiableMediaRangeError{totalSize: total}
			}
			return 0, 0, 0, errUnsatisfiableMediaRange
		}
		if resp.StatusCode != http.StatusPartialContent && resp.StatusCode != http.StatusOK {
			return 0, 0, 0, &ColabOneHTTPError{
				StatusCode: resp.StatusCode,
				Message:    fmt.Sprintf("从 Google 云盘读取作品失败（HTTP %d）", resp.StatusCode),
			}
		}
		if resp.ContentLength == 0 {
			return 0, 0, 0, errors.New("作品大小不合法")
		}

		actualFileSize = curSize
		wantEnd := blockEnd
		wantLen := expectedLen
		authoritativeTotal := int64(0)
		var reader io.Reader = resp.Body

		if resp.StatusCode == http.StatusOK {
			if resp.ContentLength > 0 {
				actualFileSize = resp.ContentLength
				authoritativeTotal = resp.ContentLength
				if blockStart >= actualFileSize {
					c.backfillDriveOutputSize(meta.ID, authoritativeTotal)
					return actualFileSize, 0, 0, &colabOneUnsatisfiableMediaRangeError{totalSize: actualFileSize}
				}
				if wantEnd >= actualFileSize {
					wantEnd = actualFileSize - 1
					wantLen = wantEnd - blockStart + 1
				}
			}
			if blockStart > 0 {
				if skipped, skipErr := io.CopyN(io.Discard, resp.Body, blockStart); skipErr != nil {
					if errors.Is(skipErr, io.EOF) || errors.Is(skipErr, io.ErrUnexpectedEOF) {
						if skipped > 0 {
							return skipped, 0, 0, &colabOneUnsatisfiableMediaRangeError{totalSize: skipped}
						}
						return 0, 0, 0, errUnsatisfiableMediaRange
					}
					return 0, 0, 0, skipErr
				}
			}
			reader = io.LimitReader(resp.Body, wantLen)
		} else {
			crHdr := resp.Header.Get("Content-Range")
			if crStart, crEnd, crTotal, parsed := parseContentRangeSpec(crHdr); parsed {
				if crTotal > 0 {
					actualFileSize = crTotal
					authoritativeTotal = crTotal
					if blockStart >= crTotal {
						c.backfillDriveOutputSize(meta.ID, authoritativeTotal)
						return crTotal, 0, 0, &colabOneUnsatisfiableMediaRangeError{totalSize: crTotal}
					}
					if wantEnd >= crTotal {
						wantEnd = crTotal - 1
						wantLen = wantEnd - blockStart + 1
					}
				}
				if crStart != blockStart || crEnd < wantEnd {
					return actualFileSize, 0, 0, errors.New("输出文件分片数据不完整")
				}
			} else if total := parseContentRangeTotal(crHdr); total > 0 {
				actualFileSize = total
				authoritativeTotal = total
				if blockStart >= total {
					c.backfillDriveOutputSize(meta.ID, authoritativeTotal)
					return total, 0, 0, &colabOneUnsatisfiableMediaRangeError{totalSize: total}
				}
				if wantEnd >= total {
					wantEnd = total - 1
					wantLen = wantEnd - blockStart + 1
				}
			}
			if resp.ContentLength > 0 && resp.ContentLength < wantLen {
				return actualFileSize, 0, 0, errors.New("输出文件分片数据不完整")
			}
			if wantLen <= 0 {
				return actualFileSize, 0, 0, &colabOneUnsatisfiableMediaRangeError{totalSize: actualFileSize}
			}
			reader = io.LimitReader(resp.Body, wantLen)
		}

		if authoritativeTotal > 0 {
			c.backfillDriveOutputSize(meta.ID, authoritativeTotal)
		}
		_, _, calcLen, validBounds := expectedRangeBlockBounds(actualFileSize, blockIdx)
		if !validBounds {
			if actualFileSize > 0 && blockStart >= actualFileSize {
				return actualFileSize, 0, 0, &colabOneUnsatisfiableMediaRangeError{totalSize: actualFileSize}
			}
			return actualFileSize, 0, 0, errors.New("输出文件分片数据不完整")
		}
		if calcLen != wantLen {
			if actualFileSize > curSize && wantLen < calcLen {
				if allowRetry {
					return actualFileSize, actualFileSize, 0, nil
				}
				return actualFileSize, 0, 0, errOutputCacheSkipped
			}
			return actualFileSize, 0, 0, errors.New("输出文件分片数据不完整")
		}

		buf := make([]byte, 64*1024)
		for {
			if err := reqCtx.Err(); err != nil {
				return actualFileSize, 0, written, err
			}
			n, rErr := reader.Read(buf)
			if n > 0 {
				if _, wErr := tmp.Write(buf[:n]); wErr != nil {
					return actualFileSize, 0, written, errOutputCacheSkipped
				}
				written += int64(n)
			}
			if rErr != nil {
				if errors.Is(rErr, io.EOF) {
					break
				}
				return actualFileSize, 0, written, rErr
			}
		}
		if written != wantLen {
			return actualFileSize, 0, written, errors.New("输出文件分片数据不完整")
		}
		if resp.StatusCode == http.StatusPartialContent && resp.ContentLength > 0 && wantLen == resp.ContentLength {
			_, _ = io.CopyN(io.Discard, resp.Body, 1)
		}
		return actualFileSize, 0, written, nil
	}

	curSize := meta.Size
	var (
		actualFileSize int64
		written        int64
	)
	for attempt := 0; attempt < 2; attempt++ {
		if attempt > 0 {
			if err := tmp.Truncate(0); err != nil {
				return actualFileSize, errOutputCacheSkipped
			}
			if _, err := tmp.Seek(0, io.SeekStart); err != nil {
				return actualFileSize, errOutputCacheSkipped
			}
		}
		var (
			retrySize  int64
			attemptErr error
		)
		actualFileSize, retrySize, written, attemptErr = doAttempt(curSize, attempt == 0)
		if attemptErr != nil {
			return actualFileSize, attemptErr
		}
		if retrySize > 0 {
			curSize = retrySize
			meta.Size = retrySize
			continue
		}
		break
	}
	if err := tmp.Sync(); err != nil {
		return actualFileSize, errOutputCacheSkipped
	}
	if err := tmp.Close(); err != nil {
		closed = true
		return actualFileSize, errOutputCacheSkipped
	}
	closed = true

	ok, commitErr := c.commitTempToRangeCacheWithResetGen(
		meta.ID,
		blockIdx,
		tmpPath,
		actualFileSize,
		written,
		meta.SHA256,
		startGen,
		startResetGen,
	)
	if commitErr != nil || !ok {
		return actualFileSize, errOutputCacheSkipped
	}
	committed = true
	return actualFileSize, nil
}

func (c *ColabOneController) populateRangeBlockFromRuntime(
	ctx context.Context,
	meta *ColabOneOutputMediaMeta,
	blockIdx int64,
	startGen uint64,
	startResetGen uint64,
) (int64, error) {
	if _, _, _, boundsOK := expectedRangeBlockBounds(meta.Size, blockIdx); !boundsOK {
		return meta.Size, &colabOneUnsatisfiableMediaRangeError{totalSize: meta.Size}
	}
	parentDir, blocksDir, dirsOK := c.isSafeRangeCacheDirs()
	if !dirsOK {
		return 0, errOutputCacheSkipped
	}
	if err := os.MkdirAll(blocksDir, 0o700); err != nil {
		return 0, errOutputCacheSkipped
	}
	if !isSafeCacheDir(parentDir) || !isSafeCacheDir(blocksDir) {
		return 0, errOutputCacheSkipped
	}
	if !isSafeCacheFileTarget(filepath.Join(blocksDir, outputRangeBlockFilename(meta.ID, blockIdx))) {
		return 0, errOutputCacheSkipped
	}
	tmp, err := os.CreateTemp(blocksDir, ".rngblk-*.tmp")
	if err != nil {
		return 0, errOutputCacheSkipped
	}
	tmpPath := tmp.Name()
	closed := false
	committed := false
	defer func() {
		if !closed {
			_ = tmp.Close()
		}
		if !committed {
			_ = os.Remove(tmpPath)
		}
	}()
	_ = tmp.Chmod(0o600)

	curSize := meta.Size
	var (
		written       int64
		finalFileSize int64
		firstMeta     map[string]any
	)
	for attempt := 0; attempt < 2; attempt++ {
		if attempt > 0 {
			if err := tmp.Truncate(0); err != nil {
				return finalFileSize, errOutputCacheSkipped
			}
			if _, err := tmp.Seek(0, io.SeekStart); err != nil {
				return finalFileSize, errOutputCacheSkipped
			}
		}
		blockStart, blockEnd, expectedLen, boundsOK := expectedRangeBlockBounds(curSize, blockIdx)
		if !boundsOK {
			return curSize, &colabOneUnsatisfiableMediaRangeError{totalSize: curSize}
		}
		written = 0
		var actualSize int64
		actualSize, firstMeta, err = c.fetchRuntimeOutputChunksFromEndpoint(
			ctx,
			meta.RuntimeEndpoint,
			meta.ID,
			blockStart,
			blockEnd,
			func(chunk []byte, _ int64, _ map[string]any) error {
				if written+int64(len(chunk)) > colabOneMediaRangeBlockBytes {
					return errors.New("输出文件分片数据不完整")
				}
				if _, wErr := tmp.Write(chunk); wErr != nil {
					return errOutputCacheSkipped
				}
				written += int64(len(chunk))
				return nil
			},
		)
		if err != nil {
			return actualSize, err
		}
		finalFileSize = actualSize
		if finalFileSize <= 0 {
			finalFileSize = curSize
		}
		_, _, calcLen, validBounds := expectedRangeBlockBounds(finalFileSize, blockIdx)
		if !validBounds {
			if finalFileSize > 0 && blockStart >= finalFileSize {
				return finalFileSize, &colabOneUnsatisfiableMediaRangeError{totalSize: finalFileSize}
			}
			return finalFileSize, errors.New("输出文件分片数据不完整")
		}
		if written != calcLen {
			if finalFileSize > curSize && written == expectedLen && written < calcLen {
				if attempt == 0 {
					curSize = finalFileSize
					meta.Size = finalFileSize
					continue
				}
				return finalFileSize, errOutputCacheSkipped
			}
			return finalFileSize, errors.New("输出文件分片数据不完整")
		}
		break
	}

	wantSHA := sanitizeDriveSHA256(meta.SHA256)
	remoteSHA := sanitizeDriveSHA256(asString(firstMeta["sha256"]))
	if wantSHA != "" && remoteSHA != "" && !strings.EqualFold(wantSHA, remoteSHA) {
		return finalFileSize, errors.New("输出文件完整性校验失败")
	}
	commitSHA := wantSHA
	if commitSHA == "" {
		commitSHA = remoteSHA
	}

	if err := tmp.Sync(); err != nil {
		return finalFileSize, errOutputCacheSkipped
	}
	if err := tmp.Close(); err != nil {
		closed = true
		return finalFileSize, errOutputCacheSkipped
	}
	closed = true

	ok, commitErr := c.commitTempToRangeCacheWithResetGen(
		meta.ID,
		blockIdx,
		tmpPath,
		finalFileSize,
		written,
		commitSHA,
		startGen,
		startResetGen,
	)
	if commitErr != nil || !ok {
		return finalFileSize, errOutputCacheSkipped
	}
	committed = true
	return finalFileSize, nil
}

func (c *ColabOneController) populateRangeCacheBlock(
	ctx context.Context,
	meta *ColabOneOutputMediaMeta,
	source string,
	blockIdx int64,
	startGen uint64,
	startResetGen uint64,
) (actualSize int64, usedSource string, err error) {
	if source == "drive" {
		sz, driveErr := c.populateRangeBlockFromDrive(ctx, meta, blockIdx, startGen, startResetGen)
		if driveErr == nil {
			return sz, "drive", nil
		}
		if errors.Is(driveErr, errOutputCacheSkipped) {
			return sz, "drive", driveErr
		}
		if meta.HasRuntime && ctx.Err() == nil && !errors.Is(driveErr, context.Canceled) {
			rtMeta := *meta
			rtMeta.Source = "runtime"
			rtSz, rtErr := c.populateRangeBlockFromRuntime(ctx, &rtMeta, blockIdx, startGen, startResetGen)
			return rtSz, "runtime", rtErr
		}
		return sz, "drive", driveErr
	}
	sz, rtErr := c.populateRangeBlockFromRuntime(ctx, meta, blockIdx, startGen, startResetGen)
	return sz, "runtime", rtErr
}

// ensureRangeBlockCached returns an open verified block file for (meta.ID, blockIdx).
// Concurrent misses for the same (source, ID, blockIdx) coalesce onto one upstream fetch.
// Returns (nil, "", false, errOutputCacheSkipped) when caching cannot write to disk or was evicted.
func (c *ColabOneController) ensureRangeBlockCached(
	ctx context.Context,
	meta *ColabOneOutputMediaMeta,
	source string,
	blockIdx int64,
) (*os.File, string, bool, error) {
	if ctx == nil {
		ctx = context.Background()
	}
	if err := ctx.Err(); err != nil {
		return nil, "", false, err
	}
	if meta == nil || !reHex32ID.MatchString(meta.ID) || blockIdx < 0 {
		return nil, "", false, errOutputCacheSkipped
	}
	if c.isControllerClosed() {
		return nil, "", false, errOutputCacheSkipped
	}
	if source != "drive" {
		source = "runtime"
	}
	flightKey := outputRangeBlockFlightKey(source, meta.ID, blockIdx)

	c.outputCacheMu.Lock()
	if _, _, dirsOK := c.isSafeRangeCacheDirs(); !dirsOK {
		c.outputCacheMu.Unlock()
		return nil, "", false, errOutputCacheSkipped
	}
	if f, _, hit := c.openRangeCacheBlockFileCheckedLocked(meta.ID, blockIdx, meta.Size, meta.SHA256); hit {
		c.outputCacheMu.Unlock()
		return f, source, true, nil
	}
	if c.outputRangeCacheInflight == nil {
		c.outputRangeCacheInflight = make(map[string]*colabOneOutputRangeBlockFlight)
	}
	if c.outputCacheEvictGen == nil {
		c.outputCacheEvictGen = make(map[string]uint64)
	}
	flight := c.outputRangeCacheInflight[flightKey]
	if flight != nil && !flight.cancelled {
		flight.waiters++
		c.outputCacheMu.Unlock()
	} else {
		parentCtx := c.rootCtx
		if parentCtx == nil {
			parentCtx = context.Background()
		}
		flightCtx, cancelFlight := context.WithTimeout(parentCtx, colabOneRangeCacheBlockFetchTimeout)
		startGen := c.outputCacheEvictGen[meta.ID]
		startResetGen := c.outputCacheResetGen
		flight = &colabOneOutputRangeBlockFlight{
			done:    make(chan struct{}),
			cancel:  cancelFlight,
			waiters: 1,
		}
		c.outputRangeCacheInflight[flightKey] = flight
		metaCopy := *meta
		c.outputCacheMu.Unlock()

		runFetch := func() {
			var (
				sz         int64
				usedSource string
				err        error
			)
			defer func() {
				if rec := recover(); rec != nil && err == nil {
					err = errOutputCacheSkipped
				}
				cancelFlight()
				c.outputCacheMu.Lock()
				flight.actualSize = sz
				flight.usedSource = usedSource
				flight.err = err
				flight.finished = true
				if c.outputRangeCacheInflight[flightKey] == flight {
					delete(c.outputRangeCacheInflight, flightKey)
				}
				close(flight.done)
				c.outputCacheMu.Unlock()
			}()
			sz, usedSource, err = c.populateRangeCacheBlock(flightCtx, &metaCopy, source, blockIdx, startGen, startResetGen)
		}
		if !c.spawn(runFetch) {
			cancelFlight()
			c.outputCacheMu.Lock()
			if c.outputRangeCacheInflight[flightKey] == flight {
				delete(c.outputRangeCacheInflight, flightKey)
			}
			flight.finished = true
			flight.err = errOutputCacheSkipped
			close(flight.done)
			c.outputCacheMu.Unlock()
			return nil, "", false, errOutputCacheSkipped
		}
	}

	select {
	case <-flight.done:
		c.outputCacheMu.Lock()
		flight.waiters--
		fetchErr := flight.err
		actualSize := flight.actualSize
		usedSource := flight.usedSource
		wasEvicted := flight.evicted
		c.outputCacheMu.Unlock()
		if usedSource == "" {
			usedSource = source
		}
		if fetchErr != nil {
			if errors.Is(fetchErr, errOutputCacheSkipped) || (wasEvicted && errors.Is(fetchErr, context.Canceled)) {
				return nil, usedSource, false, errOutputCacheSkipped
			}
			return nil, usedSource, false, fetchErr
		}
		expected := meta.Size
		if actualSize > 0 {
			expected = actualSize
			meta.Size = actualSize
		}
		if f, _, hit := c.openRangeCacheBlockFileChecked(meta.ID, blockIdx, expected, meta.SHA256); hit {
			return f, usedSource, true, nil
		}
		return nil, usedSource, false, errOutputCacheSkipped

	case <-ctx.Done():
		c.outputCacheMu.Lock()
		flight.waiters--
		if flight.waiters <= 0 && !flight.prefetch && !flight.finished {
			flight.cancelled = true
			if c.outputRangeCacheInflight[flightKey] == flight {
				delete(c.outputRangeCacheInflight, flightKey)
			}
			if flight.cancel != nil {
				flight.cancel()
			}
		}
		c.outputCacheMu.Unlock()
		return nil, "", false, ctx.Err()
	}
}

func (c *ColabOneController) maybePrefetchNextRangeBlock(
	meta *ColabOneOutputMediaMeta,
	nextBlockIdx int64,
) {
	if meta == nil || !reHex32ID.MatchString(meta.ID) || nextBlockIdx < 0 {
		return
	}
	if meta.Source != "drive" && meta.Source != "runtime" {
		return
	}
	if _, _, _, ok := expectedRangeBlockBounds(meta.Size, nextBlockIdx); !ok {
		return
	}
	if c.isControllerClosed() {
		return
	}

	source := meta.Source
	flightKey := outputRangeBlockFlightKey(source, meta.ID, nextBlockIdx)
	blockKey := outputRangeBlockKey(meta.ID, nextBlockIdx)
	wantSHA := sanitizeDriveSHA256(meta.SHA256)

	c.outputCacheMu.Lock()
	if _, _, dirsOK := c.isSafeRangeCacheDirs(); !dirsOK {
		c.outputCacheMu.Unlock()
		return
	}
	idx := c.loadOutputRangeCacheIndexLocked()
	if entry := idx.Entries[blockKey]; entry != nil && entry.FileSize == meta.Size {
		entrySHA := sanitizeDriveSHA256(entry.SHA256)
		if wantSHA == "" || entrySHA == "" || strings.EqualFold(entrySHA, wantSHA) {
			c.outputCacheMu.Unlock()
			return
		}
	}
	if c.outputRangeCacheInflight != nil {
		if fl := c.outputRangeCacheInflight[flightKey]; fl != nil && !fl.cancelled {
			c.outputCacheMu.Unlock()
			return
		}
	}
	sem := c.outputRangePrefetchSemaphoreLocked()
	select {
	case sem <- struct{}{}:
	default:
		c.outputCacheMu.Unlock()
		return
	}

	if c.outputRangeCacheInflight == nil {
		c.outputRangeCacheInflight = make(map[string]*colabOneOutputRangeBlockFlight)
	}
	if c.outputCacheEvictGen == nil {
		c.outputCacheEvictGen = make(map[string]uint64)
	}
	parentCtx := c.rootCtx
	if parentCtx == nil {
		parentCtx = context.Background()
	}
	flightCtx, cancelFlight := context.WithTimeout(parentCtx, colabOneRangeCachePrefetchTimeout)
	startGen := c.outputCacheEvictGen[meta.ID]
	startResetGen := c.outputCacheResetGen
	flight := &colabOneOutputRangeBlockFlight{
		done:     make(chan struct{}),
		cancel:   cancelFlight,
		prefetch: true,
	}
	c.outputRangeCacheInflight[flightKey] = flight
	metaCopy := *meta
	c.outputCacheMu.Unlock()

	runPrefetch := func() {
		var (
			sz         int64
			usedSource string
			err        error
		)
		defer func() {
			if rec := recover(); rec != nil && err == nil {
				err = errOutputCacheSkipped
			}
			cancelFlight()
			<-sem
			c.outputCacheMu.Lock()
			flight.actualSize = sz
			flight.usedSource = usedSource
			flight.err = err
			flight.finished = true
			if c.outputRangeCacheInflight[flightKey] == flight {
				delete(c.outputRangeCacheInflight, flightKey)
			}
			close(flight.done)
			c.outputCacheMu.Unlock()
		}()
		sz, usedSource, err = c.populateRangeCacheBlock(flightCtx, &metaCopy, source, nextBlockIdx, startGen, startResetGen)
	}
	if !c.spawn(runPrefetch) {
		cancelFlight()
		<-sem
		c.outputCacheMu.Lock()
		if c.outputRangeCacheInflight[flightKey] == flight {
			delete(c.outputRangeCacheInflight, flightKey)
		}
		flight.finished = true
		flight.err = errOutputCacheSkipped
		close(flight.done)
		c.outputCacheMu.Unlock()
	}
}

func (c *ColabOneController) serveOutputMediaFromRangeCache(
	ctx context.Context,
	rw http.ResponseWriter,
	r *http.Request,
	meta *ColabOneOutputMediaMeta,
	rawRange string,
	start, end int64,
) (wroteHeaders bool, err error) {
	if meta == nil || start < 0 || end < start || meta.Size <= 0 {
		return false, errOutputCacheSkipped
	}
	firstBlock := start / colabOneMediaRangeBlockBytes
	lastBlock := end / colabOneMediaRangeBlockBytes
	origSize := meta.Size
	committedSize := int64(0)
	source := meta.Source
	prefetchSource := source

	flusher, _ := rw.(http.Flusher)
	flushedFirst := false
	buf := make([]byte, colabOneMediaLocalCopyBufferBytes)
	var reqCtx context.Context
	if r != nil {
		reqCtx = r.Context()
	}

	for blockIdx := firstBlock; blockIdx <= lastBlock; blockIdx++ {
		if ctx != nil && ctx.Err() != nil {
			return wroteHeaders, ctx.Err()
		}
		if reqCtx != nil && reqCtx.Err() != nil {
			return wroteHeaders, reqCtx.Err()
		}

		f, usedSource, hit, blockErr := c.ensureRangeBlockCached(ctx, meta, source, blockIdx)
		if blockErr != nil || !hit {
			if f != nil {
				_ = f.Close()
			}
			if blockErr == nil {
				blockErr = errOutputCacheSkipped
			}
			return wroteHeaders, blockErr
		}
		if usedSource == "runtime" && source == "drive" {
			source = "runtime"
			prefetchSource = "runtime"
		}

		if !wroteHeaders {
			if meta.Size != origSize {
				if meta.Size <= 0 || start >= meta.Size {
					_ = f.Close()
					return false, &colabOneUnsatisfiableMediaRangeError{totalSize: meta.Size}
				}
				if end >= meta.Size {
					end = meta.Size - 1
					lastBlock = end / colabOneMediaRangeBlockBytes
				}
			}
			committedSize = meta.Size
			writeOutputMediaHeaders(rw, meta, start, end, true)
			rw.WriteHeader(http.StatusPartialContent)
			wroteHeaders = true
		} else if meta.Size != committedSize {
			_ = f.Close()
			return wroteHeaders, errors.New("输出文件大小在流式读取过程中发生变化")
		}

		blockStart, blockEnd, _, boundsOK := expectedRangeBlockBounds(meta.Size, blockIdx)
		if !boundsOK {
			_ = f.Close()
			return wroteHeaders, errors.New("输出文件分片数据不完整")
		}
		sliceStart := start
		if blockStart > sliceStart {
			sliceStart = blockStart
		}
		sliceEnd := end
		if blockEnd < sliceEnd {
			sliceEnd = blockEnd
		}
		relOff := sliceStart - blockStart
		relLen := sliceEnd - sliceStart + 1
		sr := io.NewSectionReader(f, relOff, relLen)
		var copied int64
		for {
			if reqCtx != nil && reqCtx.Err() != nil {
				_ = f.Close()
				return wroteHeaders, reqCtx.Err()
			}
			n, rErr := sr.Read(buf)
			if n > 0 {
				if _, wErr := rw.Write(buf[:n]); wErr != nil {
					_ = f.Close()
					return wroteHeaders, wErr
				}
				copied += int64(n)
				if !flushedFirst && flusher != nil {
					flusher.Flush()
					flushedFirst = true
				}
			}
			if rErr != nil {
				if errors.Is(rErr, io.EOF) {
					break
				}
				_ = f.Close()
				return wroteHeaders, rErr
			}
		}
		_ = f.Close()
		if copied != relLen {
			return wroteHeaders, errors.New("输出文件分片数据不完整")
		}
	}

	// Trigger bounded 1-block sequential lookahead prefetch when streaming sequentially.
	servedBytes := end - start + 1
	nextBlock := lastBlock + 1
	if (servedBytes >= colabOneRangeCachePrefetchMinWindow || isOpenEndedByteRange(rawRange)) &&
		nextBlock > 0 &&
		nextBlock <= math.MaxInt64/colabOneMediaRangeBlockBytes &&
		nextBlock*colabOneMediaRangeBlockBytes < meta.Size {
		prefetchMeta := *meta
		prefetchMeta.Source = prefetchSource
		c.maybePrefetchNextRangeBlock(&prefetchMeta, nextBlock)
	}
	return wroteHeaders, nil
}
