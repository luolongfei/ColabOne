package main

import (
	"bytes"
	"encoding/base64"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"testing"
)

func TestColabOneDramaInboxNativeMainOnly(t *testing.T) {
	config := t.TempDir()
	t.Setenv("COLABONE_CONFIG_DIR", config)
	if _, err := colabOneOpenDramaInbox(config); !errors.Is(err, fs.ErrNotExist) {
		t.Fatalf("absent inbox: %v", err)
	}
	const name = "one.colabone.json"
	colabOneDramaTestWrite(t, filepath.Join(config, colabOneDramaInboxDir, name), []byte("private"))
	d := &ColabOneDesktop{}
	if _, err := d.DramaInbox(t.Context()); err == nil {
		t.Fatal("non-native call enumerated the inbox")
	}
	if _, err := d.DramaInboxChunk(t.Context(), name, 0); err == nil {
		t.Fatal("non-native call read from the inbox")
	}
}

func TestColabOneDramaInboxChunks(t *testing.T) {
	config := t.TempDir()
	dir := filepath.Join(config, colabOneDramaInboxDir)
	const name = "剧集 01.colabone.json"
	data := bytes.Repeat([]byte("剧"), colabOneDramaInboxChunk/3+3)
	colabOneDramaTestWrite(t, filepath.Join(dir, name), data)
	colabOneDramaTestWrite(t, filepath.Join(dir, "notes.json"), []byte("private"))
	colabOneDramaTestWrite(t, filepath.Join(dir, "empty.colabone.json"), nil)
	colabOneDramaTestWrite(t, filepath.Join(dir, "nested", name), data)
	colabOneDramaTestWrite(t, filepath.Join(dir, "large.colabone.json"), nil)
	if err := os.Truncate(filepath.Join(dir, "large.colabone.json"), colabOneDramaFileLimit+1); err != nil {
		t.Fatal(err)
	}
	root, err := colabOneOpenDramaInbox(config)
	if err != nil {
		t.Fatal(err)
	}
	defer root.Close()
	list, err := colabOneListDramaInbox(t.Context(), root)
	want := ColabOneDramaInboxFile{Name: name, Size: int64(len(data)), SHA256: colabOneDramaDigest(data)}
	if err != nil || list.Skipped != 2 || len(list.Files) != 1 || list.Files[0] != want {
		t.Fatalf("list = %+v, err = %v", list, err)
	}
	var merged []byte
	for offset := 0; offset < len(data); offset += colabOneDramaInboxChunk {
		part, err := colabOneReadDramaInboxChunk(root, name, int64(offset))
		if err != nil {
			t.Fatal(err)
		}
		b, err := base64.StdEncoding.DecodeString(part)
		if err != nil || len(b) > colabOneDramaInboxChunk {
			t.Fatalf("chunk = %d, err = %v", len(b), err)
		}
		merged = append(merged, b...)
	}
	if !bytes.Equal(merged, data) {
		t.Fatal("chunk boundary changed UTF-8 contents")
	}
	for _, offset := range []int64{-1, 1, colabOneDramaInboxChunk * 2} {
		if _, err := colabOneReadDramaInboxChunk(root, name, offset); err == nil {
			t.Errorf("accepted invalid offset %d", offset)
		}
	}
	for _, invalid := range []string{
		"notes.json", "empty.colabone.json", "large.colabone.json", "nested/" + name,
		"../" + name, "..\\" + name, "C:\\" + name, "file:" + name, "." + name,
		"/" + name, name + "\x00.colabone.json",
	} {
		if _, err := colabOneReadDramaInboxChunk(root, invalid, 0); err == nil {
			t.Errorf("read invalid filename %q", invalid)
		}
	}
}

func TestColabOneDramaInboxRejectsLinks(t *testing.T) {
	config := t.TempDir()
	dir := filepath.Join(config, colabOneDramaInboxDir)
	colabOneDramaTestWrite(t, filepath.Join(config, "target", "inside.colabone.json"), []byte("private"))
	if err := os.Symlink("target", dir); err != nil {
		t.Skip("symlinks not available")
	}
	if _, err := colabOneOpenDramaInbox(config); err == nil {
		t.Fatal("accepted symbolic link as inbox directory")
	}
	config = t.TempDir()
	dir = filepath.Join(config, colabOneDramaInboxDir)
	colabOneDramaTestWrite(t, filepath.Join(dir, "inside.json"), []byte("private"))
	colabOneDramaTestWrite(t, filepath.Join(config, "outside.json"), []byte("private"))
	root, err := colabOneOpenDramaInbox(config)
	if err != nil {
		t.Fatal(err)
	}
	defer root.Close()
	for _, target := range []string{"inside.json", "../outside.json"} {
		name := filepath.Base(target) + ".colabone.json"
		if err := os.Symlink(target, filepath.Join(dir, name)); err != nil {
			t.Fatal(err)
		}
		if _, err := colabOneReadDramaInboxChunk(root, name, 0); err == nil {
			t.Fatal("followed a symbolic link to", target)
		}
	}
	list, err := colabOneListDramaInbox(t.Context(), root)
	if err != nil || len(list.Files) != 0 || list.Skipped != 2 {
		t.Fatalf("list = %+v, err = %v", list, err)
	}
}
