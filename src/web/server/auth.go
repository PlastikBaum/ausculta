// 账号与鉴权：PBKDF2-HMAC-SHA256 存密码，HttpOnly cookie 维持会话。
// 医院场景不自助注册，账号由管理员开通；首个管理员在首次启动时自动生成。
package main

import (
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"log"
	"os"
	"path/filepath"
	"sort"
	"sync"
	"time"
)

const pbkdf2Iters = 120000

type User struct {
	ID         string `json:"id"`
	EmployeeNo string `json:"employee_no"`
	Name       string `json:"name"`
	Role       string `json:"role"` // clinician | pharmacist | researcher | admin
	Salt       string `json:"salt"`
	Hash       string `json:"hash"`
	Disabled   bool   `json:"disabled"`
	MustChange bool   `json:"must_change"`
	CreatedAt  string `json:"created_at"`
}

// PublicUser 是对外返回的形状，绝不带 salt/hash。
type PublicUser struct {
	ID         string `json:"id"`
	EmployeeNo string `json:"employee_no"`
	Name       string `json:"name"`
	Role       string `json:"role"`
	MustChange bool   `json:"must_change"`
	Disabled   bool   `json:"disabled"`
}

func (u *User) public() PublicUser {
	return PublicUser{ID: u.ID, EmployeeNo: u.EmployeeNo, Name: u.Name,
		Role: u.Role, MustChange: u.MustChange, Disabled: u.Disabled}
}

type AuthStore struct {
	mu    sync.Mutex
	path  string
	users map[string]*User // id -> user
	byNo  map[string]*User // employee_no -> user
}

func NewAuthStore(root string) (*AuthStore, error) {
	dir := filepath.Join(root, "data")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return nil, err
	}
	s := &AuthStore{path: filepath.Join(dir, "users.json"),
		users: map[string]*User{}, byNo: map[string]*User{}}
	if err := s.load(); err != nil {
		return nil, err
	}
	if len(s.users) == 0 {
		if err := s.seedAdmin(); err != nil {
			return nil, err
		}
	}
	return s, nil
}

func (s *AuthStore) load() error {
	raw, err := os.ReadFile(s.path)
	if err != nil {
		if os.IsNotExist(err) {
			return nil
		}
		return err
	}
	var list []*User
	if err := json.Unmarshal(raw, &list); err != nil {
		return err
	}
	for _, u := range list {
		s.users[u.ID] = u
		s.byNo[u.EmployeeNo] = u
	}
	return nil
}

func (s *AuthStore) saveLocked() error {
	list := make([]*User, 0, len(s.users))
	for _, u := range s.users {
		list = append(list, u)
	}
	raw, _ := json.MarshalIndent(list, "", "  ")
	return os.WriteFile(s.path, raw, 0o600)
}

// seedAdmin 首次启动生成管理员，初始密码只在日志里打印一次。
func (s *AuthStore) seedAdmin() error {
	salt := randomHex(16)
	password := "Admin@1234"
	u := &User{
		ID: "u_" + randomHex(6), EmployeeNo: "admin", Name: "系统管理员",
		Role: "admin", Salt: salt, Hash: hashPassword(password, salt),
		MustChange: true, CreatedAt: time.Now().Format(time.RFC3339),
	}
	s.users[u.ID] = u
	s.byNo[u.EmployeeNo] = u
	if err := s.saveLocked(); err != nil {
		return err
	}
	log.Printf("已创建初始管理员：账号 admin / 密码 %s（首次登录请修改）", password)
	return nil
}

func randomHex(n int) string {
	buf := make([]byte, n)
	_, _ = rand.Read(buf)
	return hex.EncodeToString(buf)
}

// pbkdf2Key 手写实现，避免引入额外依赖。
func pbkdf2Key(password, salt string, iter, keyLen int) []byte {
	h := hmac.New(sha256.New, []byte(password))
	h.Write([]byte(salt))
	u := h.Sum(nil)
	out := make([]byte, len(u))
	copy(out, u)
	for i := 1; i < iter; i++ {
		h.Reset()
		h.Write(u)
		u = h.Sum(nil)
		for j := range out {
			out[j] ^= u[j]
		}
	}
	return out[:keyLen]
}

func hashPassword(password, salt string) string {
	return hex.EncodeToString(pbkdf2Key(password, salt, pbkdf2Iters, 32))
}

func (s *AuthStore) Authenticate(employeeNo, password string) (*User, error) {
	s.mu.Lock()
	u, ok := s.byNo[employeeNo]
	s.mu.Unlock()
	if !ok || u.Disabled {
		return nil, errors.New("账号不存在或已停用")
	}
	calc := hashPassword(password, u.Salt)
	if subtle.ConstantTimeCompare([]byte(calc), []byte(u.Hash)) != 1 {
		return nil, errors.New("密码不正确")
	}
	return u, nil
}

func (s *AuthStore) ByID(id string) *User {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.users[id]
}

func (s *AuthStore) ChangePassword(id, newPassword string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	u, ok := s.users[id]
	if !ok {
		return errors.New("用户不存在")
	}
	salt := randomHex(16)
	u.Salt = salt
	u.Hash = hashPassword(newPassword, salt)
	u.MustChange = false
	return s.saveLocked()
}

func (s *AuthStore) Create(employeeNo, name, role, password string) (*User, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, exists := s.byNo[employeeNo]; exists {
		return nil, errors.New("工号已存在")
	}
	salt := randomHex(16)
	u := &User{
		ID: "u_" + randomHex(6), EmployeeNo: employeeNo, Name: name, Role: role,
		Salt: salt, Hash: hashPassword(password, salt), MustChange: true,
		CreatedAt: time.Now().Format(time.RFC3339),
	}
	s.users[u.ID] = u
	s.byNo[u.EmployeeNo] = u
	return u, s.saveLocked()
}

func (s *AuthStore) List() []PublicUser {
	s.mu.Lock()
	defer s.mu.Unlock()
	out := make([]PublicUser, 0, len(s.users))
	for _, u := range s.users {
		out = append(out, u.public())
	}
	return out
}

// ---------------- 会话令牌 ----------------

type tokenInfo struct {
	UserID    string    `json:"user_id"`
	ExpiresAt time.Time `json:"expires_at"`
	CreatedAt time.Time `json:"created_at"`
}

// TokenStore 把令牌写进 data/tokens.json，重启后仍然有效。
type TokenStore struct {
	mu     sync.Mutex
	path   string
	tokens map[string]tokenInfo
}

func NewTokenStore(root string) *TokenStore {
	dir := filepath.Join(root, "data")
	_ = os.MkdirAll(dir, 0o755)
	ts := &TokenStore{path: filepath.Join(dir, "tokens.json"), tokens: map[string]tokenInfo{}}
	ts.load()
	go func() {
		for range time.Tick(10 * time.Minute) {
			ts.prune()
		}
	}()
	return ts
}

func (t *TokenStore) load() {
	raw, err := os.ReadFile(t.path)
	if err != nil {
		return
	}
	var data map[string]tokenInfo
	if json.Unmarshal(raw, &data) != nil {
		return
	}
	now := time.Now()
	for k, v := range data {
		if now.Before(v.ExpiresAt) {
			t.tokens[k] = v
		}
	}
	if t.migratePlaintext() {
		t.saveLocked()
	}
}

// migratePlaintext 把历史明文 token 键替换为 sha256，避免磁盘上出现原文。
func (t *TokenStore) migratePlaintext() bool {
	changed := false
	next := make(map[string]tokenInfo, len(t.tokens))
	for k, v := range t.tokens {
		if isHex64(k) {
			next[k] = v
			continue
		}
		next[sha256Hex(k)] = v
		changed = true
	}
	if changed {
		t.tokens = next
	}
	return changed
}

func isHex64(s string) bool {
	if len(s) != 64 {
		return false
	}
	for _, c := range s {
		if !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')) {
			return false
		}
	}
	return true
}

func (t *TokenStore) saveLocked() {
	raw, _ := json.MarshalIndent(t.tokens, "", "  ")
	_ = os.WriteFile(t.path, raw, 0o600)
}

func (t *TokenStore) prune() {
	t.mu.Lock()
	defer t.mu.Unlock()
	now := time.Now()
	changed := false
	for k, v := range t.tokens {
		if now.After(v.ExpiresAt) {
			delete(t.tokens, k)
			changed = true
		}
	}
	if changed {
		t.saveLocked()
	}
}

// Issue 按给定有效期签发令牌。
// 每个账号最多保留的登录令牌数，超出时淘汰最旧的。
const maxTokensPerUser = 10

func (t *TokenStore) Issue(userID string, ttl time.Duration) string {
	token := randomHex(24)
	t.mu.Lock()
	t.tokens[sha256Hex(token)] = tokenInfo{UserID: userID, ExpiresAt: time.Now().Add(ttl), CreatedAt: time.Now()}

	// 限制每账号令牌数量，避免反复登录把 tokens.json 撑大
	type pair struct {
		token string
		at    time.Time
	}
	mine := make([]pair, 0, 16)
	for tk, info := range t.tokens {
		if info.UserID == userID {
			mine = append(mine, pair{tk, info.CreatedAt})
		}
	}
	if len(mine) > maxTokensPerUser {
		sort.Slice(mine, func(i, j int) bool { return mine[i].at.Before(mine[j].at) })
		for _, p := range mine[:len(mine)-maxTokensPerUser] {
			if p.token != token {
				delete(t.tokens, p.token)
			}
		}
	}
	t.saveLocked()
	t.mu.Unlock()
	return token
}

// Resolve 校验令牌；剩余有效期不足一半时自动续期（滑动过期）。
// Devices 列出某用户的有效登录令牌（不含令牌原文）。
func (t *TokenStore) Devices(userID, current string) []map[string]any {
	t.mu.Lock()
	defer t.mu.Unlock()

	now := time.Now()
	out := make([]map[string]any, 0)
	for token, info := range t.tokens {
		if info.UserID != userID || now.After(info.ExpiresAt) {
			continue
		}
		prefix := token
		if len(prefix) > 8 {
			prefix = prefix[:8]
		}
		out = append(out, map[string]any{
			"id":         prefix,
			"created_at": info.CreatedAt.Format(time.RFC3339),
			"expires_at": info.ExpiresAt.Format(time.RFC3339),
			"current":    token == current,
		})
	}
	sort.Slice(out, func(i, j int) bool {
		return out[i]["created_at"].(string) > out[j]["created_at"].(string)
	})
	return out
}

func (t *TokenStore) Resolve(token string) (string, bool) {
	t.mu.Lock()
	defer t.mu.Unlock()
	info, ok := t.tokens[sha256Hex(token)]
	if !ok || time.Now().After(info.ExpiresAt) {
		return "", false
	}
	lifespan := info.ExpiresAt.Sub(info.CreatedAt)
	if time.Until(info.ExpiresAt) < lifespan/2 {
		info.ExpiresAt = time.Now().Add(lifespan)
		t.tokens[sha256Hex(token)] = info
		t.saveLocked()
	}
	return info.UserID, true
}

func (t *TokenStore) Revoke(token string) {
	t.mu.Lock()
	delete(t.tokens, sha256Hex(token))
	t.saveLocked()
	t.mu.Unlock()
}

// TTLOf 返回令牌剩余有效期，供 Set-Cookie 使用。
func (t *TokenStore) TTLOf(token string) time.Duration {
	t.mu.Lock()
	defer t.mu.Unlock()
	if info, ok := t.tokens[sha256Hex(token)]; ok {
		return time.Until(info.ExpiresAt)
	}
	return 0
}

func (s *AuthStore) SetDisabled(id string, disabled bool) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	u, ok := s.users[id]
	if !ok {
		return errors.New("用户不存在")
	}
	u.Disabled = disabled
	return s.saveLocked()
}

// ResetPassword 重置为随机密码并返回明文（仅此一次可见）。
func (s *AuthStore) ResetPassword(id string) (string, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	u, ok := s.users[id]
	if !ok {
		return "", errors.New("用户不存在")
	}
	password := "Init@" + randomHex(4)
	salt := randomHex(16)
	u.Salt = salt
	u.Hash = hashPassword(password, salt)
	u.MustChange = true
	return password, s.saveLocked()
}

func (s *AuthStore) ByEmployeeNo(no string) *User {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.byNo[no]
}

// RevokeUser 让某用户的全部令牌失效。
func (t *TokenStore) RevokeUser(userID string) int {
	t.mu.Lock()
	defer t.mu.Unlock()
	n := 0
	for token, info := range t.tokens {
		if info.UserID == userID {
			delete(t.tokens, sha256Hex(token))
			n++
		}
	}
	t.saveLocked()
	return n
}
