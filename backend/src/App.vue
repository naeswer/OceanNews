<script setup>
import TimeLineChart from './components/TimeLineChart.vue' 
import Earth from './components/Earth.vue'
import NewsShow from './components/NewsShow.vue'
import { useStore } from '@/store/Store' 
import { onMounted, onUnmounted } from 'vue'
import axios from 'axios'

const Store = useStore()
let pollInterval = null // 存储轮询定时器

// 数据同步逻辑：获取数据后重置后端标记
const fetchDataAndReset = async () => {
  try {
    Store.clearAllData() // ⬅️ 清空前次数据
    await Store.fetchOut() // 调用Store获取/news和/entities（均为真实数据）
    await axios.get('/resetAvailable')
    console.log('真实数据同步成功，后端标记已重置')
  } catch (err) {
    console.error('数据同步失败：', err)
  }
}
let highlightPollInterval = null // 新增：高亮轮询定时器
// 轮询检查新数据（2秒间隔）
onMounted(() => {
  pollInterval = setInterval(async () => {
    try {
      const res = await axios.get('/checkNewQuestion')
      const { available } = res.data
      if (available) {
        console.log('检测到新数据，开始同步')
        await fetchDataAndReset()
      }
    } catch (err) {
      console.error('轮询失败：', err)
    }
  }, 2000)

// 🔥 新增：高亮ID轮询（每1秒）
  highlightPollInterval = setInterval(async () => {
    try {
      const res = await axios.get('/getHighlightedNewsId')
      const { news_id } = res.data
      if (news_id && news_id !== 0) {
        console.log('检测到高亮请求，news_id:', news_id)
        
        // 在 entities 中查找匹配 ID 的实体
        const matched = Store.entities.find(e => e.ID === news_id)
        if (matched) {
          // 设置高亮（替换整个 highlighted 数组，只高亮这一个）
          Store.highlighted.push({ ID: news_id })
          
          // 可选：清空后端高亮标记（防止重复触发）
          // await axios.get('/clearHighlight') // 如果你实现了这个接口
        } else {
          console.warn('未找到 ID 为', news_id, '的实体')
        }
      }
    } catch (err) {
      console.error('高亮轮询失败：', err)
    }
  }, 1000)
})

// 卸载时清除轮询
onUnmounted(() => {
  if (pollInterval) clearInterval(pollInterval)
  if (highlightPollInterval) clearInterval(highlightPollInterval) // 👈 新增
  console.log('轮询已停止')
})
</script>

<template>
  <earth id="earth"></earth>
  <div id="app-main">
    <news-show id="news-show"></news-show>
    <time-line-chart 
      :entities="Store.entities" 
      id="time-chart"
    ></time-line-chart>
  </div>
</template>

<style scoped>
#app-main {
  position: relative;
  width: 100%;
  height: 100vh; /* 确保父容器占满屏幕高度，作为定位基准 */
  overflow: hidden;
}

#earth {
  position: fixed;
  top: 0;
  left: calc(20px + 300px); /* NewsShow的left + 宽度*/
  right: 0;
  bottom: 0;
  z-index: 1;
  width: calc(100% - (20px + 300px + 20px));
  height: 100%;
}

/* 🔥 核心修改1：外层容器样式穿透，确保z-index生效（替换 ::v-deep 为 :deep()） */
:deep(#news-show) {
  position: absolute !important; 
  left: 20px !important;
  top: 20px !important;
  z-index: 9999 !important; /* 层级高于折线图（99），确保组件本身置顶 */
  max-width: calc(100% - 40px) !important;
  /* 防止被其他元素覆盖的兜底样式 */
  pointer-events: auto !important;
  display: block !important;
}

/* 🔥 核心修改2：折线图层级大幅调低，避免穿透（替换 ::v-deep 为 :deep()） */
:deep(#time-chart) {
  position: absolute !important;
  left: 300px !important; /* 保留左边距（新闻列表宽度） */
  bottom: 0 !important; /* 底部贴紧屏幕底部 */
  top: auto !important; /* 取消固定top值 */
  height: 170px !important; /* 保持用户设置的高度 */
  width: calc(100% - 320px) !important; /* 宽度=屏幕宽-左边距300px-右边距20px */
  z-index: 99 !important; /* 层级远低于 NewsShow（9999） */
  border: 1px solid blue;
  margin-bottom: 0 !important; /* 取消底部间距 */
}
</style>