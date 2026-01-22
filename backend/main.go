package main

import (
	"encoding/json"
	"log"
	"net/http"
	"sync"
	"strconv" 
	"github.com/gin-gonic/gin"
)

type ReceiveData struct {
	Data string `json:"data"` // 接收前端传来的JSON字符串（可能带[]或不带）
}

var (
	parsedData  []interface{} // 存储解析后的真实数据
	isAvailable bool          // 是否有新数据待前端获取
	mu          sync.Mutex    // 并发安全锁
	highlightedNewsId int     // 当前要高亮的 news_id
    highlightMu       sync.Mutex
)

func main() {
	r := gin.Default()

	// 1. 接收Neo4j数据的接口（增加日志：打印接收和解析后的数据）
	r.POST("/receive", func(c *gin.Context) {
		var req ReceiveData
		if err := c.ShouldBindJSON(&req); err != nil {
			log.Printf("❌ 接收数据绑定失败：%v", err)
			c.JSON(400, gin.H{"error": "JSON格式错误：" + err.Error()})
			return
		}
		log.Printf("✅ 接收到原始数据：%s", req.Data)

		mu.Lock()
		defer mu.Unlock()

		// 解析JSON，兼容带[]（数组）和不带[]（单个对象）
		var dataSlice []interface{}
		if err := json.Unmarshal([]byte(req.Data), &dataSlice); err != nil {
			var singleData map[string]interface{}
			if err := json.Unmarshal([]byte(req.Data), &singleData); err != nil {
				log.Printf("❌ 解析数据失败：%v", err)
				c.JSON(400, gin.H{"error": "解析数据失败：" + err.Error()})
				return
			}
			dataSlice = append(dataSlice, singleData)
			log.Printf("✅ 解析为单个对象数据")
		} else {
			log.Printf("✅ 解析为数组数据，长度：%d", len(dataSlice))
		}

		// 🔥 新增：打印前3条解析后的数据（关键排查）
		log.Printf("📊 解析后数据总条数：%d", len(dataSlice))
		printCount := 3
		if len(dataSlice) < printCount {
			printCount = len(dataSlice)
		}
		for i := 0; i < printCount; i++ {
			dataJson, _ := json.MarshalIndent(dataSlice[i], "", "  ")
			log.Printf("📋 第%d条数据：%s", i+1, dataJson)
		}

		parsedData = dataSlice
		isAvailable = true
		log.Printf("✅ 数据存储成功，标记为可获取")
		c.JSON(200, gin.H{"message": "数据接收成功", "totalCount": len(dataSlice)})
	})

	// 2. 前端轮询检查新数据（增加日志）
	r.GET("/checkNewQuestion", func(ctx *gin.Context) {
		mu.Lock()
		defer mu.Unlock()
		log.Printf("🔍 前端轮询检查新数据，当前是否可用：%v", isAvailable)
		ctx.JSON(http.StatusOK, gin.H{"available": isAvailable})
	})

	// 3. 前端获取数据后重置标记（增加日志）
	r.GET("/resetAvailable", func(ctx *gin.Context) {
		mu.Lock()
		defer mu.Unlock()
		log.Printf("🔄 重置新数据标记，原状态：%v", isAvailable)
		isAvailable = false
		ctx.JSON(http.StatusOK, gin.H{"message": "标记已重置"})
	})

	// 4. 新闻接口（增加返回日志）
	r.GET("/news", func(ctx *gin.Context) {
		mu.Lock()
		defer mu.Unlock()
		log.Printf("📤 前端请求/news接口，返回数据条数：%d", len(parsedData))
		jsonData, err := json.Marshal(parsedData)
		if err != nil {
			log.Printf("❌ /news接口序列化失败：%v", err)
			ctx.JSON(500, gin.H{"error": "数据序列化失败"})
			return
		}
		ctx.Data(http.StatusOK, "application/json; charset=utf-8", jsonData)
	})

	// 5. 实体接口（增加返回日志）
	r.GET("/entities", func(ctx *gin.Context) {
		mu.Lock()
		defer mu.Unlock()
		log.Printf("📤 前端请求/entities接口，返回数据条数：%d", len(parsedData))
		jsonData, err := json.Marshal(parsedData)
		if err != nil {
			log.Printf("❌ /entities接口序列化失败：%v", err)
			ctx.JSON(500, gin.H{"error": "数据序列化失败"})
			return
		}
		ctx.Data(http.StatusOK, "application/json; charset=utf-8", jsonData)
	})

	// 6. 设置高亮ID（由外部系统调用）
	r.GET("/highlight/:news_id", func(c *gin.Context) {
    idStr := c.Param("news_id")
    id, err := strconv.Atoi(idStr)
    if err != nil {
        log.Printf("❌ /highlight 参数不是有效整数：%s", idStr)
        c.JSON(400, gin.H{"error": "news_id 必须是整数"})
        return
    }

    highlightMu.Lock()
    highlightedNewsId = id
    highlightMu.Unlock()

    log.Printf("✅ 收到高亮请求，news_id=%d", id)
    c.JSON(200, gin.H{"message": "高亮ID已设置", "news_id": id})
	})

// 7. 前端轮询获取当前高亮ID
r.GET("/getHighlightedNewsId", func(c *gin.Context) {
    highlightMu.Lock()
    currentId := highlightedNewsId
	highlightedNewsId = 0
    highlightMu.Unlock()

    c.JSON(200, gin.H{"news_id": currentId})
	})

	// 静态资源托管
	r.GET("/", func(c *gin.Context) {
		log.Println("找到目标")
		c.File("./dist/index.html")
	})
	r.Static("/static", "./dist")

	log.Println("🚀 服务启动成功，监听端口 8081 Updated")
	r.Run(":8081")
}