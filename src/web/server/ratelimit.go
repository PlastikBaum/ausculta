// 限流：每用户/每 IP 10 次/分钟，全局并发 2。
package main

import (
	"io"
	"net/http"
	"sync"
	"time"

	"github.com/gin-gonic/gin"
)

const (
	rateLimitPerMin = 10
	maxConcurrent   = 2
)

type rateBucket struct {
	count int
	reset time.Time
}

type limiter struct {
	mu       sync.Mutex
	buckets  map[string]*rateBucket
	inFlight int
}

func newLimiter() *limiter {
	l := &limiter{buckets: map[string]*rateBucket{}}
	go func() {
		for range time.Tick(2 * time.Minute) {
			l.mu.Lock()
			now := time.Now()
			for k, b := range l.buckets {
				if now.After(b.reset) {
					delete(l.buckets, k)
				}
			}
			l.mu.Unlock()
		}
	}()
	return l
}

// allow 返回 (是否允许, 剩余次数)。
func (l *limiter) allow(key string) (bool, int) {
	l.mu.Lock()
	defer l.mu.Unlock()
	now := time.Now()
	b, ok := l.buckets[key]
	if !ok || now.After(b.reset) {
		l.buckets[key] = &rateBucket{count: 1, reset: now.Add(time.Minute)}
		return true, rateLimitPerMin - 1
	}
	if b.count >= rateLimitPerMin {
		return false, 0
	}
	b.count++
	return true, rateLimitPerMin - b.count
}

func (l *limiter) acquire() bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.inFlight >= maxConcurrent {
		return false
	}
	l.inFlight++
	return true
}

func (l *limiter) release() {
	l.mu.Lock()
	if l.inFlight > 0 {
		l.inFlight--
	}
	l.mu.Unlock()
}

// rateLimit 只拦问答类接口，避免影响列表刷新。
func (s *Server) rateLimit() gin.HandlerFunc {
	return func(c *gin.Context) {
		key := s.ownerID(c)
		if key == "" {
			key = "ip:" + c.ClientIP()
		}
		// 拒绝前把请求体读掉，否则 Windows 上客户端会看到连接重置
		drain := func() {
			if c.Request.Body != nil {
				_, _ = io.Copy(io.Discard, c.Request.Body)
			}
		}
		if ok, left := s.limiter.allow(key); !ok {
			drain()
			c.Header("Retry-After", "60")
			c.AbortWithStatusJSON(http.StatusTooManyRequests, gin.H{"error": gin.H{
				"code":    "RATE_LIMITED",
				"message": "请求过于频繁，请一分钟后再试",
				"detail":  gin.H{"limit_per_min": rateLimitPerMin},
			}})
			return
		} else {
			c.Header("X-RateLimit-Remaining", itoa(left))
		}
		if !s.limiter.acquire() {
			drain()
			c.AbortWithStatusJSON(http.StatusTooManyRequests, gin.H{"error": gin.H{
				"code": "TOO_MANY_CONCURRENT", "message": "当前生成任务较多，请稍后重试",
				"detail": gin.H{"max_concurrent": maxConcurrent},
			}})
			return
		}
		defer s.limiter.release()
		c.Next()
	}
}

func itoa(n int) string {
	if n == 0 {
		return "0"
	}
	buf := [12]byte{}
	i := len(buf)
	for n > 0 {
		i--
		buf[i] = byte('0' + n%10)
		n /= 10
	}
	return string(buf[i:])
}
