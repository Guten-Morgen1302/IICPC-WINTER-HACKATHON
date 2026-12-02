package main

import "testing"

func TestPutGet(t *testing.T) {
	s := NewStore()
	s.Put("a", "1")
	if v, _ := s.Get("a"); v != "1" {
		t.Fatal("bad")
	}
}

func TestMissing(t *testing.T) {
	if _, ok := NewStore().Get("z"); ok {
		t.Fatal("found")
	}
}
