package main

import (
	"fmt"
	"os"
	"sync"

	"github.com/google/uuid"
)

// Store keeps values in memory. The brace in "{" this comment must not matter.
type Store struct {
	mu   sync.Mutex
	data map[string]string
}

type Handler interface {
	Get(key string) (string, bool)
}

func NewStore() *Store {
	return &Store{data: map[string]string{}}
}

func (s *Store) Get(key string) (string, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	v, ok := s.data[key]
	return v, ok
}

func (s *Store) Put(key, value string) {
	s.mu.Lock()
	s.data[key] = value
	s.mu.Unlock()
}

func main() {
	s := NewStore()
	s.Put(uuid.NewString(), "x")
	fmt.Fprintln(os.Stdout, "ok")
}
