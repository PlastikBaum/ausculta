// 实验二 · Gin 网关：会话、问答、脱敏扫描、静态托管。
// 业务逻辑不在 Go 里实现：问答转发给 Python 引擎（rag_engine.py）。
package main

import (
	"bufio"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/gin-gonic/gin"
)

type Config struct {
	Addr   string
	Root   string
	Python string
	Script string
	Dev    bool
}

type Server struct {
	cfg     Config
	store   SessionStore
	usage   *usageCounter
	auth    *AuthStore
	token   *TokenStore
	audit   *AuditStore
	stats   *runStats
	limiter *limiter
	shares  *ShareStore
	mu      sync.Mutex
	runs    map[string]context.CancelFunc
}

func main() {
	root := flag.String("root", ".", "项目根目录（含 data/ 与 src/）")
	addr := flag.String("addr", ":8090", "监听地址")
	python := flag.String("python", `D:\ProgramData\Anaconda3\python.exe`, "Python 解释器")
	script := flag.String("script", "", "rag_engine.py 路径（默认 <root>/src/rag_engine.py）")
	dev := flag.Bool("dev", false, "开发模式（放开 CORS、gin debug）")
	open := flag.Bool("open", false, "启动后自动打开浏览器")
	flag.Parse()

	absRoot, err := filepath.Abs(*root)
	if err != nil {
		log.Fatalf("解析根目录失败: %v", err)
	}
	if *script == "" {
		*script = filepath.Join(absRoot, "src", "rag_engine.py")
	}
	cfg := Config{Addr: *addr, Root: absRoot, Python: *python, Script: *script, Dev: *dev}
	if *open {
		url := "http://localhost" + *addr
		// 端口已被本系统占用时，直接打开浏览器后退出，避免重复启动闪退
		if running(url) {
			openBrowser(url)
			return
		}
		go func() {
			time.Sleep(900 * time.Millisecond)
			openBrowser(url)
		}()
	}

	store, err := NewSQLiteStore(absRoot)
	if err == nil {
		if n, ierr := store.ImportLegacy(absRoot); ierr == nil && n > 0 {
			log.Printf("已从旧 sessions 目录导入 %d 个会话到 SQLite", n)
		}
		store.PurgeGuestRows()
	}
	if err != nil {
		log.Fatalf("初始化会话存储失败: %v", err)
	}

	authStore, err := NewAuthStore(cfg.Root)
	if err != nil {
		log.Fatalf("初始化账号库失败: %v", err)
	}
	if n := store.PurgeExpired(30); n > 0 {
		log.Printf("回收站清理：删除 %d 个超过 30 天的会话", n)
	}

	s := &Server{cfg: cfg, store: store, usage: newUsageCounter(),
		auth: authStore, token: NewTokenStore(cfg.Root), audit: NewAuditStore(cfg.Root), stats: newRunStats(), limiter: newLimiter(), runs: map[string]context.CancelFunc{}, shares: NewShareStore(cfg.Root)}
	s.backfillTitles()
	if err := s.Run(cfg.Addr); err != nil {
		log.Fatalf("服务启动失败: %v", err)
	}
}

// backfillTitles 启动时为「标题仍是新对话」的历史会话补生成标题。
func (s *Server) backfillTitles() {
	go func() {
		time.Sleep(2 * time.Second) // 等服务起来再跑，避免争抢
		count := 0
		for _, sess := range s.store.List("") {
			if sess.Title != "新对话" || sess.TurnCount == 0 {
				continue
			}
			s.maybeTitle(sess.ID)
			count++
			if count >= 10 {
				break
			}
		}
		if count > 0 {
			log.Printf("已补全 %d 个会话标题", count)
		}
	}()
}

func (s *Server) Run(addr string) error {
	if !s.cfg.Dev {
		gin.SetMode(gin.ReleaseMode)
	}
	router := gin.New()
	router.Use(gin.Recovery())
	if s.cfg.Dev {
		router.Use(gin.Logger(), corsForDev())
	}

	api := router.Group("/api/v1")
	{
		api.GET("/health", s.handleHealth)
		api.POST("/auth/login", s.handleLogin)
		api.POST("/auth/register", s.rateLimit(), s.handleRegister)
		api.POST("/auth/logout", s.handleLogout)

		// 可选鉴权：带 cookie 就识别身份，不带也能用（访客模式）
		api.Use(s.optionalAuth())
		api.GET("/auth/me", s.handleMe)
		api.GET("/auth/devices", s.handleDevices)
		api.POST("/auth/password", s.handleChangePassword)
		api.GET("/users", s.handleListUsers)
		api.POST("/users/:id/disable", s.handleDisableUser)
		api.POST("/users/:id/reset-password", s.handleResetPassword)
		api.DELETE("/sessions", s.handleClearSessions)
		api.GET("/sessions/export", s.handleExportSessions)
		api.POST("/auth/logout-all", s.handleLogoutAll)
		api.GET("/audit", s.handleAudit)
		api.POST("/users", s.handleCreateUser)
		api.GET("/stats", s.handleStats)
		api.GET("/stats/usage", s.handleUsageStats)
		api.GET("/stats/trend", s.handleTrend)
		api.GET("/stats/deid", s.handleDeidStats)
		api.GET("/sessions", s.handleListSessions)
		api.POST("/sessions", s.handleCreateSession)
		api.POST("/sessions/claim", s.handleClaimSessions)
		api.GET("/kg/search", s.handleKGSearch)
		api.GET("/kg/neighbors", s.handleKGNeighbors)
		api.GET("/papers/search", s.handlePaperSearch)
		api.GET("/term/lookup", s.handleTermLookup)
		api.GET("/snomed/lookup", s.handleSnomedLookup)
		api.GET("/icd11/search", s.handleICD11Search)
		api.POST("/ask", s.rateLimit(), s.handleGuestAsk)
		api.POST("/ask/stream", s.rateLimit(), s.handleGuestAskStream)
		api.PATCH("/sessions/:id", s.handleUpdateSession)
		api.DELETE("/sessions/:id", s.handleDeleteSession)
		api.DELETE("/sessions/:id/purge", s.handlePurgeSession)
		api.POST("/sessions/:id/restore", s.handleRestoreSession)
		api.POST("/sessions/:id/share", s.handleCreateShare)
		api.GET("/sessions/:id/shares", s.handleListShares)
		api.GET("/share/:token", s.handleGetShare)
		api.DELETE("/share/:token", s.handleRevokeShare)
		api.GET("/sessions/:id/events", s.handleEvents)
		api.POST("/sessions/:id/ask", s.rateLimit(), s.handleAsk)
		api.POST("/sessions/:id/ask/stream", s.rateLimit(), s.handleAskStream)
		api.POST("/sessions/:id/ask/cancel", s.handleAskCancel)
		api.POST("/deidentify/scan", s.handleDeidScan)
	}

	s.mountFrontend(router)
	log.Printf("列表:  http://localhost%s", addr)
	if ip := lanIP(); ip != "" {
		log.Printf("局域网: http://%s%s", ip, addr)
	}
	return router.Run(addr)
}

// ---------------- 鉴权 ----------------

func (s *Server) handleLogin(c *gin.Context) {
	var body struct {
		EmployeeNo string `json:"employee_no"`
		Password   string `json:"password"`
		Remember   bool   `json:"remember"`
	}
	if err := c.ShouldBindJSON(&body); err != nil {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "请求格式错误"}})
		return
	}
	user, err := s.auth.Authenticate(strings.TrimSpace(body.EmployeeNo), body.Password)
	if err != nil {
		c.JSON(401, gin.H{"error": gin.H{"code": "AUTH_FAILED", "message": err.Error()}})
		return
	}
	// 记住我：30 天；否则 8 小时（浏览器关闭后仍保留 8 小时）
	ttl := 8 * time.Hour
	if body.Remember {
		ttl = 30 * 24 * time.Hour
	}
	token := s.token.Issue(user.ID, ttl)
	c.SetCookie("sid", token, int(ttl.Seconds()), "/", "", false, true)
	s.audit.Record(user.EmployeeNo, "login", "", "ok", gin.H{"remember": body.Remember})
	c.JSON(200, gin.H{"user": user.public()})
}

func (s *Server) handleLogout(c *gin.Context) {
	if token, err := c.Cookie("sid"); err == nil {
		s.token.Revoke(token)
	}
	if user := s.currentUser(c); user != nil {
		s.audit.Record(user.EmployeeNo, "logout", "", "ok", nil)
	}
	c.SetCookie("sid", "", -1, "/", "", false, true)
	c.JSON(200, gin.H{"ok": true})
}

func (s *Server) handleDevices(c *gin.Context) {
	u := s.currentUser(c)
	if u == nil {
		c.JSON(401, gin.H{"error": gin.H{"code": "UNAUTHORIZED", "message": "请先登录"}})
		return
	}
	token, _ := c.Cookie("qa_token")
	items := s.token.Devices(u.ID, token)
	c.JSON(200, gin.H{"items": items, "count": len(items)})
}

func (s *Server) handleMe(c *gin.Context) {
	user := s.currentUser(c)
	if user == nil {
		c.JSON(401, gin.H{"error": gin.H{"code": "AUTH_REQUIRED", "message": "未登录"}})
		return
	}
	ttl := 0
	if token, err := c.Cookie("sid"); err == nil {
		ttl = int(s.token.TTLOf(token).Seconds())
	}
	c.JSON(200, gin.H{"user": user.public(), "expires_in": ttl})
}

func (s *Server) handleChangePassword(c *gin.Context) {
	user := s.currentUser(c)
	if user == nil {
		c.JSON(401, gin.H{"error": gin.H{"code": "AUTH_REQUIRED", "message": "未登录"}})
		return
	}
	var body struct {
		OldPassword string `json:"old_password"`
		NewPassword string `json:"new_password"`
	}
	if err := c.ShouldBindJSON(&body); err != nil || len(body.NewPassword) < 8 {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "新密码至少 8 位"}})
		return
	}
	if _, err := s.auth.Authenticate(user.EmployeeNo, body.OldPassword); err != nil {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "原密码不正确"}})
		return
	}
	if err := s.auth.ChangePassword(user.ID, body.NewPassword); err != nil {
		c.JSON(500, gin.H{"error": gin.H{"code": "INTERNAL", "message": err.Error()}})
		return
	}
	c.JSON(200, gin.H{"ok": true})
}

func (s *Server) handleDisableUser(c *gin.Context) {
	admin := s.currentUser(c)
	if admin == nil || admin.Role != "admin" {
		c.JSON(403, gin.H{"error": gin.H{"code": "FORBIDDEN", "message": "仅管理员可操作"}})
		return
	}
	var body struct {
		Disabled bool `json:"disabled"`
	}
	_ = c.ShouldBindJSON(&body)
	id := c.Param("id")
	if err := s.auth.SetDisabled(id, body.Disabled); err != nil {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": err.Error()}})
		return
	}
	if body.Disabled {
		if target := s.auth.ByID(id); target != nil {
			s.token.RevokeUser(id)
			s.audit.Record(admin.EmployeeNo, "user_disable", target.EmployeeNo, "ok", nil)
		}
	}
	c.JSON(200, gin.H{"ok": true})
}

func (s *Server) handleResetPassword(c *gin.Context) {
	admin := s.currentUser(c)
	if admin == nil || admin.Role != "admin" {
		c.JSON(403, gin.H{"error": gin.H{"code": "FORBIDDEN", "message": "仅管理员可操作"}})
		return
	}
	id := c.Param("id")
	password, err := s.auth.ResetPassword(id)
	if err != nil {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": err.Error()}})
		return
	}
	if target := s.auth.ByID(id); target != nil {
		s.audit.Record(admin.EmployeeNo, "user_reset_password", target.EmployeeNo, "ok", nil)
	}
	s.token.RevokeUser(id)
	c.JSON(200, gin.H{"password": password})
}

// handleClearSessions 清空当前用户的全部会话（含磁盘目录）。
func (s *Server) handleClearSessions(c *gin.Context) {
	owner := s.ownerID(c)
	items := s.store.List(owner)
	for _, item := range items {
		s.store.Delete(item.ID)
	}
	if user := s.currentUser(c); user != nil {
		s.audit.Record(user.EmployeeNo, "session_clear", "", "ok", gin.H{"count": len(items)})
	}
	c.JSON(200, gin.H{"deleted": len(items)})
}

// handleExportSessions 导出当前用户的会话为 JSON。
func (s *Server) handleExportSessions(c *gin.Context) {
	owner := s.ownerID(c)
	items := s.store.List(owner)
	type exported struct {
		ID     string  `json:"id"`
		Title  string  `json:"title"`
		Events []Event `json:"events"`
	}
	out := make([]exported, 0, len(items))
	for _, item := range items {
		events, _ := s.store.Events(item.ID, 0)
		out = append(out, exported{ID: item.ID, Title: item.Title, Events: events})
	}
	if user := s.currentUser(c); user != nil {
		s.audit.Record(user.EmployeeNo, "session_export", "", "ok", gin.H{"count": len(out)})
	}
	c.Header("Content-Disposition", "attachment; filename=\"sessions.json\"")
	c.JSON(200, gin.H{"exported_at": time.Now().Format(time.RFC3339), "sessions": out})
}

// handleLogoutAll 让当前用户的所有登录失效。
func (s *Server) handleLogoutAll(c *gin.Context) {
	user := s.currentUser(c)
	if user == nil {
		c.JSON(401, gin.H{"error": gin.H{"code": "AUTH_REQUIRED", "message": "请先登录"}})
		return
	}
	n := s.token.RevokeUser(user.ID)
	s.audit.Record(user.EmployeeNo, "logout_all", "", "ok", gin.H{"sessions": n})
	c.SetCookie("sid", "", -1, "/", "", false, true)
	c.JSON(200, gin.H{"revoked": n})
}

// handleAudit 审计查询（仅管理员）。
func (s *Server) handleAudit(c *gin.Context) {
	user := s.currentUser(c)
	if user == nil || user.Role != "admin" {
		c.JSON(403, gin.H{"error": gin.H{"code": "FORBIDDEN", "message": "仅管理员可查看"}})
		return
	}
	limit := 200
	if raw := c.Query("limit"); raw != "" {
		if v, err := strconv.Atoi(raw); err == nil && v > 0 && v <= 1000 {
			limit = v
		}
	}
	items := s.audit.List(c.Query("actor"), c.Query("action"), limit)
	c.JSON(200, gin.H{"items": items})
}

// callEngine 以 stdin/stdout JSON 调用 Python 引擎，供查询类接口复用。
func (s *Server) callEngine(payload gin.H) ([]byte, error) {
	body, _ := json.Marshal(payload)
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, s.cfg.Python, s.cfg.Script)
	cmd.Dir = s.cfg.Root
	cmd.Stdin = bytes.NewReader(body)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	if err := cmd.Run(); err != nil {
		return nil, fmt.Errorf("engine: %v (%s)", err, truncate(stderr.String(), 200))
	}
	if !json.Valid(stdout.Bytes()) {
		return nil, fmt.Errorf("engine: invalid json")
	}
	return stdout.Bytes(), nil
}

func (s *Server) handleKGSearch(c *gin.Context) {
	query := strings.TrimSpace(c.Query("q"))
	if query == "" {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "q 不能为空"}})
		return
	}
	limit := 20
	if raw := c.Query("limit"); raw != "" {
		if v, err := strconv.Atoi(raw); err == nil && v > 0 && v <= 100 {
			limit = v
		}
	}
	out, err := s.callEngine(gin.H{"task": "kg_search", "query": query, "limit": limit})
	if err != nil {
		c.JSON(502, gin.H{"error": gin.H{"code": "UPSTREAM_LLM", "message": err.Error()}})
		return
	}
	c.Data(200, "application/json; charset=utf-8", out)
}

func (s *Server) handleKGNeighbors(c *gin.Context) {
	node := strings.TrimSpace(c.Query("node"))
	if node == "" {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "node 不能为空"}})
		return
	}
	depth, _ := strconv.Atoi(c.DefaultQuery("depth", "1"))
	limit, _ := strconv.Atoi(c.DefaultQuery("limit", "60"))
	out, err := s.callEngine(gin.H{"task": "kg_neighbors", "node": node, "depth": depth, "limit": limit})
	if err != nil {
		c.JSON(502, gin.H{"error": gin.H{"code": "UPSTREAM_LLM", "message": err.Error()}})
		return
	}
	c.Data(200, "application/json; charset=utf-8", out)
}

func (s *Server) handlePaperSearch(c *gin.Context) {
	query := strings.TrimSpace(c.Query("q"))
	if query == "" {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "q 不能为空"}})
		return
	}
	topK := 5
	if raw := c.Query("top_k"); raw != "" {
		if v, err := strconv.Atoi(raw); err == nil && v > 0 && v <= 20 {
			topK = v
		}
	}
	out, err := s.callEngine(gin.H{"task": "papers_search", "query": query, "top_k": topK})
	if err != nil {
		c.JSON(502, gin.H{"error": gin.H{"code": "UPSTREAM_LLM", "message": err.Error()}})
		return
	}
	c.Data(200, "application/json; charset=utf-8", out)
}

func (s *Server) handleSnomedLookup(c *gin.Context) {
	term := strings.TrimSpace(c.Query("term"))
	if term == "" {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "term 不能为空"}})
		return
	}
	out, err := s.callEngine(gin.H{"task": "snomed_lookup", "term": term})
	if err != nil {
		c.JSON(502, gin.H{"error": gin.H{"code": "UPSTREAM_LLM", "message": err.Error()}})
		return
	}
	c.Data(200, "application/json; charset=utf-8", out)
}

func (s *Server) handleICD11Search(c *gin.Context) {
	q := strings.TrimSpace(c.Query("q"))
	if q == "" {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "q 不能为空"}})
		return
	}
	out, err := s.callEngine(gin.H{"task": "icd11_search", "q": q})
	if err != nil {
		c.JSON(502, gin.H{"error": gin.H{"code": "UPSTREAM_LLM", "message": err.Error()}})
		return
	}
	c.Data(200, "application/json; charset=utf-8", out)
}

func (s *Server) handleTermLookup(c *gin.Context) {
	term := strings.TrimSpace(c.Query("term"))
	if term == "" {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "term 不能为空"}})
		return
	}
	out, err := s.callEngine(gin.H{"task": "term_lookup", "term": term})
	if err != nil {
		c.JSON(502, gin.H{"error": gin.H{"code": "UPSTREAM_LLM", "message": err.Error()}})
		return
	}
	c.Data(200, "application/json; charset=utf-8", out)
}

func (s *Server) handleListUsers(c *gin.Context) {
	if u := s.currentUser(c); u == nil || u.Role != "admin" {
		c.JSON(403, gin.H{"error": gin.H{"code": "FORBIDDEN", "message": "仅管理员可操作"}})
		return
	}
	c.JSON(200, gin.H{"items": s.auth.List()})
}

// handleRegister 自助注册：公开接口，按 IP 限流；只创建普通角色，不能建管理员。
func (s *Server) handleRegister(c *gin.Context) {
	var body struct {
		EmployeeNo string `json:"employee_no"`
		Name       string `json:"name"`
		Password   string `json:"password"`
	}
	if err := c.ShouldBindJSON(&body); err != nil {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "请求格式错误"}})
		return
	}
	account := strings.TrimSpace(body.EmployeeNo)
	name := strings.TrimSpace(body.Name)
	if len(account) < 3 || len(account) > 32 {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "用户名长度需在 3–32 个字符之间"}})
		return
	}
	if !regexp.MustCompile(`^[A-Za-z0-9_]+$`).MatchString(account) {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "用户名只能包含字母、数字与下划线"}})
		return
	}
	if len(body.Password) < 8 || !regexp.MustCompile(`[A-Za-z]`).MatchString(body.Password) ||
		!regexp.MustCompile(`[0-9]`).MatchString(body.Password) {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "密码至少 8 位，且需同时包含字母与数字"}})
		return
	}
	if name == "" {
		name = account
	}
	user, err := s.auth.Create(account, name, "clinician", body.Password)
	if err != nil {
		c.JSON(409, gin.H{"error": gin.H{"code": "CONFLICT", "message": "该用户名已被占用"}})
		return
	}
	ttl := 8 * time.Hour
	token := s.token.Issue(user.ID, ttl)
	c.SetCookie("sid", token, int(ttl.Seconds()), "/", "", false, true)
	s.audit.Record(user.EmployeeNo, "register", "", "ok", gin.H{})
	c.JSON(201, gin.H{"user": user.public()})
}

func (s *Server) handleCreateUser(c *gin.Context) {
	if u := s.currentUser(c); u == nil || u.Role != "admin" {
		c.JSON(403, gin.H{"error": gin.H{"code": "FORBIDDEN", "message": "仅管理员可操作"}})
		return
	}
	var body struct {
		EmployeeNo string `json:"employee_no"`
		Name       string `json:"name"`
		Role       string `json:"role"`
		Password   string `json:"password"`
	}
	if err := c.ShouldBindJSON(&body); err != nil || body.EmployeeNo == "" || len(body.Password) < 8 {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "工号必填，密码至少 8 位"}})
		return
	}
	if body.Role == "" {
		body.Role = "clinician"
	}
	user, err := s.auth.Create(body.EmployeeNo, body.Name, body.Role, body.Password)
	if err != nil {
		c.JSON(409, gin.H{"error": gin.H{"code": "CONFLICT", "message": err.Error()}})
		return
	}
	c.JSON(201, gin.H{"user": user.public()})
}

// ownerID 返回当前会话归属：登录用户用 ID，访客用空字符串。
func (s *Server) ownerID(c *gin.Context) string {
	if u := s.currentUser(c); u != nil {
		return u.ID
	}
	return ""
}

// currentUser 从 cookie 解析当前用户。
func (s *Server) currentUser(c *gin.Context) *User {
	token, err := c.Cookie("sid")
	if err != nil || token == "" {
		return nil
	}
	userID, ok := s.token.Resolve(token)
	if !ok {
		return nil
	}
	return s.auth.ByID(userID)
}

// optionalAuth 解析 cookie 里的令牌，不强制登录；访客以空 owner 继续。
func (s *Server) optionalAuth() gin.HandlerFunc {
	return func(c *gin.Context) {
		if user := s.currentUser(c); user != nil {
			c.Set("user", user)
		}
		c.Next()
	}
}

// requireAuth 仅用于管理类接口。
func (s *Server) requireAuth() gin.HandlerFunc {
	return func(c *gin.Context) {
		if s.currentUser(c) == nil {
			c.AbortWithStatusJSON(401, gin.H{"error": gin.H{
				"code": "AUTH_REQUIRED", "message": "请先登录"}})
			return
		}
		c.Next()
	}
}

func (s *Server) handleHealth(c *gin.Context) {
	c.JSON(200, gin.H{"status": "ok", "engine": "mock", "time": time.Now().Format(time.RFC3339)})
}

// handleStats 读训练阶段产出的图谱统计，不重复计算。

func (s *Server) handleUsageStats(c *gin.Context) {
	u := s.currentUser(c)
	if u == nil || u.Role != "admin" {
		c.JSON(403, gin.H{"error": gin.H{"code": "FORBIDDEN", "message": "仅管理员可查看"}})
		return
	}
	c.JSON(200, s.stats.usageSnapshot())
}

func (s *Server) handleDeidStats(c *gin.Context) {
	u := s.currentUser(c)
	if u == nil || u.Role != "admin" {
		c.JSON(403, gin.H{"error": gin.H{"code": "FORBIDDEN", "message": "仅管理员可查看"}})
		return
	}
	c.JSON(200, s.stats.deidSnapshot())
}

// countJSON 读取 data/processed 下映射文件的条目数；文件不存在返回 0。
func countJSON(root, name string) int {
	raw, err := os.ReadFile(filepath.Join(root, "data", "processed", name))
	if err != nil {
		return 0
	}
	var generic map[string]json.RawMessage
	if json.Unmarshal(raw, &generic) != nil {
		return 0
	}
	if terms, ok := generic["terms"]; ok {
		var nested map[string]json.RawMessage
		if json.Unmarshal(terms, &nested) == nil {
			return len(nested)
		}
	}
	// term_en.json 是平铺结构，去掉 _meta 之类的键
	count := 0
	for k := range generic {
		if !strings.HasPrefix(k, "_") {
			count++
		}
	}
	return count
}

// handleTrend 近 N 天使用趋势：按审计日志的日期聚合提问与登录次数。
func (s *Server) handleTrend(c *gin.Context) {
	u := s.currentUser(c)
	if u == nil || u.Role != "admin" {
		c.JSON(403, gin.H{"error": gin.H{"code": "FORBIDDEN", "message": "仅管理员可查看"}})
		return
	}
	days := 7
	if raw := c.Query("days"); raw != "" {
		if v, err := strconv.Atoi(raw); err == nil && v > 0 && v <= 30 {
			days = v
		}
	}

	type bucket struct {
		Date   string `json:"date"`
		Asks   int    `json:"asks"`
		Logins int    `json:"logins"`
	}
	byDate := map[string]*bucket{}
	order := make([]string, 0, days)
	for i := days - 1; i >= 0; i-- {
		date := time.Now().AddDate(0, 0, -i).Format("2006-01-02")
		byDate[date] = &bucket{Date: date}
		order = append(order, date)
	}

	for _, e := range s.audit.List("", "", 5000) {
		ts, err := time.Parse(time.RFC3339, e.TS)
		if err != nil {
			continue
		}
		b, ok := byDate[ts.Format("2006-01-02")]
		if !ok {
			continue
		}
		switch e.Action {
		case "ask":
			b.Asks++
		case "login":
			b.Logins++
		}
	}

	out := make([]*bucket, 0, days)
	for _, d := range order {
		out = append(out, byDate[d])
	}
	c.JSON(200, gin.H{"days": out})
}

func (s *Server) handleStats(c *gin.Context) {
	payload := gin.H{
		"sessions":   len(s.store.List(s.ownerID(c))),
		"kg_nodes":   0,
		"kg_edges":   0,
		"papers":     0,
		"snomed":     countJSON(s.cfg.Root, "snomed_cardio.json"),
		"icd11":      countJSON(s.cfg.Root, "icd11_cardio.json"),
		"icd10":      countJSON(s.cfg.Root, "icd10_cardio.json"),
		"note":       "LLM 未接入，检索与图谱已可用",
		"kb_version": "stub",
	}
	if raw, err := os.ReadFile(filepath.Join(s.cfg.Root, "reports", "kg_stats.json")); err == nil {
		var kg struct {
			Nodes         int            `json:"nodes"`
			Edges         int            `json:"edges"`
			RelationTypes map[string]int `json:"relation_types"`
		}
		if json.Unmarshal(raw, &kg) == nil {
			payload["kg_nodes"] = kg.Nodes
			payload["kg_edges"] = kg.Edges
			payload["kg_relation_types"] = len(kg.RelationTypes)
			payload["kb_version"] = fmt.Sprintf("kg-%dn%de", kg.Nodes, kg.Edges)
		}
	}
	// 生成引擎状态：有 Key 即 DeepSeek，否则抽取式兜底
	llmReady := strings.TrimSpace(os.Getenv("DEEPSEEK_API_KEY")) != ""
	if !llmReady {
		if cred, err := os.ReadFile(filepath.Join(os.Getenv("USERPROFILE"), ".dsh", ".credentials.yaml")); err == nil {
			llmReady = strings.Contains(string(cred), "DEEPSEEK_API_KEY")
		}
	}
	payload["llm_available"] = llmReady
	if llmReady {
		payload["note"] = "生成引擎：DeepSeek（可用）；检索与图谱已接入"
	} else {
		payload["note"] = "生成引擎：抽取式兜底（未配置 LLM Key）"
	}
	if f, err := os.Open(filepath.Join(s.cfg.Root, "data", "processed", "pubmed_cardio.jsonl")); err == nil {
		count := 0
		scanner := bufio.NewScanner(f)
		scanner.Buffer(make([]byte, 1024*1024), 4*1024*1024)
		for scanner.Scan() {
			if len(bytes.TrimSpace(scanner.Bytes())) > 0 {
				count++
			}
		}
		_ = f.Close()
		payload["papers"] = count
	}
	c.JSON(200, payload)
}

func (s *Server) handleListSessions(c *gin.Context) {
	if c.Query("trash") == "1" {
		s.store.PurgeExpired(30)
		items := s.store.ListTrash(s.ownerID(c))
		c.JSON(200, gin.H{"items": items})
		return
	}
	c.JSON(200, gin.H{"items": s.store.List(s.ownerID(c))})
}

func (s *Server) handleCreateSession(c *gin.Context) {
	var body struct {
		Title string `json:"title"`
	}
	_ = c.ShouldBindJSON(&body)
	title := strings.TrimSpace(body.Title)
	if title == "" {
		title = "新对话"
	}
	c.JSON(201, s.store.Create(title, s.ownerID(c)))
}

func (s *Server) handleUpdateSession(c *gin.Context) {
	id := c.Param("id")
	if !s.store.CanAccess(id, s.ownerID(c)) {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话不存在"}})
		return
	}
	var body struct {
		Title    *string `json:"title"`
		Pinned   *bool   `json:"pinned"`
		Archived *bool   `json:"archived"`
	}
	if err := c.ShouldBindJSON(&body); err != nil {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "请求格式错误"}})
		return
	}
	if body.Title != nil {
		title := strings.TrimSpace(*body.Title)
		if title == "" {
			c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "标题不能为空"}})
			return
		}
		s.store.Rename(id, title)
	}
	if body.Pinned != nil || body.Archived != nil {
		s.store.SetFlags(id, body.Pinned, body.Archived)
	}
	c.JSON(200, gin.H{"ok": true})
}

func (s *Server) handleRenameSession(c *gin.Context) {
	var body struct {
		Title string `json:"title"`
	}
	if err := c.ShouldBindJSON(&body); err != nil || strings.TrimSpace(body.Title) == "" {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "title 不能为空"}})
		return
	}
	if !s.store.Rename(c.Param("id"), strings.TrimSpace(body.Title)) {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话不存在"}})
		return
	}
	c.JSON(200, gin.H{"ok": true})
}

// handleCreateShare 生成只读分享链接（需要登录且是会话所有者）。
// handleListShares 列出该会话已有的分享链接。
func (s *Server) handleListShares(c *gin.Context) {
	id := c.Param("id")
	if !s.store.CanAccess(id, s.ownerID(c)) {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话不存在"}})
		return
	}
	c.JSON(200, gin.H{"items": s.shares.List(id)})
}

func (s *Server) handleCreateShare(c *gin.Context) {
	id := c.Param("id")
	u := s.currentUser(c)
	if u == nil || !s.store.CanAccess(id, s.ownerID(c)) {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话不存在"}})
		return
	}
	var body struct {
		Days int `json:"days"`
	}
	_ = c.ShouldBindJSON(&body)
	token, item := s.shares.Create(id, u.EmployeeNo, body.Days)
	s.audit.Record(u.EmployeeNo, "share_create", id, "ok", gin.H{"days": body.Days})
	c.JSON(200, gin.H{
		"token":      token,
		"url":        "/?share=" + token,
		"expires_at": item.ExpiresAt,
	})
}

// handleGetShare 只读读取：不需要登录，返回会话标题与消息。
// handleRevokeShare 撤销分享链接（仅会话所有者）。
func (s *Server) handleRevokeShare(c *gin.Context) {
	token := c.Param("token")
	item, ok := s.shares.Get(token)
	if !ok {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "链接不存在"}})
		return
	}
	if !s.store.CanAccess(item.SessionID, s.ownerID(c)) {
		c.JSON(403, gin.H{"error": gin.H{"code": "FORBIDDEN", "message": "无权撤销"}})
		return
	}
	s.shares.RevokeOne(token)
	if u := s.currentUser(c); u != nil {
		s.audit.Record(u.EmployeeNo, "share_revoke", item.SessionID, "ok", gin.H{"token": token[:8]})
	}
	c.JSON(200, gin.H{"ok": true})
}

func (s *Server) handleGetShare(c *gin.Context) {
	item, ok := s.shares.Get(c.Param("token"))
	if !ok {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "链接不存在或已过期"}})
		return
	}
	s.shares.Touch(c.Param("token"))
	sess := s.store.Get(item.SessionID)
	if sess == nil || sess.DeletedAt != "" {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话已不可用"}})
		return
	}
	events, _ := s.store.Events(item.SessionID, 0)
	msgs := make([]gin.H, 0, len(events))
	for _, ev := range events {
		switch ev.Type {
		case "user":
			var p struct {
				Text string `json:"text"`
			}
			_ = json.Unmarshal(ev.Payload, &p)
			if p.Text != "" {
				msgs = append(msgs, gin.H{"type": "user", "payload": gin.H{"text": p.Text}})
			}
		case "assistant":
			var p map[string]any
			if json.Unmarshal(ev.Payload, &p) == nil {
				msgs = append(msgs, gin.H{"type": "assistant", "payload": p})
			}
		}
	}
	c.JSON(200, gin.H{
		"title":      sess.Title,
		"created_at": sess.CreatedAt,
		"expires_at": item.ExpiresAt,
		"messages":   msgs,
	})
}

func (s *Server) handlePurgeSession(c *gin.Context) {
	id := c.Param("id")
	if !s.store.CanAccess(id, s.ownerID(c)) {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话不存在"}})
		return
	}
	s.store.Purge(id)
	c.JSON(200, gin.H{"ok": true})
}

func (s *Server) handleRestoreSession(c *gin.Context) {
	id := c.Param("id")
	if !s.store.CanAccess(id, s.ownerID(c)) {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话不存在"}})
		return
	}
	if !s.store.Restore(id) {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话不存在"}})
		return
	}
	c.JSON(200, gin.H{"ok": true})
}

func (s *Server) handleDeleteSession(c *gin.Context) {
	if !s.store.Delete(c.Param("id")) {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话不存在"}})
		return
	}
	c.JSON(200, gin.H{"ok": true})
}

func (s *Server) handleEvents(c *gin.Context) {
	id := c.Param("id")
	if !s.store.CanAccess(id, s.ownerID(c)) {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话不存在"}})
		return
	}
	var since int64
	if raw := c.Query("since"); raw != "" {
		var v int64
		if _, err := fmt.Sscanf(raw, "%d", &v); err == nil {
			since = v
		}
	}
	events, err := s.store.Events(id, since)
	if err != nil {
		c.JSON(500, gin.H{"error": gin.H{"code": "INTERNAL", "message": err.Error()}})
		return
	}
	c.JSON(200, gin.H{"events": events, "gap": false})
}

// handleAsk 把问题交给 Python 引擎，再把结果写入事件流。

// handleAskStream 把引擎的逐行 JSON 转成 SSE，前端按事件增量渲染。
// registerRun 记录会话当前正在跑的生成，供 /ask/cancel 主动中断。
func (s *Server) registerRun(sessionID string, cancel context.CancelFunc) {
	s.mu.Lock()
	if old, ok := s.runs[sessionID]; ok {
		old()
	}
	s.runs[sessionID] = cancel
	s.mu.Unlock()
}

func (s *Server) unregisterRun(sessionID string) {
	s.mu.Lock()
	delete(s.runs, sessionID)
	s.mu.Unlock()
}

// handleAskCancel 主动中断某会话正在进行的生成。
func (s *Server) handleAskCancel(c *gin.Context) {
	sessionID := c.Param("id")
	if !s.store.CanAccess(sessionID, s.ownerID(c)) {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话不存在"}})
		return
	}
	s.mu.Lock()
	cancel, ok := s.runs[sessionID]
	s.mu.Unlock()
	if ok && cancel != nil {
		cancel()
		c.JSON(200, gin.H{"cancelled": true})
		return
	}
	c.JSON(200, gin.H{"cancelled": false, "reason": "没有进行中的生成"})
}

func (s *Server) handleAskStream(c *gin.Context) {
	sessionID := c.Param("id")
	if !s.store.CanAccess(sessionID, s.ownerID(c)) {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话不存在"}})
		return
	}
	var body struct {
		Question      string `json:"question"`
		DeidConfirmed bool   `json:"deid_confirmed"`
		Model         string `json:"model"`
		MaxTokens     int    `json:"max_tokens"`
	}
	if err := c.ShouldBindJSON(&body); err != nil || strings.TrimSpace(body.Question) == "" {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "question 不能为空"}})
		return
	}
	original := strings.TrimSpace(body.Question)
	spans := scanSensitive(original)
	types := make([]string, 0, len(spans))
	for _, sp := range spans {
		if t, ok := sp["type"].(string); ok {
			types = append(types, t)
		}
	}
	s.stats.recordDeid(types)
	if len(spans) > 0 && !body.DeidConfirmed {
		c.JSON(422, gin.H{"error": gin.H{"code": "DEID_REQUIRED",
			"message": "检测到未脱敏的敏感信息，请确认后再提交", "detail": gin.H{"spans": spans}}})
		return
	}
	masked := original
	if len(spans) > 0 {
		masked = maskText(original, spans)
	}
	if left := scanSensitive(masked); len(left) > 0 {
		c.JSON(409, gin.H{"error": gin.H{"code": "DEID_TOKEN_MISMATCH",
			"message": "脱敏未完全覆盖，请重新确认", "detail": gin.H{"spans": left}}})
		return
	}

	ctx, cancel := context.WithTimeout(c.Request.Context(), 120*time.Second)
	defer cancel()
	s.registerRun(sessionID, cancel)
	defer s.unregisterRun(sessionID)

	payload, _ := json.Marshal(gin.H{
		"question": masked, "stream": true, "deid_confirmed": true, "model": body.Model,
		"max_tokens": body.MaxTokens,
		"history":    s.recentHistory(sessionID, 6), "summary": s.latestSummary(sessionID),
	})
	cmd := exec.CommandContext(ctx, s.cfg.Python, s.cfg.Script)
	cmd.Dir = s.cfg.Root
	cmd.Stdin = bytes.NewReader(payload)
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		c.JSON(500, gin.H{"error": gin.H{"code": "INTERNAL", "message": err.Error()}})
		return
	}
	cmd.Stderr = os.Stderr
	if err := cmd.Start(); err != nil {
		c.JSON(502, gin.H{"error": gin.H{"code": "UPSTREAM_LLM", "message": "引擎启动失败"}})
		return
	}

	c.Header("Content-Type", "text/event-stream; charset=utf-8")
	c.Header("Cache-Control", "no-cache")
	c.Header("X-Accel-Buffering", "no")
	c.Writer.Flush()

	s.store.Append(sessionID, "user", gin.H{"text": masked, "deid": len(spans) > 0,
		"original_sha256": sha256Hex(original)})

	scanner := bufio.NewScanner(stdout)
	scanner.Buffer(make([]byte, 1024*1024), 8*1024*1024)
	var donePayload json.RawMessage
	var partial strings.Builder
	var retrieval gin.H
	for scanner.Scan() {
		line := bytes.TrimSpace(scanner.Bytes())
		if len(line) == 0 {
			continue
		}
		var head struct {
			Type string `json:"type"`
		}
		if json.Unmarshal(line, &head) != nil {
			continue
		}
		switch head.Type {
		case "retrieval":
			_ = json.Unmarshal(line, &retrieval)
		case "delta":
			var d struct {
				Text string `json:"text"`
			}
			if json.Unmarshal(line, &d) == nil {
				partial.WriteString(d.Text)
			}
		case "done":
			donePayload = append(json.RawMessage(nil), line...)
			s.stats.recordUsage(line)
		}
		c.SSEvent(head.Type, json.RawMessage(line))
		c.Writer.Flush()
	}
	_ = cmd.Wait()

	switch {
	case len(donePayload) > 0:
		s.stats.recordUsage(donePayload)
		if _, err := s.store.Append(sessionID, "assistant", donePayload); err == nil {
			s.maybeTitle(sessionID)
			s.maybeSummarize(sessionID)
		}
	case partial.Len() > 0:
		// 客户端中途停止：把已生成的部分存档，标记 stopped，刷新后仍可见
		payload := gin.H{
			"answer":      partial.String(),
			"citations":   retrieval["citations"],
			"entities":    retrieval["entities"],
			"graph_paths": retrieval["graph_paths"],
			"papers":      retrieval["papers"],
			"meta": gin.H{
				"model_version": "stopped",
				"stopped":       true,
				"partial":       true,
				"degraded":      false,
			},
		}
		_, _ = s.store.Append(sessionID, "assistant", payload)
		if u := s.currentUser(c); u != nil {
			s.audit.Record(u.EmployeeNo, "ask_stopped", sessionID, "ok",
				gin.H{"chars": partial.Len()})
		}
	default:
		c.SSEvent("failed", gin.H{"code": "UPSTREAM_LLM", "message": "生成中断"})
		c.Writer.Flush()
	}
}

// handleGuestAsk 匿名问答：不建服务端会话、不落盘，问答由前端自己保存。
func (s *Server) handleGuestAsk(c *gin.Context) {
	var body struct {
		Question      string  `json:"question"`
		DeidConfirmed bool    `json:"deid_confirmed"`
		History       []gin.H `json:"history"`
		Summary       string  `json:"summary"`
		Model         string  `json:"model"`
	}
	if err := c.ShouldBindJSON(&body); err != nil || strings.TrimSpace(body.Question) == "" {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "question 不能为空"}})
		return
	}
	original := strings.TrimSpace(body.Question)
	spans := scanSensitive(original)
	types := make([]string, 0, len(spans))
	for _, sp := range spans {
		if t, ok := sp["type"].(string); ok {
			types = append(types, t)
		}
	}
	s.stats.recordDeid(types)
	if len(spans) > 0 && !body.DeidConfirmed {
		c.JSON(422, gin.H{"error": gin.H{"code": "DEID_REQUIRED",
			"message": "检测到未脱敏的敏感信息，请确认后再提交", "detail": gin.H{"spans": spans}}})
		return
	}
	masked := original
	if len(spans) > 0 {
		masked = maskText(original, spans)
	}
	if left := scanSensitive(masked); len(left) > 0 {
		c.JSON(409, gin.H{"error": gin.H{"code": "DEID_TOKEN_MISMATCH",
			"message": "脱敏未完全覆盖，请重新确认", "detail": gin.H{"spans": left}}})
		return
	}

	ctx, cancel := context.WithTimeout(c.Request.Context(), 90*time.Second)
	defer cancel()
	payload, _ := json.Marshal(gin.H{"question": masked, "deid_confirmed": true, "model": body.Model,
		"history": body.History, "summary": body.Summary})
	cmd := exec.CommandContext(ctx, s.cfg.Python, s.cfg.Script)
	cmd.Dir = s.cfg.Root
	cmd.Stdin = bytes.NewReader(payload)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	if err := cmd.Run(); err != nil {
		c.JSON(502, gin.H{"error": gin.H{"code": "UPSTREAM_LLM", "message": "引擎执行失败",
			"detail": truncate(stderr.String(), 400)}})
		return
	}
	if !json.Valid(stdout.Bytes()) {
		c.JSON(502, gin.H{"error": gin.H{"code": "UPSTREAM_LLM", "message": "引擎输出不是合法 JSON"}})
		return
	}
	s.stats.recordUsage(stdout.Bytes())
	c.Data(200, "application/json; charset=utf-8", stdout.Bytes())
}

// handleClaimSessions 把浏览器本地的匿名会话迁移到当前账号下。

// handleGuestAskStream 匿名流式问答：同样的 SSE 事件，但不写服务端会话。
func (s *Server) handleGuestAskStream(c *gin.Context) {
	var body struct {
		Question      string  `json:"question"`
		DeidConfirmed bool    `json:"deid_confirmed"`
		History       []gin.H `json:"history"`
		Summary       string  `json:"summary"`
		Model         string  `json:"model"`
	}
	if err := c.ShouldBindJSON(&body); err != nil || strings.TrimSpace(body.Question) == "" {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "question 不能为空"}})
		return
	}
	original := strings.TrimSpace(body.Question)
	spans := scanSensitive(original)
	types := make([]string, 0, len(spans))
	for _, sp := range spans {
		if t, ok := sp["type"].(string); ok {
			types = append(types, t)
		}
	}
	s.stats.recordDeid(types)
	if len(spans) > 0 && !body.DeidConfirmed {
		c.JSON(422, gin.H{"error": gin.H{"code": "DEID_REQUIRED",
			"message": "检测到未脱敏的敏感信息，请确认后再提交", "detail": gin.H{"spans": spans}}})
		return
	}
	masked := original
	if len(spans) > 0 {
		masked = maskText(original, spans)
	}
	if left := scanSensitive(masked); len(left) > 0 {
		c.JSON(409, gin.H{"error": gin.H{"code": "DEID_TOKEN_MISMATCH",
			"message": "脱敏未完全覆盖，请重新确认", "detail": gin.H{"spans": left}}})
		return
	}

	ctx, cancel := context.WithTimeout(c.Request.Context(), 120*time.Second)
	defer cancel()
	payload, _ := json.Marshal(gin.H{"question": masked, "stream": true,
		"deid_confirmed": true, "history": body.History, "summary": body.Summary})
	cmd := exec.CommandContext(ctx, s.cfg.Python, s.cfg.Script)
	cmd.Dir = s.cfg.Root
	cmd.Stdin = bytes.NewReader(payload)
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		c.JSON(500, gin.H{"error": gin.H{"code": "INTERNAL", "message": err.Error()}})
		return
	}
	if err := cmd.Start(); err != nil {
		c.JSON(502, gin.H{"error": gin.H{"code": "UPSTREAM_LLM", "message": "引擎启动失败"}})
		return
	}
	c.Header("Content-Type", "text/event-stream; charset=utf-8")
	c.Header("Cache-Control", "no-cache")
	c.Header("X-Accel-Buffering", "no")
	c.Writer.Flush()

	scanner := bufio.NewScanner(stdout)
	scanner.Buffer(make([]byte, 1024*1024), 8*1024*1024)
	for scanner.Scan() {
		line := bytes.TrimSpace(scanner.Bytes())
		if len(line) == 0 {
			continue
		}
		var head struct {
			Type string `json:"type"`
		}
		if json.Unmarshal(line, &head) != nil {
			continue
		}
		if head.Type == "done" {
			s.stats.recordUsage(line)
		}
		c.SSEvent(head.Type, json.RawMessage(line))
		c.Writer.Flush()
	}
	_ = cmd.Wait()
}

func (s *Server) handleClaimSessions(c *gin.Context) {
	user := s.currentUser(c)
	if user == nil {
		c.JSON(401, gin.H{"error": gin.H{"code": "AUTH_REQUIRED", "message": "请先登录"}})
		return
	}
	var body struct {
		Sessions []struct {
			ClientID string  `json:"client_id"`
			Title    string  `json:"title"`
			Events   []Event `json:"events"`
		} `json:"sessions"`
	}
	if err := c.ShouldBindJSON(&body); err != nil {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "请求格式错误"}})
		return
	}
	if len(body.Sessions) > 20 {
		c.JSON(413, gin.H{"error": gin.H{"code": "PAYLOAD_TOO_LARGE", "message": "单次最多 20 个会话"}})
		return
	}
	type claimed struct {
		ClientID  string `json:"client_id"`
		SessionID string `json:"session_id"`
	}
	out := make([]claimed, 0, len(body.Sessions))
	for _, item := range body.Sessions {
		title := strings.TrimSpace(item.Title)
		if title == "" {
			title = "导入的会话"
		}
		sess := s.store.Create(title, user.ID)
		for _, ev := range item.Events {
			if ev.Type == "session" || len(ev.Payload) == 0 {
				continue
			}
			_, _ = s.store.Append(sess.ID, ev.Type, ev.Payload)
		}
		out = append(out, claimed{ClientID: item.ClientID, SessionID: sess.ID})
	}
	c.JSON(200, gin.H{"claimed": out})
}

func (s *Server) handleAsk(c *gin.Context) {
	id := c.Param("id")
	if !s.store.CanAccess(id, s.ownerID(c)) {
		c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "会话不存在"}})
		return
	}

	var body struct {
		Question      string `json:"question"`
		DeidConfirmed bool   `json:"deid_confirmed"`
		Model         string `json:"model"`
		MaxTokens     int    `json:"max_tokens"`
	}
	if err := c.ShouldBindJSON(&body); err != nil || strings.TrimSpace(body.Question) == "" {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "question 不能为空"}})
		return
	}
	question := strings.TrimSpace(body.Question)
	if len([]rune(question)) > 500 {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "问题不能超过 500 字"}})
		return
	}

	// 脱敏闸门：检测到敏感片段且未确认 → 422，附带候选
	original := question
	spans := scanSensitive(question)
	if len(spans) > 0 && !body.DeidConfirmed {
		c.JSON(422, gin.H{"error": gin.H{
			"code": "DEID_REQUIRED", "message": "检测到未脱敏的敏感信息，请确认后再提交",
			"detail": gin.H{"spans": spans},
		}})
		return
	}

	// 确认后：入库与送模型的都是掩码文本，原文只在本请求内存中存活
	masked := original
	if len(spans) > 0 {
		masked = maskText(original, spans)
	}
	// 二次扫描兜底：掩码没覆盖住就拒绝，不把残留发出去
	if left := scanSensitive(masked); len(left) > 0 {
		c.JSON(409, gin.H{"error": gin.H{
			"code": "DEID_TOKEN_MISMATCH", "message": "脱敏未完全覆盖，请重新确认",
			"detail": gin.H{"spans": left},
		}})
		return
	}

	// 取最近 3 轮问答作为上下文（含上一轮实体，供指代消解）
	history := s.recentHistory(id, 6)

	ctx, cancel := context.WithTimeout(c.Request.Context(), 120*time.Second)
	defer cancel()
	payload, _ := json.Marshal(gin.H{"question": masked, "deid_confirmed": body.DeidConfirmed, "model": body.Model,
		"max_tokens": body.MaxTokens,
		"history":    history, "summary": s.latestSummary(id)})
	cmd := exec.CommandContext(ctx, s.cfg.Python, s.cfg.Script)
	cmd.Dir = s.cfg.Root
	cmd.Stdin = bytes.NewReader(payload)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	if err := cmd.Run(); err != nil {
		if ctx.Err() == context.DeadlineExceeded {
			c.JSON(504, gin.H{"error": gin.H{"code": "UPSTREAM_LLM", "message": "推理超时（120s）"}})
			return
		}
		c.JSON(502, gin.H{"error": gin.H{"code": "UPSTREAM_LLM",
			"message": "引擎执行失败", "detail": truncate(stderr.String(), 500)}})
		return
	}
	if !json.Valid(stdout.Bytes()) {
		c.JSON(502, gin.H{"error": gin.H{"code": "UPSTREAM_LLM", "message": "引擎输出不是合法 JSON"}})
		return
	}

	var result json.RawMessage = stdout.Bytes()
	s.stats.recordUsage(result)
	if u := s.currentUser(c); u != nil {
		s.audit.Record(u.EmployeeNo, "ask", id, "ok", gin.H{"chars": len(masked)})
	}

	userEvent, _ := s.store.Append(id, "user", gin.H{
		"text": masked, "deid": len(spans) > 0, "original_sha256": sha256Hex(original)})
	assistantEvent, _ := s.store.Append(id, "assistant", result)

	s.maybeTitle(id)
	s.maybeSummarize(id)

	c.JSON(200, gin.H{
		"turn_id": assistantEvent.ID,
		"result":  result,
		"events":  []Event{userEvent, assistantEvent},
	})
}

// latestSummary 取最近一条 summary 事件。
func (s *Server) latestSummary(sessionID string) string {
	events, err := s.store.Events(sessionID, 0)
	if err != nil {
		return ""
	}
	for i := len(events) - 1; i >= 0; i-- {
		if events[i].Type == "summary" {
			var p struct {
				Text string `json:"text"`
			}
			_ = json.Unmarshal(events[i].Payload, &p)
			return p.Text
		}
	}
	return ""
}

// maybeSummarize 每 6 轮把更早的对话压成一条摘要事件。
// maybeTitle 首轮结束后用 LLM 生成 6–12 字标题。
func (s *Server) maybeTitle(sessionID string) {
	sess := s.store.Get(sessionID)
	if sess == nil {
		return
	}
	// 只给「默认标题」的会话起名；中英文界面各有一种默认值
	if sess.Title != "新对话" && sess.Title != "New chat" && sess.Title != "" {
		return
	}
	events, err := s.store.Events(sessionID, 0)
	if err != nil {
		return
	}
	var lines []string
	for _, ev := range events {
		switch ev.Type {
		case "user":
			var p struct {
				Text string `json:"text"`
			}
			_ = json.Unmarshal(ev.Payload, &p)
			lines = append(lines, "用户："+p.Text)
		case "assistant":
			var p struct {
				Answer string `json:"answer"`
			}
			_ = json.Unmarshal(ev.Payload, &p)
			lines = append(lines, "助手："+p.Answer)
		}
	}
	if len(lines) == 0 {
		return
	}
	payload, _ := json.Marshal(gin.H{"task": "title", "text": strings.Join(lines, "\n")})
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, s.cfg.Python, s.cfg.Script)
	cmd.Dir = s.cfg.Root
	cmd.Stdin = bytes.NewReader(payload)
	out, err := cmd.Output()
	if err != nil {
		log.Printf("标题生成失败（引擎退出）：%v", err)
		return
	}
	// 引擎可能把日志混进 stdout，取最后一行合法 JSON
	var parsed struct {
		Title string `json:"title"`
	}
	ok := false
	for _, line := range strings.Split(strings.TrimSpace(string(out)), "\n") {
		line = strings.TrimSpace(line)
		if line == "" || !strings.HasPrefix(line, "{") {
			continue
		}
		if json.Unmarshal([]byte(line), &parsed) == nil && parsed.Title != "" {
			ok = true
		}
	}
	if ok {
		s.store.Rename(sessionID, parsed.Title)
		log.Printf("会话标题已更新：%s → %s", sessionID, parsed.Title)
	} else {
		log.Printf("标题生成失败（无有效 JSON）：%s", strings.TrimSpace(string(out))[:min(120, len(strings.TrimSpace(string(out))))])
	}
}

func (s *Server) maybeSummarize(sessionID string) {
	sess := s.store.Get(sessionID)
	if sess == nil || sess.TurnCount == 0 || sess.TurnCount%6 != 0 {
		return
	}
	events, err := s.store.Events(sessionID, 0)
	if err != nil {
		return
	}
	var lines []string
	for _, ev := range events {
		switch ev.Type {
		case "user":
			var p struct {
				Text string `json:"text"`
			}
			_ = json.Unmarshal(ev.Payload, &p)
			lines = append(lines, "用户："+p.Text)
		case "assistant":
			var p struct {
				Answer string `json:"answer"`
			}
			_ = json.Unmarshal(ev.Payload, &p)
			lines = append(lines, "助手："+p.Answer)
		}
	}
	if len(lines) == 0 {
		return
	}
	payload, _ := json.Marshal(gin.H{"task": "summarize", "text": strings.Join(lines, "\n")})
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, s.cfg.Python, s.cfg.Script)
	cmd.Dir = s.cfg.Root
	cmd.Stdin = bytes.NewReader(payload)
	out, err := cmd.Output()
	if err != nil || !json.Valid(out) {
		return
	}
	var parsed struct {
		Text   string `json:"text"`
		Method string `json:"method"`
	}
	if json.Unmarshal(out, &parsed) != nil || parsed.Text == "" {
		return
	}
	_, _ = s.store.Append(sessionID, "summary", gin.H{
		"text": parsed.Text, "method": parsed.Method, "turns": sess.TurnCount,
	})
}

func (s *Server) handleDeidScan(c *gin.Context) {
	var body struct {
		Text string `json:"text"`
	}
	if err := c.ShouldBindJSON(&body); err != nil {
		c.JSON(400, gin.H{"error": gin.H{"code": "VALIDATION", "message": "text 不能为空"}})
		return
	}
	c.JSON(200, gin.H{"spans": scanSensitive(body.Text), "model": "rules-v1"})
}

// scanSensitive 用正则识别几类常见敏感信息，返回位置与掩码建议。
func scanSensitive(text string) []gin.H {
	type rule struct {
		name string
		re   *regexp.Regexp
		mask func(string) string
	}
	rules := []rule{
		{"name", regexp.MustCompile(`[\p{Han}]{2,4}(先生|女士|老师|主任|医生)`),
			func(v string) string { return string([]rune(v)[:1]) + "**" }},
		{"admission_no", regexp.MustCompile(`(住院号|门诊号|床号)[:：]?\s*[A-Za-z0-9]{4,16}`),
			func(v string) string { return "****" + v[len(v)-4:] }},
		{"phone", regexp.MustCompile(`1[3-9]\d{9}`),
			func(v string) string { return v[:3] + "****" + v[7:] }},
		{"id_card", regexp.MustCompile(`\d{17}[\dXx]`),
			func(v string) string { return v[:3] + "***********" + v[len(v)-4:] }},
	}
	var spans []gin.H
	for _, r := range rules {
		for _, loc := range r.re.FindAllStringIndex(text, -1) {
			matched := text[loc[0]:loc[1]]
			spans = append(spans, gin.H{
				"start": loc[0], "end": loc[1], "type": r.name,
				"text": matched, "suggestion": r.mask(matched),
			})
		}
	}
	return spans
}

func corsForDev() gin.HandlerFunc {
	return func(c *gin.Context) {
		c.Header("Access-Control-Allow-Origin", "*")
		c.Header("Access-Control-Allow-Headers", "Content-Type")
		c.Header("Access-Control-Allow-Methods", "GET,POST,PATCH,DELETE,OPTIONS")
		if c.Request.Method == "OPTIONS" {
			c.AbortWithStatus(204)
			return
		}
		c.Next()
	}
}

func (s *Server) mountFrontend(router *gin.Engine) {
	dist := filepath.Join(s.cfg.Root, "src", "web", "client", "dist")
	index := filepath.Join(dist, "index.html")
	if _, err := os.Stat(index); err != nil {
		router.NoRoute(func(c *gin.Context) {
			c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND",
				"message": "前端未构建，请先 cd src/web/client && npm run build"}})
		})
		return
	}
	router.Static("/assets", filepath.Join(dist, "assets"))
	router.Static("/figures", filepath.Join(dist, "figures"))
	// public 目录下的根级文件（favicon、logo）需要单独挂载，
	// 否则会落到 NoRoute 回退成 index.html
	for _, name := range []string{"favicon.ico", "logo-64.png", "logo-256.png"} {
		file := filepath.Join(dist, name)
		if _, err := os.Stat(file); err == nil {
			router.StaticFile("/"+name, file)
		}
	}
	router.NoRoute(func(c *gin.Context) {
		if strings.HasPrefix(c.Request.URL.Path, "/api/") {
			c.JSON(404, gin.H{"error": gin.H{"code": "NOT_FOUND", "message": "接口不存在"}})
			return
		}
		// 入口 HTML 不缓存，前端重新构建后刷新即可生效
		c.Header("Cache-Control", "no-store, must-revalidate")
		c.File(index)
	})
}

// running 判断目标地址上是否已有本系统在跑。
func running(base string) bool {
	client := &http.Client{Timeout: 800 * time.Millisecond}
	resp, err := client.Get(base + "/api/v1/health")
	if err != nil {
		return false
	}
	defer resp.Body.Close()
	return resp.StatusCode == 200
}

// openBrowser 用系统默认浏览器打开地址。
func openBrowser(url string) {
	_ = exec.Command("rundll32", "url.dll,FileProtocolHandler", url).Start()
}

func lanIP() string {
	addrs, err := net.InterfaceAddrs()
	if err != nil {
		return ""
	}
	for _, addr := range addrs {
		if ipnet, ok := addr.(*net.IPNet); ok && !ipnet.IP.IsLoopback() && ipnet.IP.To4() != nil {
			return ipnet.IP.String()
		}
	}
	return ""
}

func truncate(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n]
}

// maskText 按 scanSensitive 给出的区间把敏感片段替换为掩码。
// 从后往前替换，避免前面的替换影响后面的偏移。
func maskText(text string, spans []gin.H) string {
	if len(spans) == 0 {
		return text
	}
	runes := []rune(text)
	// spans 里的 start/end 是字节偏移，转成 rune 偏移后统一处理
	type span struct{ start, end int }
	list := make([]span, 0, len(spans))
	for _, s := range spans {
		st, _ := s["start"].(int)
		en, _ := s["end"].(int)
		list = append(list, span{st, en})
	}
	sort.Slice(list, func(i, j int) bool { return list[i].start > list[j].start })
	for _, sp := range list {
		if sp.start < 0 || sp.end > len(text) || sp.start >= sp.end {
			continue
		}
		// 优先用扫描给出的掩码建议（如「张**」），保留可读性；没有则整段打星号
		replacement := ""
		for _, s := range spans {
			if st, _ := s["start"].(int); st == sp.start {
				replacement, _ = s["suggestion"].(string)
				break
			}
		}
		if replacement == "" {
			replacement = strings.Repeat("*", len([]rune(text[sp.start:sp.end])))
		}
		text = text[:sp.start] + replacement + text[sp.end:]
	}
	_ = runes
	return text
}

func sha256Hex(s string) string {
	sum := sha256.Sum256([]byte(s))
	return hex.EncodeToString(sum[:])
}

// recentHistory 返回最近 n 轮的 user/assistant 文本，以及上一轮的实体列表。
func (s *Server) recentHistory(sessionID string, n int) []gin.H {
	events, err := s.store.Events(sessionID, 0)
	if err != nil {
		return nil
	}
	var turns []gin.H
	for _, ev := range events {
		switch ev.Type {
		case "user":
			var p struct {
				Text string `json:"text"`
			}
			_ = json.Unmarshal(ev.Payload, &p)
			if p.Text != "" {
				turns = append(turns, gin.H{"role": "user", "text": p.Text})
			}
		case "assistant":
			var p struct {
				Answer   string `json:"answer"`
				Entities []struct {
					Node string `json:"node"`
				} `json:"entities"`
				Meta struct {
					Stopped bool `json:"stopped"`
				} `json:"meta"`
			}
			_ = json.Unmarshal(ev.Payload, &p)
			if p.Meta.Stopped {
				// 被用户中止的轮次不进上下文：半截内容会误导模型，也让摘要失真。
				// 同时把配对的 user 一起丢掉，避免出现"有问无答"。
				if len(turns) > 0 && turns[len(turns)-1]["role"] == "user" {
					turns = turns[:len(turns)-1]
				}
				continue
			}
			nodes := make([]string, 0, len(p.Entities))
			for _, e := range p.Entities {
				nodes = append(nodes, e.Node)
			}
			turns = append(turns, gin.H{"role": "assistant", "text": p.Answer, "entities": nodes})
		}
	}
	keep := n * 2
	if len(turns) > keep {
		turns = turns[len(turns)-keep:]
	}
	return turns
}
