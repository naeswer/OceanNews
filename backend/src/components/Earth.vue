<template>
  <div id="earth">
    <div id="earth-flyline-container" class="earth-container"></div>
  </div>
</template>

<script setup>
import { onMounted, watch, ref, nextTick, onUnmounted, onActivated, onDeactivated } from 'vue'
import { useStore } from '@/store/Store'
import earthFlyLine from "earth-flyline";
import worldJson from '@/map/world.json'

const store = useStore()
let chartInstance = null
const containerId = 'earth-flyline-container'
let isAutoRotating = ref(true)
let isInitialized = ref(false)
let initTimer = null
let resizeObserver = null

// 用于记录上次的 selected 数据，避免不必要的更新
let lastSelected = []
let lastHighlighted = []

// 散点配置
const SCATTER_DEFAULT_COLOR = "#409EFF"
const SCATTER_HIGHLIGHT_COLOR = "#FFFF00"
const RIPPLE_DURATION = 2000
const officialPointData = ref([])

// 日志工具
const logDebug = (type, message) => {
  const time = new Date().toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' })
  console.log(`%c[${time}][${type}]`, 'color:#409EFF;font-weight:bold', message)
}

// 比较两个数组是否相等（基于ID）
const isArrayEqual = (arr1, arr2) => {
  if (arr1.length !== arr2.length) return false
  return arr1.every((item, index) => item.ID === arr2[index]?.ID)
}

// 比较高亮数组是否相等
const isHighlightedEqual = (arr1, arr2) => {
  if (arr1.length !== arr2.length) return false
  const ids1 = arr1.map(item => item.ID).sort()
  const ids2 = arr2.map(item => item.ID).sort()
  return ids1.every((id, index) => id === ids2[index])
}

// 智能更新散点数据（避免完全重建）
const updateScatterPointsIntelligently = () => {
  const selected = store.selected || []
  if (!chartInstance) return

  try {
    // 获取当前已有的散点数据
    const currentPoints = chartInstance.getData('point') || []
    
    // 创建新的散点数据映射
    const newPointsMap = new Map()
    const validNewPoints = selected.map((entity, index) => {
      const lng = Number(entity.经度 || 0)
      const lat = Number(entity.纬度 || 0)
      const id = entity.ID || `point-${index}`
      
      // 检查坐标有效性
      if (isNaN(lng) || isNaN(lat) || Math.abs(lng) > 180 || Math.abs(lat) > 90) {
        logDebug('WARN', `实体 ${id} 坐标无效: 经度=${lng}, 纬度=${lat}`)
        return null
      }

      const highlighted = store.highlighted || []
      const isHighlighted = highlighted.some(item => item.ID === id)
      
      const point = {
        id,
        lon: lng,
        lat: lat,
        style: {
          color: isHighlighted ? SCATTER_HIGHLIGHT_COLOR : SCATTER_DEFAULT_COLOR,
          size: 6,
          duration: RIPPLE_DURATION,
          repeat: Infinity,
          opacity: 1
        },
        userData: { id }
      }
      
      newPointsMap.set(id, point)
      return point
    }).filter(Boolean)

    // 分析差异
    const currentIds = new Set(currentPoints.map(p => p.id))
    const newIds = new Set(validNewPoints.map(p => p.id))
    
    // 找出需要删除的点
    const toRemove = currentPoints.filter(p => !newIds.has(p.id))
    
    // 找出需要添加的点
    const toAdd = validNewPoints.filter(p => !currentIds.has(p.id))
    
    // 找出需要更新的点
    const toUpdate = validNewPoints.filter(p => {
      if (!currentIds.has(p.id)) return false
      const currentPoint = currentPoints.find(cp => cp.id === p.id)
      return currentPoint && (
        currentPoint.lon !== p.lon || 
        currentPoint.lat !== p.lat ||
        currentPoint.style.color !== p.style.color
      )
    })

    // 执行批量操作
    if (toRemove.length > 0) {
      toRemove.forEach(point => {
        chartInstance.remove('point', point.id)
      })
      logDebug('INFO', `移除 ${toRemove.length} 个散点`)
    }

    if (toAdd.length > 0) {
      chartInstance.addData('point', toAdd)
      logDebug('INFO', `添加 ${toAdd.length} 个散点`)
    }

    if (toUpdate.length > 0) {
      // 对于需要更新的点，先移除再添加（因为库可能不支持直接update）
      toUpdate.forEach(point => {
        chartInstance.remove('point', point.id)
      })
      chartInstance.addData('point', toUpdate)
      logDebug('INFO', `更新 ${toUpdate.length} 个散点`)
    }

    officialPointData.value = validNewPoints
    
  } catch (error) {
    logDebug('ERROR', '智能更新散点失败: ' + error.message)
    // 回退到完整重建
    rebuildAllScatterPoints()
  }
}

// 完整重建所有散点（备用方案）
const rebuildAllScatterPoints = () => {
  const selected = store.selected || []
  
  const pointData = selected.map((entity, index) => {
    const lng = Number(entity.经度 || 0)
    const lat = Number(entity.纬度 || 0)
    const id = entity.ID || `point-${index}`
    
    if (isNaN(lng) || isNaN(lat) || Math.abs(lng) > 180 || Math.abs(lat) > 90) {
      logDebug('WARN', `实体 ${id} 坐标无效: 经度=${lng}, 纬度=${lat}`)
      return null
    }

    const highlighted = store.highlighted || []
    const isHighlighted = highlighted.some(item => item.ID === id)
    return {
      id,
      lon: lng,
      lat: lat,
      style: {
        color: isHighlighted ? SCATTER_HIGHLIGHT_COLOR : SCATTER_DEFAULT_COLOR,
        size: 6,
        duration: RIPPLE_DURATION,
        repeat: Infinity,
        opacity: 1
      },
      userData: { id }
    }
  }).filter(Boolean)

  // 清空并重新添加
  chartInstance.remove('point', 'removeAll')
  if (pointData.length > 0) {
    chartInstance.addData('point', pointData)
  }
  
  officialPointData.value = pointData
  logDebug('INFO', `重建所有散点: ${pointData.length} 个`)
}

// 切换自动旋转状态
const toggleAutoRotate = () => {
  isAutoRotating.value = !isAutoRotating.value
  if (chartInstance) {
    chartInstance.setOption({
      autoRotate: isAutoRotating.value
    })
  }
  logDebug('INFO', `自动旋转已${isAutoRotating.value ? '开启' : '关闭'}`)
}

// 检查容器是否准备好
const isContainerReady = () => {
  const dom = document.getElementById(containerId)
  if (!dom) return false
  
  const rect = dom.getBoundingClientRect()
  return rect.width > 0 && rect.height > 0
}

// 初始化地球
const initEarth = async () => {
  if (isInitialized.value) {
    logDebug('WARN', '地球已初始化，跳过重复初始化')
    updateScatterPointsIntelligently()
    return
  }

  try {
    if (!isContainerReady()) {
      logDebug('WARN', '容器未准备好，等待...')
      if (initTimer) clearTimeout(initTimer)
      initTimer = setTimeout(() => initEarth(), 100)
      return
    }

    const dom = document.getElementById(containerId)
    if (!dom) {
      logDebug('WARN', 'DOM element not found.')
      return
    }

    if (chartInstance) {
      try {
        chartInstance.dispose?.()
      } catch (e) {
        logDebug('WARN', '销毁实例时出错: ' + e.message)
      }
      chartInstance = null
    }

    try {
      earthFlyLine.registerMap("world", worldJson)
    } catch (e) {
      logDebug('WARN', '注册地图失败: ' + e.message)
    }

    const earthOptions = {
      dom,
      map: "world",
      mode: '3d',
      autoRotate: isAutoRotating.value,
      rotateSpeed: 0.01,
      enableZoom: true,
      enableDrag: true,
      config: {
        R: 180,
        bgStyle: { color: "#040D21", opacity: 1 },
        mapStyle: { areaColor: "#013e87", lineColor: "#516aaf" },
        scatterStyle: {
          color: SCATTER_DEFAULT_COLOR,
          size: 6,
          duration: RIPPLE_DURATION,
          repeat: Infinity,
          opacity: 1
        },
        earth: {
          color: "#13162c",
          material: "MeshPhongMaterial"
        }
      }
    }

    chartInstance = earthFlyLine.init(earthOptions)
    if (!chartInstance) {
      logDebug('ERROR', 'Failed to initialize Earth Flyline instance.')
      return
    }

    isInitialized.value = true
    logDebug('INFO', 'Earth initialized successfully.')

    // 绑定地球点击事件
    chartInstance.on('click', (event, params) => {
      if (!params || !params.userData) {
        toggleAutoRotate()
      }
      
      if (params?.userData?.id) {
        const pointId = params.userData.id
        const highlighted = store.highlighted || []
        const isHighlighted = highlighted.some(item => item.ID === pointId)

        store.highlighted = isHighlighted
          ? highlighted.filter(item => item.ID !== pointId)
          : [...highlighted, { ID: pointId }]

        // 只更新受影响的散点样式
        updateSinglePointStyle(pointId, !isHighlighted)
      }
    })

    // 加载初始散点
    updateScatterPointsIntelligently()

  } catch (e) {
    logDebug('ERROR', '初始化异常：' + e.message)
  }
}

// 更新单个散点样式（避免整体重建）
const updateSinglePointStyle = (pointId, isHighlighted) => {
  if (!chartInstance) return
  
  try {
    const points = chartInstance.getData('point') || []
    const pointIndex = points.findIndex(p => p.id === pointId)
    
    if (pointIndex !== -1) {
      // 移除旧点并添加新点（保持位置不变）
      const oldPoint = points[pointIndex]
      const newPoint = {
        ...oldPoint,
        style: {
          ...oldPoint.style,
          color: isHighlighted ? SCATTER_HIGHLIGHT_COLOR : SCATTER_DEFAULT_COLOR
        }
      }
      
      chartInstance.remove('point', pointId)
      chartInstance.addData('point', [newPoint])
      
      // 更新本地缓存
      const updatedPoints = officialPointData.value.map(p => 
        p.id === pointId ? newPoint : p
      )
      officialPointData.value = updatedPoints
      
      logDebug('INFO', `更新散点样式: ${pointId} -> ${isHighlighted ? '高亮' : '默认'}`)
    }
  } catch (error) {
    logDebug('ERROR', '更新单个散点样式失败: ' + error.message)
  }
}

// 设置 ResizeObserver
const setupResizeObserver = () => {
  const container = document.getElementById(containerId)
  if (!container) return

  if (typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver((entries) => {
      for (let entry of entries) {
        const { width, height } = entry.contentRect
        if (width > 0 && height > 0) {
          logDebug('DEBUG', `容器尺寸变化: ${width} x ${height}`)
          if (!chartInstance && isInitialized.value) {
            isInitialized.value = false
            initEarth()
          }
        }
      }
    })
    resizeObserver.observe(container)
  }
}

// 监听 store 变化 - 使用节流优化性能，并添加数据变化判断
let updateTimer = null
watch(
  [() => store.selected, () => store.highlighted],
  ([newSelected, newHighlighted], [oldSelected, oldHighlighted]) => {
    // 检查 selected 是否真正发生变化
    const isSameSelected = isArrayEqual(newSelected || [], lastSelected)
    
    // 检查 highlighted 是否真正发生变化
    const isSameHighlighted = isHighlightedEqual(newHighlighted || [], lastHighlighted)
    
    // 如果都没有变化，则不执行更新
    if (isSameSelected && isSameHighlighted) {
      return
    }
    
    // 更新记录的值
    lastSelected = [...(newSelected || [])]
    lastHighlighted = [...(newHighlighted || [])]
    
    // 节流处理：延迟执行，避免频繁更新
    if (updateTimer) clearTimeout(updateTimer)
    updateTimer = setTimeout(() => {
      nextTick(() => {
        if (chartInstance) {
          updateScatterPointsIntelligently()
        } else if (isInitialized.value) {
          isInitialized.value = false
          initEarth()
        }
      })
    }, 50) // 50ms 节流
  },
  { immediate: true, deep: true }
)

// 生命周期
onMounted(() => {
  logDebug('INFO', 'Earth component mounted')
  nextTick(() => {
    setTimeout(() => {
      initEarth()
      setupResizeObserver()
    }, 100)
  })
})

onUnmounted(() => {
  logDebug('INFO', 'Earth component unmounted')
  if (updateTimer) clearTimeout(updateTimer)
  if (initTimer) clearTimeout(initTimer)
  if (resizeObserver) resizeObserver.disconnect()
  if (chartInstance) {
    try {
      chartInstance.dispose?.()
    } catch (e) {
      logDebug('WARN', '销毁实例时出错: ' + e.message)
    }
    chartInstance = null
  }
  isInitialized.value = false
  
  // 清理记录的值
  lastSelected = []
  lastHighlighted = []
})

onActivated(() => {
  logDebug('INFO', 'Earth component activated')
  if (!chartInstance && isInitialized.value) {
    isInitialized.value = false
    nextTick(() => {
      setTimeout(() => initEarth(), 100)
    })
  } else if (chartInstance) {
    updateScatterPointsIntelligently()
  }
})

onDeactivated(() => {
  logDebug('INFO', 'Earth component deactivated')
})
</script>

<style scoped>
#earth {
  width: 100%;
  height: 100%;
  overflow: hidden;
}

.earth-container {
  width: 100%;
  height: 100%;
  background-color: #040D21;
  min-height: 200px;
}

:deep(.earth-container) {
  display: block !important;
}
</style>

<style>
html, body {
  margin: 0;
  padding: 0;
  width: 100%;
  height: 100%;
}

* {
  box-sizing: border-box;
}

#earth-flyline-container {
  width: 100% !important;
  height: 100% !important;
  display: block !important;
}
</style>