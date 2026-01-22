<template>
  <div class="news-container">
    <div class="news-header">选中新闻</div>
    
    <div class="news-list">
      <!-- 无数据提示 -->
      <div class="no-data" v-if="!hasData">
        暂无数据，请先获取新闻数据
      </div>
      
      <!-- 有数据但无高亮 -->
      <div class="no-data" v-else-if="hasData && highlightedFullData.length === 0">
        暂无高亮数据，请在地图上点击散点
      </div>
      
      <!-- 高亮新闻列表 -->
      <div class="entity-news-group" v-for="item in highlightedFullData" :key="item.ID">
        <div class="entity-id">数据ID：{{ item.ID || '未知ID' }}</div>
        <div class="news-item">
          <div class="news-title" @click="openNewsDetail(item)" style="cursor: pointer;">
            {{ item.标题 || '无标题' }}
          </div>
          <div class="news-divider"></div>
          <div class="news-brief">
            {{ (item.原文 || '无原文内容').slice(0, 20) }}{{ (item.原文 || '').length > 20 ? '...' : '' }}
          </div>
        </div>
      </div>
    </div>
    
    <!-- 弹窗：终极拖拽修复 -->
    <Teleport to="body">
      <div 
        class="news-dialog-overlay"
        v-if="showDialog"
        @click="closeNewsDetail"
      >
        <div 
          class="news-dialog" 
          ref="dialogRef"
          @mousedown.stop="handleDialogMouseDown"
          @click.stop
        >
          <div class="dialog-header">
            <div class="dialog-title">新闻完整数据</div>
            <div class="dialog-close" @click="closeNewsDetail">×</div>
          </div>
          <div class="dialog-content">
            <!-- 内容不变，省略 -->
            <!-- 基础信息块 -->
            <div class="detail-section">
              <h4 class="section-title">基础信息</h4>
              <div class="info-grid">
                <div class="info-item">
                  <span class="info-label">ID：</span>
                  <span class="info-value">{{ currentNews.ID || '无' }}</span>
                </div>
                <div class="info-item">
                  <span class="info-label">标题：</span>
                  <span class="info-value">{{ currentNews.标题 || '无' }}</span>
                </div>
                <div class="info-item">
                  <span class="info-label">来源：</span>
                  <span class="info-value">{{ formatEmptyValue(currentNews.来源) }}</span>
                </div>
                <div class="info-item">
                  <span class="info-label">发布时间：</span>
                  <span class="info-value">{{ formatEmptyValue(currentNews.发布时间) }}</span>
                </div>
                <div class="info-item">
                  <span class="info-label">事件时间：</span>
                  <span class="info-value">{{ formatEmptyValue(currentNews.时间) }}</span>
                </div>
                <div class="info-item">
                  <span class="info-label">事件类型：</span>
                  <span class="info-value">{{ formatEmptyValue(currentNews.事件类型) }}</span>
                </div>
              </div>
            </div>

            <!-- 核心内容块 -->
            <div class="detail-section">
              <h4 class="section-title">核心信息</h4>
              <div class="info-block">
                <span class="info-label">主体：</span>
                <span class="info-value">{{ formatEmptyValue(currentNews.主体) }}</span>
              </div>
              <div class="info-block">
                <span class="info-label">核心事件概述：</span>
                <span class="info-value">{{ formatEmptyValue(currentNews.核心事件概述) }}</span>
              </div>
              <div class="info-block">
                <span class="info-label">原文：</span>
                <div class="info-value long-content">{{ formatEmptyValue(currentNews.原文) }}</div>
              </div>
              <div class="info-block">
                <span class="info-label">原文链接：</span>
                <span class="info-value">
                  <a 
                    :href="currentNews.原文链接" 
                    target="_blank" 
                    class="link"
                    v-if="currentNews.原文链接"
                  >
                    {{ currentNews.原文链接 }}
                  </a>
                  <span v-else>无</span>
                </span>
              </div>
            </div>

            <!-- 指标信息块 -->
            <div class="detail-section">
              <h4 class="section-title">指标信息</h4>
              <div class="info-grid">
                <div class="info-item">
                  <span class="info-label">{{ currentNews.主要指标1的名字 || '主要指标1' }}：</span>
                  <span class="info-value">{{ formatEmptyValue(currentNews.主要指标1的值) }}</span>
                </div>
                <div class="info-item">
                  <span class="info-label">{{ currentNews.主要指标2的名字 || '主要指标2' }}：</span>
                  <span class="info-value">{{ formatEmptyValue(currentNews.主要指标2的值) }}</span>
                </div>
              </div>
            </div>

            <!-- 位置信息块 -->
            <div class="detail-section">
              <h4 class="section-title">位置信息</h4>
              <div class="info-grid">
                <div class="info-item">
                  <span class="info-label">海域：</span>
                  <span class="info-value">{{ formatEmptyValue(currentNews.海域) }}</span>
                </div>
                <div class="info-item">
                  <span class="info-label">纬度：</span>
                  <span class="info-value">{{ currentNews.纬度 || '无' }}</span>
                </div>
                <div class="info-item">
                  <span class="info-label">经度：</span>
                  <span class="info-value">{{ currentNews.经度 || '无' }}</span>
                </div>
              </div>
            </div>
          </div>
          <div class="dialog-footer">
            <button class="close-btn" @click="closeNewsDetail">关闭</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, nextTick, computed } from 'vue'
import { useStore } from '@/store/Store'

const store = useStore()
const showDialog = ref(false)
const currentNews = ref({})
const dialogRef = ref(null)
let dragStartPos = { x: 0, y: 0 }
let isDragging = false

// 计算是否有新闻数据
const hasData = computed(() => {
  return store.entities && Array.isArray(store.entities) && store.entities.length > 0
})

// 匹配高亮数据对应的完整新闻信息
const highlightedFullData = computed(() => {
  if (!hasData.value || !store.highlighted || !Array.isArray(store.highlighted)) {
    return []
  }

  const uniqueHighlightedIds = [...new Set(
    store.highlighted
      .map(item => item.ID)
      .filter(Boolean)
      .map(id => String(id))
  )]

  return uniqueHighlightedIds.map(id => {
    const fullData = store.entities.find(item => String(item.ID) === id)
    return fullData || {
      ID: id,
      标题: `ID=${id} 数据未找到`,
      原文: `未在数据库中找到ID=${id} 的完整新闻数据`,
      来源: '系统提示',
      发布时间: new Date().toLocaleString()
    }
  }).filter(Boolean)
})

// 格式化空值
const formatEmptyValue = (value) => {
  if (!value || value === '暂未明确' || value === 'null' || value === 'undefined' || value === '') {
    return '无'
  }
  return value
}

// 强制提升弹窗层级
const forceZIndexToTop = () => {
  // 移除之前可能存在的样式
  const existingStyle = document.getElementById('news-dialog-force-zindex');
  if (existingStyle) {
    existingStyle.remove();
  }

  const style = document.createElement('style');
  style.id = 'news-dialog-force-zindex';
  style.innerHTML = `
    .news-dialog-overlay {
      position: fixed !important;
      top: 0 !important;
      left: 0 !important;
      width: 100vw !important;
      height: 100vh !important;
      background-color: rgba(0, 0, 0, 0.5) !important;
      z-index: 2147483646 !important;
      display: flex !important;
      justify-content: center !important;
      align-items: center !important;
    }
    .news-dialog {
      z-index: 2147483647 !important;
      position: relative !important;
    }
  `;
  document.head.appendChild(style);
}

// 打开弹窗
const openNewsDetail = (news) => {
  currentNews.value = { ...news }
  showDialog.value = true

  nextTick(() => {
    forceZIndexToTop(); // 强制提升层级
    
    const dialogEl = dialogRef.value
    if (!dialogEl) return

    console.log('弹窗已打开，DOM元素:', dialogEl);
    console.log('弹窗样式:', window.getComputedStyle(dialogEl));
  })
}

// 关闭弹窗
const closeNewsDetail = () => {
  showDialog.value = false
  currentNews.value = {}
  isDragging = false
  
  // 移除强制样式
  const style = document.getElementById('news-dialog-force-zindex');
  if (style) {
    style.remove();
  }
}

// 🔥 关键修复：单独处理弹窗的mousedown事件，仅头部触发拖拽
const handleDialogMouseDown = (e) => {
  const dialogEl = dialogRef.value
  if (!dialogEl || !showDialog.value) return

  // 仅头部区域（dialog-header）触发拖拽
  const isHeader = e.target.closest('.dialog-header')
  if (!isHeader) return

  // 阻止事件冒泡，避免被3D地球/时间线组件拦截
  e.stopPropagation()
  e.preventDefault()

  // 计算鼠标相对于弹窗的偏移量（不使用Proxy，直接计算）
  const dialogRect = dialogEl.getBoundingClientRect()
  dragStartPos = {
    x: e.clientX - dialogRect.left,
    y: e.clientY - dialogRect.top
  }

  isDragging = true
  document.body.style.userSelect = 'none'
  console.log('拖拽开始：', dragStartPos)
}

// 🔥 拖动中：直接操作DOM，强制更新位置
const handleMouseMove = (e) => {
  if (!isDragging || !dialogRef.value) return

  // 阻止事件冒泡，避免干扰其他组件
  e.stopPropagation()

  const dialogEl = dialogRef.value
  const newLeft = e.clientX - dragStartPos.x
  const newTop = e.clientY - dragStartPos.y

  // 强制更新样式，确保视觉上移动
  dialogEl.style.left = `${newLeft}px`
  dialogEl.style.top = `${newTop}px`
  console.log('拖拽中：', { newLeft, newTop })
}

// 结束拖拽
const handleMouseUp = () => {
  if (!isDragging) return

  isDragging = false
  document.body.style.userSelect = 'auto'
  console.log('拖拽结束')
}

// 🔥 绑定全局事件（直接绑定到document，优先级更高）
onMounted(() => {
  console.log('绑定拖拽事件：mousemove + mouseup')
  document.addEventListener('mousemove', handleMouseMove)
  document.addEventListener('mouseup', handleMouseUp)
})

// 卸载事件
onUnmounted(() => {
  document.removeEventListener('mousemove', handleMouseMove)
  document.removeEventListener('mouseup', handleMouseUp)
  
  // 清理可能残留的样式
  const style = document.getElementById('news-dialog-force-zindex');
  if (style) {
    style.remove();
  }
})
</script>

<style scoped>
/* 新闻列表容器 */
.news-container {
  width: 260px;
  height: 700px;
  background-color: #0F172A !important;
  border: 1px solid #1E293B !important;
  border-radius: 8px;
  padding: 16px;
  box-sizing: border-box;
  overflow: visible !important;
  position: relative !important;
  z-index: 9999 !important;
  pointer-events: auto !important;
  display: block !important;
  float: left !important;
}

/* 列表头部标题 */
.news-header {
  font-size: 14px;
  font-weight: 600;
  color: #FFFFFF;
  padding-bottom: 12px;
  border-bottom: 1px solid #1E293B;
  margin-bottom: 16px;
  position: relative;
  z-index: 10;
}

/* 新闻列表滚动区域 */
.news-list {
  height: calc(100% - 44px);
  overflow-y: auto;
  scrollbar-width: thin;
  position: relative;
  z-index: 10;
  background-color: #0F172A !important;
}

/* 滚动条样式优化 */
.news-list::-webkit-scrollbar {
  width: 4px;
}
.news-list::-webkit-scrollbar-thumb {
  background-color: #1E293B;
  border-radius: 2px;
}

/* 单条新闻分组容器 */
.entity-news-group {
  background-color: #1E293B;
  border: 1px solid #334155;
  border-radius: 6px;
  padding: 12px;
  margin-bottom: 16px;
  transition: border-color 0.3s ease;
  position: relative;
  z-index: 10;
}

/* 新闻分组hover效果 */
.entity-news-group:hover {
  border-color: #409EFF;
}

/* 新闻ID显示 */
.entity-id {
  font-size: 12px;
  color: #94A3B8;
  margin-bottom: 8px;
}

/* 新闻项内容 */
.news-item {
  margin-bottom: 8px;
}

/* 新闻标题（可点击） */
.news-title {
  font-size: 14px;
  color: #FFFFFF;
  margin-bottom: 8px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: color 0.2s ease, text-decoration 0.2s ease;
}

/* 标题hover反馈 */
.news-title:hover {
  color: #409EFF;
  text-decoration: underline;
}

/* 标题与摘要分隔线 */
.news-divider {
  width: 100%;
  height: 1px;
  background-color: #334155;
  margin: 8px 0;
}

/* 新闻摘要（两行显示+省略） */
.news-brief {
  font-size: 12px;
  color: #CBD5E1;
  line-height: 1.4;
  display: -webkit-box;
  display: -moz-box;
  display: box;
  line-clamp: 2;
  -webkit-line-clamp: 2;
  -moz-line-clamp: 2;
  -webkit-box-orient: vertical;
  -moz-box-orient: vertical;
  box-orient: vertical;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: normal;
}

/* 无数据提示 */
.no-data {
  font-size: 12px;
  color: #94A3B8;
  text-align: center;
  padding: 20px 0;
  position: relative;
  z-index: 10;
  background-color: #0F172A;
}

/* 弹窗遮罩层 */
.news-dialog-overlay {
  position: fixed;
  top: 0;
  left: 0;
  width: 100vw;
  height: 100vh;
  background-color: rgba(0, 0, 0, 0.5);
  z-index: 2147483646;
  display: flex;
  justify-content: center;
  align-items: center;
}

/* 🔥 弹窗样式：强制定位生效，解决视觉不移动问题 */
.news-dialog {
  /* 确保宽度高度计算正确，不影响定位 */
  box-sizing: border-box;
  width: 700px;
  max-width: calc(100% - 40px);
  height: 600px;
  max-height: calc(100% - 40px);
  /* 层级绝对置顶，不被遮挡 */
  z-index: 2147483647;
  /* 背景和边框确保可见 */
  background-color: #0F172A;
  border: 2px solid #409EFF;
  border-radius: 8px;
  box-shadow: 0 0 60px rgba(64, 158, 255, 0.8);
  /* 布局和交互确保正常 */
  display: flex;
  flex-direction: column;
  overflow: hidden;
  pointer-events: auto;
  /* 清除默认边距和内边距 */
  margin: 0;
  padding: 0;
  position: relative;
}

/* 弹窗头部：拖拽触发区 */
.dialog-header {
  height: 36px;
  line-height: 36px;
  background-color: #1E293B;
  padding: 0 24px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  cursor: move;
  user-select: none;
  z-index: 100;
}

/* 弹窗标题 */
.dialog-title {
  font-size: 14px;
  font-weight: 600;
  color: #FFFFFF;
}

/* 弹窗关闭按钮 */
.dialog-close {
  font-size: 18px;
  color: #94A3B8;
  cursor: pointer;
  transition: color 0.3s ease;
  width: 20px;
  height: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.dialog-close:hover {
  color: #FFFFFF;
}

/* 弹窗内容区域 */
.dialog-content {
  padding: 20px;
  color: #FFFFFF;
  line-height: 1.8;
  overflow-y: auto;
  flex: 1;
  cursor: default;
}

/* 弹窗内容滚动条优化 */
.dialog-content::-webkit-scrollbar {
  width: 6px;
}
.dialog-content::-webkit-scrollbar-thumb {
  background-color: #1E293B;
  border-radius: 3px;
}

/* 详情字段分组 */
.detail-section {
  margin-bottom: 24px;
  padding-bottom: 16px;
  border-bottom: 1px solid #1E293B;
}
.detail-section:last-child {
  border-bottom: none;
  margin-bottom: 0;
  padding-bottom: 0;
}

/* 分组标题 */
.section-title {
  font-size: 16px;
  color: #409EFF;
  margin-bottom: 16px;
  display: flex;
  align-items: center;
}
.section-title::before {
  content: '';
  width: 4px;
  height: 16px;
  background-color: #409EFF;
  border-radius: 2px;
  margin-right: 8px;
}

/* 多列字段网格布局 */
.info-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
  margin-bottom: 8px;
}

/* 单列长字段布局 */
.info-block {
  margin-bottom: 12px;
}

/* 字段标签 */
.info-label {
  font-size: 13px;
  color: #94A3B8;
  display: inline-block;
  min-width: 100px;
  vertical-align: top;
}

/* 字段值 */
.info-value {
  font-size: 13px;
  color: #CBD5E1;
}

/* 长文本内容（如原文）滚动样式 */
.long-content {
  display: block;
  max-height: 150px;
  overflow-y: auto;
  padding: 8px;
  background-color: #1E293B;
  border-radius: 4px;
  white-space: pre-wrap;
  word-break: break-all;
}
.long-content::-webkit-scrollbar {
  width: 4px;
}
.long-content::-webkit-scrollbar-thumb {
  background-color: #409EFF;
  border-radius: 2px;
}

/* 链接样式 */
.link {
  color: #409EFF;
  text-decoration: underline;
  word-break: break-all;
  display: inline-block;
  max-width: 450px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  transition: color 0.3s ease;
}
.link:hover {
  color: #66b1ff;
}

/* 弹窗底部按钮区域 */
.dialog-footer {
  padding: 16px 24px;
  border-top: 1px solid #1E293B;
  display: flex;
  justify-content: flex-end;
}

/* 关闭按钮 */
.close-btn {
  padding: 6px 16px;
  background-color: #409EFF;
  color: #FFFFFF;
  border: none;
  border-radius: 4px;
  font-size: 13px;
  cursor: pointer;
  transition: background-color 0.3s ease;
}
.close-btn:hover {
  background-color: #3086e0;
}

/* 响应式适配（小窗口） */
@media (max-width: 768px) {
  .news-dialog {
    width: calc(100% - 40px);
    height: calc(100% - 40px);
  }
  .info-grid {
    grid-template-columns: 1fr;
  }
  .news-container {
    width: calc(100% - 40px);
    height: auto;
    max-height: 500px;
    margin-bottom: 20px;
  }
}
</style>