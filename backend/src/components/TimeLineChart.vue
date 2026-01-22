<template>
  <div class="timeline-chart-wrapper">
    <div class="chart-controls">
      <select 
        v-model="selectedEventType" 
        class="event-type-select"
        :disabled="!isEntitiesValid || isAutoMoving"
      >
        <option value="all">全部事件类型</option>
        <option 
          v-for="type in rawEventTypeOptions" 
          :key="type" 
          :value="type"
        >
          {{ type }}
        </option>
      </select>
      <select 
        v-model="selectedYAxis" 
        class="y-axis-select"
        :disabled="!isEntitiesValid || isAutoMoving"
      >
        <option v-for="option in yAxisOptions" :key="option.value" :value="option.value">
          {{ option.label }}
        </option>
      </select>
      <div class="play-controls" v-if="isEntitiesValid">
        <button 
          class="auto-play-btn"
          @click="toggleAutoPlay"
          :disabled="!isProcessedDataValid"
        >
          {{ isAutoMoving ? '停止' : '自动播放' }}
        </button>
        <select 
          v-model="selectedPlaySpeed" 
          class="speed-select"
          :disabled="isAutoMoving || !isProcessedDataValid"
        >
          <option value="slow">慢速</option>
          <option value="normal" selected>匀速</option>
          <option value="fast">快速</option>
        </select>
      </div>
    </div>
    <div id="timeline-chart" class="chart-container" style="overflow: hidden;"></div>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref, watch, nextTick, computed, onUpdated } from 'vue'
import * as d3 from 'd3'
import { useStore } from '@/store/Store'

const store = useStore()
const props = defineProps({
  entities: {
    type: Array,
    default: () => []
  }
})

// 状态管理
const selectedEventType = ref('all')
const selectedYAxis = ref('纬度')
const rawEventTypeOptions = ref([])
const eventTypeCount = ref({})
const yAxisOptions = ref([])
const processedData = ref([])
const typeColorMap = ref({})
const yearMonthToEntityIds = ref({})

// D3相关实例
let svg = null
let xScale = null
let yScale = null
let xAxis = null
let yAxis = null
let lineGenerator = null
let chartContainer = null
let containerWidth = 0
let containerHeight = 0
// 核心修改：缩小边距，适配100px高度
let margin = { top: 10, right: 20, bottom: 30, left: 30 }
let dataPoints = null // 存储数据点DOM引用，用于控制可见性

// 竖线配置
const verticalLines = ref({
  left: { x: 0, element: null, interactiveRect: null },
  right: { x: 0, element: null, interactiveRect: null },
  dragging: null,
  rangeRect: null
})
const savedLinePositions = ref({
  leftX: 0,
  rightX: 0,
  hasSaved: false // 初始无保存位置，强制竖线在两端
})
const RANGE_MIN_WIDTH = 50
const INTERACTIVE_RECT_WIDTH = 12
const RANGE_FILL_COLOR = '#fff'
const RANGE_FILL_OPACITY = 0.15

// 自动播放相关状态
const isAutoMoving = ref(false)
const selectedPlaySpeed = ref('normal')
let autoMoveTimer = null
let updateTimer = null // 新增：用于定时更新数据的计时器
let currentMoveSpacing = RANGE_MIN_WIDTH

// X轴刻度限制
const MAX_X_AXIS_TICKS = 20 // 最大显示20个刻度

// 数据有效性校验
const isEntitiesValid = computed(() => {
  const valid = Array.isArray(props.entities) && props.entities.length > 0
  console.log(`[${getCurrentTime()}] 📊 isEntitiesValid计算：`, { valid, entitiesLength: props.entities.length })
  return valid
})
const isProcessedDataValid = computed(() => {
  const valid = Array.isArray(processedData.value) && processedData.value.length > 0
  console.log(`[${getCurrentTime()}] 📊 isProcessedDataValid计算：`, { valid, processedDataLength: processedData.value.length })
  return valid
})

// 工具函数：获取当前时间（日志用）
const getCurrentTime = () => {
  return new Date().toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

// 播放速度配置
const speedConfig = computed(() => {
  switch (selectedPlaySpeed.value) {
    case 'slow':
      return { frameRate: 50, step: 1, updateInterval: 500 } // 500ms更新一次
    case 'fast':
      return { frameRate: 20, step: 3, updateInterval: 500 } // 500ms更新一次
    default:
      return { frameRate: 30, step: 2, updateInterval: 500 } // 500ms更新一次
  }
})

// 提取所有事件类型
const extractAllEventTypes = (entities) => {
  console.log(`[${getCurrentTime()}] 🔧 extractAllEventTypes：接收entities长度`, entities.length)
  if (!Array.isArray(entities)) return
  const countMap = {}
  entities.forEach(item => {
    const type = (item['事件类型'] || '').trim()
    if (type) {
      countMap[type] = (countMap[type] || 0) + 1
    }
  })
  const types = Object.keys(countMap).sort()
  rawEventTypeOptions.value = types
  eventTypeCount.value = countMap
  generateTypeColorMap(types)
  console.log(`[${getCurrentTime()}] 🔧 extractAllEventTypes：提取事件类型`, types)
}

// 生成类型颜色映射
const generateTypeColorMap = (types) => {
  console.log(`[${getCurrentTime()}] 🔧 generateTypeColorMap：事件类型长度`, types.length)
  if (!Array.isArray(types) || types.length === 0) {
    typeColorMap.value = {}
    return
  }
  const colorScale = d3.scaleOrdinal()
    .domain(types)
    .range(d3.schemeCategory10)
  const colorMap = {}
  types.forEach(type => {
    colorMap[type] = colorScale(type)
  })
  typeColorMap.value = colorMap
}

// 生成Y轴选项
const generateYAxisOptions = () => {
  console.log(`[${getCurrentTime()}] 🔧 generateYAxisOptions：selectedEventType`, selectedEventType.value)
  if (!isEntitiesValid.value) {
    yAxisOptions.value = [
      { label: '纬度', value: '纬度' },
      { label: '经度', value: '经度' },
      { label: '主要指标1', value: '主要指标1的值' },
      { label: '主要指标2', value: '主要指标2的值' }
    ]
    console.log(`[${getCurrentTime()}] 🔧 generateYAxisOptions：无数据时默认选项`, yAxisOptions.value)
    return
  }

  if (selectedEventType.value !== 'all') {
    const targetType = selectedEventType.value.trim()
    const targetTypeData = props.entities.find(item => (item['事件类型'] || '').trim() === targetType)
    const indicator1Name = targetTypeData?.['主要指标1的名字'] || '主要指标1'
    const indicator2Name = targetTypeData?.['主要指标2的名字'] || '主要指标2'
    yAxisOptions.value = [
      { label: '纬度', value: '纬度' },
      { label: '经度', value: '经度' },
      { label: indicator1Name, value: '主要指标1的值' },
      { label: indicator2Name, value: '主要指标2的值' }
    ]
  } else {
    yAxisOptions.value = [
      { label: '纬度', value: '纬度' },
      { label: '经度', value: '经度' },
      { label: '事件数量', value: 'eventCount' },
      { label: '暂无', value: 'none' }
    ]
  }
  const isValid = yAxisOptions.value.some(option => option.value === selectedYAxis.value)
  if (!isValid) {
    selectedYAxis.value = yAxisOptions.value[0].value
    console.log(`[${getCurrentTime()}] 🔧 generateYAxisOptions：Y轴选项无效，重置为`, selectedYAxis.value)
  }
  console.log(`[${getCurrentTime()}] 🔧 generateYAxisOptions：最终Y轴选项`, yAxisOptions.value)
}

// 格式化时间
const formatTime = (timeStr) => {
  if (!timeStr || typeof timeStr !== 'string') {
    console.log(`[${getCurrentTime()}] ⏰ formatTime：无效时间字符串`, timeStr)
    return '2020-01'
  }
  const ymdMatch = timeStr.match(/(\d{4})[-年](\d{1,2})/)
  if (ymdMatch) {
    const result = `${ymdMatch[1]}-${ymdMatch[2].padStart(2, '0')}`
    console.log(`[${getCurrentTime()}] ⏰ formatTime：匹配YMD`, { input: timeStr, result })
    return result
  }
  const yearMonthMatch = timeStr.match(/(\d{4})年(\d{1,2})月/)
  if (yearMonthMatch) {
    const result = `${yearMonthMatch[1]}-${yearMonthMatch[2].padStart(2, '0')}`
    console.log(`[${getCurrentTime()}] ⏰ formatTime：匹配年月`, { input: timeStr, result })
    return result
  }
  if (timeStr.includes('多年')) {
    console.log(`[${getCurrentTime()}] ⏰ formatTime：包含"多年"`, timeStr)
    return '1000-01'
  }
  console.log(`[${getCurrentTime()}] ⏰ formatTime：未匹配，默认返回2020-01`, timeStr)
  return '2020-01'
}

// 🔥 核心修改：智能选择X轴刻度
const getSmartXTicks = (xValues) => {
  if (xValues.length <= MAX_X_AXIS_TICKS) {
    return xValues // 如果数量不多，全部显示
  }
  
  // 按照固定间隔选择刻度
  const step = Math.ceil(xValues.length / MAX_X_AXIS_TICKS)
  const selectedTicks = []
  
  for (let i = 0; i < xValues.length; i += step) {
    selectedTicks.push(xValues[i])
  }
  
  // 确保最后一个刻度总是显示
  if (!selectedTicks.includes(xValues[xValues.length - 1])) {
    selectedTicks.push(xValues[xValues.length - 1])
  }
  
  console.log(`[${getCurrentTime()}] 📊 X轴刻度选择：原始${xValues.length}个，选择${selectedTicks.length}个`, {
    original: xValues.length,
    selected: selectedTicks.length,
    step
  })
  
  return selectedTicks
}

// 处理图表数据
const processChartData = () => {
  console.log(`[${getCurrentTime()}] 📈 processChartData：开始处理，entities长度`, props.entities.length)
  if (!isEntitiesValid.value) {
    console.log(`[${getCurrentTime()}] 📈 processChartData：无有效entities，返回空数组`)
    return []
  }
  const targetType = selectedEventType.value.trim()
  const filteredData = targetType === 'all'
    ? [...props.entities]
    : props.entities.filter(item => (item['事件类型'] || '').trim() === targetType)
  console.log(`[${getCurrentTime()}] 📈 processChartData：筛选后数据长度`, { targetType, length: filteredData.length })

  if (!Array.isArray(filteredData) || filteredData.length === 0) {
    console.log(`[${getCurrentTime()}] 📈 processChartData：筛选后无数据，返回空数组`)
    return []
  }

  const yearMonthGroups = {}
  filteredData.forEach(entity => {
    if (!entity || typeof entity !== 'object') return
    const yearMonth = formatTime(entity['时间'])
    if (!yearMonthGroups[yearMonth]) {
      yearMonthGroups[yearMonth] = {
        yearMonth,
        data: [entity],
        eventType: targetType === 'all' ? '全部类型' : targetType
      }
    } else {
      yearMonthGroups[yearMonth].data.push(entity)
    }
  })

  const processed = []
  yearMonthToEntityIds.value = {}
  Object.values(yearMonthGroups).forEach(group => {
    const { yearMonth, data, eventType } = group
    const ids = data.map(item => item.ID).filter(id => id)
    yearMonthToEntityIds.value[yearMonth] = ids

    let yValue = 0
    if (targetType === 'all') {
      switch (selectedYAxis.value) {
        case 'eventCount':
          yValue = data.length
          break
        case 'none':
          yValue = 0
          break
        default:
          const values = data.map(item => {
            const val = Number(item[selectedYAxis.value])
            return isNaN(val) ? 0 : val
          })
          yValue = d3.mean(values)
          break
      }
    } else {
      const values = data.map(item => {
        const val = Number(item[selectedYAxis.value])
        return isNaN(val) ? 0 : val
      })
      yValue = d3.mean(values)
    }

    yValue = Number(yValue.toFixed(2))
    processed.push({
      id: `${yearMonth}-${eventType}`,
      yearMonth,
      yValue,
      eventType,
      rawIds: ids
    })
  })

  const sortedProcessed = processed.sort((a, b) => a.yearMonth.localeCompare(b.yearMonth))
  console.log(`[${getCurrentTime()}] 📈 processChartData：处理完成，数据长度`, sortedProcessed.length)
  return sortedProcessed
}

// 🔥 核心日志：散点显示控制
const updatePointVisibility = (leftX, rightX, hasDataInRange = false) => {
  console.log(`[${getCurrentTime()}] 🔍 updatePointVisibility：入参`, {
    leftX, rightX, hasDataInRange,
    dataPointsExist: !!dataPoints,
    xScaleExist: !!xScale
  })
  if (!dataPoints || !xScale) return

  // 第一步：校验竖线位置是否有效（左线≤右线）
  const isRangeValid = leftX <= rightX && (rightX - leftX) >= RANGE_MIN_WIDTH
  console.log(`[${getCurrentTime()}] 🔍 updatePointVisibility：范围有效性`, { isRangeValid, rangeWidth: rightX - leftX })

  if (!isRangeValid) {
    dataPoints.each(function(d) {
      d3.select(this)
        .attr('opacity', 0)
        .style('pointer-events', 'none')
      console.log(`[${getCurrentTime()}] 🔍 updatePointVisibility：范围无效，隐藏散点`, { pointId: d.id, opacity: 0 })
    })
    return
  }

  // 第二步：范围内无数据 → 所有点隐藏
  if (!hasDataInRange) {
    dataPoints.each(function(d) {
      d3.select(this)
        .attr('opacity', 0)
        .style('pointer-events', 'none')
      console.log(`[${getCurrentTime()}] 🔍 updatePointVisibility：范围内无数据，隐藏散点`, { pointId: d.id, opacity: 0 })
    })
    return
  }

  // 第三步：范围内有数据 → 只显示范围内的点
  dataPoints.each(function(d) {
    const pointX = margin.left + xScale(d.yearMonth) + xScale.bandwidth() / 2
    const isInRange = pointX >= leftX && pointX <= rightX
    const opacity = isInRange ? 1 : 0
    const pointerEvents = isInRange ? 'auto' : 'none'
    d3.select(this)
      .attr('opacity', opacity)
      .style('pointer-events', pointerEvents)
    console.log(`[${getCurrentTime()}] 🔍 updatePointVisibility：散点状态`, {
      pointId: d.id,
      yearMonth: d.yearMonth,
      pointX: pointX.toFixed(2),
      leftX, rightX,
      isInRange,
      opacity,
      pointerEvents
    })
  })
}

// 初始化图表
const initChart = () => {
  console.log(`[${getCurrentTime()}] 🚀 initChart：开始初始化`, { svgExist: !!svg, dataPointsExist: !!dataPoints })
  // 避免重复初始化
  if (svg && dataPoints) {
    console.warn(`[${getCurrentTime()}] 🚫 initChart：已存在实例，避免重复初始化`)
    return
  }

  chartContainer = document.getElementById('timeline-chart')
  if (!chartContainer) {
    console.warn(`[${getCurrentTime()}] 🚫 initChart：未找到容器，100ms后重试`)
    setTimeout(() => initChart(), 100)
    return
  }

  containerWidth = chartContainer.clientWidth || 900
  containerHeight = chartContainer.clientHeight || 72 // 适配100px总高度（减去控制栏28px）
  const innerWidth = containerWidth - margin.left - margin.right
  const innerHeight = containerHeight - margin.top - margin.bottom
  console.log(`[${getCurrentTime()}] 🚀 initChart：容器尺寸（适配100px高度）`, {
    containerWidth, containerHeight,
    innerWidth, innerHeight,
    margin
  })

  // 清理原有内容
  d3.select(chartContainer).selectAll('*').remove()
  svg = null
  xScale = null
  yScale = null
  dataPoints = null
  verticalLines.value = {
    left: { x: 0, element: null, interactiveRect: null },
    right: { x: 0, element: null, interactiveRect: null },
    dragging: null,
    rangeRect: null
  }

  if (containerWidth === 0 || containerHeight === 0) {
    console.warn(`[${getCurrentTime()}] 🚫 initChart：容器尺寸无效，100ms后重试`)
    setTimeout(() => initChart(), 100)
    return
  }

  svg = d3.select(chartContainer)
    .append('svg')
    .attr('width', containerWidth)
    .attr('height', containerHeight)
    .attr('overflow', 'hidden')

  const chartG = svg.append('g')
    .attr('transform', `translate(${margin.left}, ${margin.top})`)

  if (!isProcessedDataValid.value) {
    chartG.append('text')
      .attr('x', innerWidth / 2)
      .attr('y', innerHeight / 2)
      .attr('text-anchor', 'middle')
      .attr('fill', '#ccc')
      .attr('font-size', '10px') // 缩小无数据提示字体
      .text('暂无有效数据')
    store.selected = []
    console.log(`[${getCurrentTime()}] 🚀 initChart：无有效处理数据，清空store.selected`, { storeSelectedLength: store.selected.length })
    return
  }

  const xValues = processedData.value.map(d => d.yearMonth).filter(Boolean)
  const yValues = processedData.value.map(d => d.yValue).filter(val => !isNaN(val))
  console.log(`[${getCurrentTime()}] 🚀 initChart：轴数据`, {
    xValuesLength: xValues.length,
    yValuesLength: yValues.length,
    xValues: xValues.slice(0, 5), // 只打印前5个
    yValues: yValues.slice(0, 5)
  })

  if (xValues.length === 0 || yValues.length === 0) {
    chartG.append('text')
      .attr('x', innerWidth / 2)
      .attr('y', innerHeight / 2)
      .attr('text-anchor', 'middle')
      .attr('fill', '#ccc')
      .attr('font-size', '10px') // 缩小提示字体
      .text('数据格式无效')
    store.selected = []
    console.log(`[${getCurrentTime()}] 🚀 initChart：数据格式无效，清空store.selected`, { storeSelectedLength: store.selected.length })
    return
  }

  // X轴比例尺
  xScale = d3.scaleBand()
    .domain(xValues)
    .range([0, innerWidth])
    .padding(0.1)
  console.log(`[${getCurrentTime()}] 🚀 initChart：X轴比例尺`, {
    domainLength: xScale.domain().length,
    range: xScale.range(),
    bandwidth: xScale.bandwidth().toFixed(2)
  })

  // Y轴比例尺
  const yMin = Math.min(0, d3.min(yValues) - 0.5)
  const yMax = d3.max(yValues) + 0.5
  yScale = d3.scaleLinear()
    .domain([yMin, yMax])
    .range([innerHeight, 0])
  console.log(`[${getCurrentTime()}] 🚀 initChart：Y轴比例尺`, {
    domain: [yMin, yMax],
    range: yScale.range()
  })

  // 🔥 核心修改：智能X轴刻度
  const smartTicks = getSmartXTicks(xValues)
  console.log(`[${getCurrentTime()}] 🚀 initChart：智能X轴刻度`, {
    totalTicks: xValues.length,
    displayedTicks: smartTicks.length,
    ticks: smartTicks
  })

  // 绘制X轴（缩小字体和间距）
  xAxis = d3.axisBottom(xScale)
    .tickValues(smartTicks) // 使用智能选择的刻度
    .tickFormat(d => d.replace('-', '/'))
  chartG.append('g')
    .attr('class', 'x-axis')
    .attr('transform', `translate(0, ${innerHeight})`)
    .call(xAxis)
    .selectAll('text')
    .attr('font-size', '10px') // 缩小X轴标签字体
    .attr('fill', '#ccc')
    .attr('transform', 'rotate(-40)') // 减小旋转角度，节省空间
    .attr('text-anchor', 'end')
    .attr('dy', '0.3em') // 缩小垂直偏移

  // 绘制Y轴（缩小字体）
  yAxis = d3.axisLeft(yScale)
    .ticks(3) // 减少Y轴刻度数量，适配小高度
    .tickFormat(d => d.toFixed(1))
  chartG.append('g')
    .attr('class', 'y-axis')
    .call(yAxis)
    .selectAll('text')
    .attr('font-size', '10px') // 缩小Y轴标签字体
    .attr('fill', '#ccc')

  // 绘制折线
  const targetType = selectedEventType.value.trim()
  const lineColor = targetType === 'all'
    ? '#409EFF'
    : typeColorMap.value[targetType] || '#909399'
  lineGenerator = d3.line()
    .x(d => xScale(d.yearMonth) + xScale.bandwidth() / 2)
    .y(d => yScale(d.yValue))
    .curve(d3.curveLinear)
  chartG.append('path')
    .attr('class', 'chart-line')
    .attr('d', lineGenerator(processedData.value))
    .attr('fill', 'none')
    .attr('stroke', lineColor)
    .attr('stroke-width', 1.5) // 缩小线宽，适配小高度
    .attr('opacity', 0.8)

  // 绘制数据点（缩小半径）
  console.log(`[${getCurrentTime()}] 🚀 initChart：开始绘制数据点，数量`, processedData.value.length)
  dataPoints = chartG.append('g')
    .attr('class', 'data-points')
    .selectAll('circle')
    .data(processedData.value)
    .enter()
    .append('circle')
    .attr('id', d => `point-${d.id}`)
    .attr('cx', d => {
      const x = xScale(d.yearMonth) + xScale.bandwidth() / 2
      console.log(`[${getCurrentTime()}] 🚀 initChart：数据点位置`, { pointId: d.id, yearMonth: d.yearMonth, cx: x.toFixed(2) })
      return x
    })
    .attr('cy', d => yScale(d.yValue))
    .attr('r', 3) // 缩小数据点半径
    .attr('fill', lineColor)
    .attr('cursor', 'pointer')
    .attr('opacity', 0) // 初始隐藏
    .style('pointer-events', 'none') // 初始不可交互
    .on('click', (_, d) => {
      const selected = props.entities.filter(item => d.rawIds.includes(item.ID))
      store.selected = selected
      console.log(`[${getCurrentTime()}] 🖱️  点击数据点`, {
        pointId: d.id,
        rawIds: d.rawIds,
        selectedLength: selected.length,
        selectedIds: selected.map(item => item.ID)
      })
    })

  // 初始化竖线和拖拽事件（适配小高度）
  initVerticalLines(innerWidth, innerHeight)
  bindLineDragEvents(innerWidth, innerHeight)
  // 初始化点可见性
  const leftX = verticalLines.value.left.x
  const rightX = verticalLines.value.right.x
  const { hasDataInRange } = checkDataInRange(leftX, rightX)
  updatePointVisibility(leftX, rightX, hasDataInRange)
  
  // 初始化完成后二次确认store状态
  setTimeout(() => {
    const { selectedIds, hasDataInRange: finalHasData } = checkDataInRange(leftX, rightX)
    store.selected = finalHasData ? props.entities.filter(item => selectedIds.includes(item.ID)) : []
    console.log(`[${getCurrentTime()}] ✅ initChart：初始化完成`, { 
      leftX, rightX,
      hasDataInRange: finalHasData,
      selectedIdsLength: selectedIds.length,
      storeSelectedLength: store.selected.length,
      storeSelectedIds: store.selected.map(item => item.ID)
    })
  }, 100)
}

// 🔥 核心修改1：竖线初始位置恢复到两端，切换时保留原位置
const initVerticalLines = (innerWidth, innerHeight) => {
  const lineHeight = innerHeight
  const chartLeftEdge = margin.left // 最左边界
  const chartRightEdge = containerWidth - margin.right // 最右边界
  let leftX = 0
  let rightX = 0
  console.log(`[${getCurrentTime()}] 📏 initVerticalLines：初始参数`, {
    chartLeftEdge, chartRightEdge,
    innerWidth, lineHeight,
    savedHasData: savedLinePositions.value.hasSaved,
    savedLeftX: savedLinePositions.value.leftX,
    savedRightX: savedLinePositions.value.rightX
  })

  // 初始位置计算（强制左线≤右线）
  if (savedLinePositions.value.hasSaved) {
    // 保留之前保存的位置，同时校验是否在当前边界内
    leftX = Math.max(chartLeftEdge, savedLinePositions.value.leftX)
    rightX = Math.min(chartRightEdge, savedLinePositions.value.rightX)
    if (leftX > rightX) {
      [leftX, rightX] = [chartLeftEdge, chartRightEdge]
      console.log(`[${getCurrentTime()}] 📏 initVerticalLines：保存位置无效，重置为两端`, { leftX, rightX })
    }
  } else {
    // 初始状态：竖线在两端
    leftX = chartLeftEdge
    rightX = chartRightEdge
  }

  // 强制间距≥最小宽度
  let currentSpacing = rightX - leftX
  if (currentSpacing < RANGE_MIN_WIDTH) {
    currentSpacing = RANGE_MIN_WIDTH
    // 确保右线不超出边界，左线随之调整
    rightX = Math.min(chartRightEdge, leftX + currentSpacing)
    leftX = rightX - currentSpacing
    // 若左线超出左边界，反向调整
    if (leftX < chartLeftEdge) {
      leftX = chartLeftEdge
      rightX = leftX + currentSpacing
    }
    console.log(`[${getCurrentTime()}] 📏 initVerticalLines：调整间距`, { currentSpacing, newLeftX: leftX, newRightX: rightX })
  }

  // 最终边界校验
  leftX = Math.max(chartLeftEdge, leftX)
  rightX = Math.min(chartRightEdge, rightX)
  if (leftX > rightX) {
    [leftX, rightX] = [chartLeftEdge, chartRightEdge]
    console.log(`[${getCurrentTime()}] 📏 initVerticalLines：最终校正位置`, { newLeftX: leftX, newRightX: rightX })
  }

  // 更新竖线位置
  verticalLines.value.left.x = leftX
  verticalLines.value.right.x = rightX
  console.log(`[${getCurrentTime()}] 📏 initVerticalLines：最终竖线位置`, { leftX, rightX, spacing: rightX - leftX })

  // 左竖线+交互矩形
  verticalLines.value.left.element = svg.append('line')
    .attr('class', 'vertical-line left-line')
    .attr('x1', leftX)
    .attr('y1', margin.top)
    .attr('x2', leftX)
    .attr('y2', margin.top + lineHeight)
    .attr('stroke', '#FFFF00')
    .attr('stroke-width', 2)
    .attr('z-index', 10)

  verticalLines.value.left.interactiveRect = svg.append('rect')
    .attr('x', leftX - INTERACTIVE_RECT_WIDTH / 2)
    .attr('y', margin.top)
    .attr('width', INTERACTIVE_RECT_WIDTH)
    .attr('height', lineHeight)
    .attr('fill', 'transparent')
    .attr('cursor', 'ew-resize')
    .attr('z-index', 20)
    .style('pointer-events', 'auto')

  // 右竖线+交互矩形
  verticalLines.value.right.element = svg.append('line')
    .attr('class', 'vertical-line right-line')
    .attr('x1', rightX)
    .attr('y1', margin.top)
    .attr('x2', rightX)
    .attr('y2', margin.top + lineHeight)
    .attr('stroke', '#FFFF00')
    .attr('stroke-width', 2)
    .attr('z-index', 10)

  verticalLines.value.right.interactiveRect = svg.append('rect')
    .attr('x', rightX - INTERACTIVE_RECT_WIDTH / 2)
    .attr('y', margin.top)
    .attr('width', INTERACTIVE_RECT_WIDTH)
    .attr('height', lineHeight)
    .attr('fill', 'transparent')
    .attr('cursor', 'ew-resize')
    .attr('z-index', 20)
    .style('pointer-events', 'auto')

  // 中间筛选区域
  const rangeWidth = Math.max(0, rightX - leftX)
  verticalLines.value.rangeRect = svg.append('rect')
    .attr('class', 'range-rect')
    .attr('x', leftX)
    .attr('y', margin.top)
    .attr('width', rangeWidth)
    .attr('height', lineHeight)
    .attr('fill', RANGE_FILL_COLOR)
    .attr('fill-opacity', RANGE_FILL_OPACITY)
    .attr('stroke', 'none')
    .attr('z-index', 5)
  console.log(`[${getCurrentTime()}] 📏 initVerticalLines：筛选区域`, { x: leftX, width: rangeWidth, height: lineHeight })

  // 初始化筛选
  filterDataInRange(leftX, rightX, innerWidth)
}

// 🔥 核心日志：竖线拖拽
const bindLineDragEvents = (innerWidth, innerHeight) => {
  const chartLeftEdge = margin.left
  const chartRightEdge = containerWidth - margin.right
  console.log(`[${getCurrentTime()}] 🎮 bindLineDragEvents：拖拽边界`, { chartLeftEdge, chartRightEdge })

  // 左竖线拖拽
  verticalLines.value.left.interactiveRect.on('mousedown', function() {
    if (isAutoMoving.value) {
      console.log(`[${getCurrentTime()}] 🎮 拖拽左线：自动播放中，禁止`)
      return
    }
    verticalLines.value.dragging = 'left'
    d3.select('body').style('cursor', 'ew-resize')
    verticalLines.value.left.element.attr('stroke', '#FF4500')
    console.log(`[${getCurrentTime()}] 🎮 开始拖拽左线`, { currentLeftX: verticalLines.value.left.x })
  })

  // 右竖线拖拽
  verticalLines.value.right.interactiveRect.on('mousedown', function() {
    if (isAutoMoving.value) {
      console.log(`[${getCurrentTime()}] 🎮 拖拽右线：自动播放中，禁止`)
      return
    }
    verticalLines.value.dragging = 'right'
    d3.select('body').style('cursor', 'ew-resize')
    verticalLines.value.right.element.attr('stroke', '#FF4500')
    console.log(`[${getCurrentTime()}] 🎮 开始拖拽右线`, { currentRightX: verticalLines.value.right.x })
  })

  // 全局鼠标移动
  d3.select('body').on('mousemove', function(e) {
    if (!verticalLines.value.dragging || isAutoMoving.value) return

    const containerRect = chartContainer.getBoundingClientRect()
    let newX = e.clientX - containerRect.left
    let currentLeft = verticalLines.value.left.x
    let currentRight = verticalLines.value.right.x
    console.log(`[${getCurrentTime()}] 🎮 拖拽移动：`, {
      clientX: e.clientX,
      containerLeft: containerRect.left,
      newX: newX.toFixed(2),
      currentLeft, currentRight,
      dragging: verticalLines.value.dragging
    })

    // 左竖线拖拽
    if (verticalLines.value.dragging === 'left') {
      newX = Math.max(chartLeftEdge, newX)
      newX = Math.min(newX, currentRight - RANGE_MIN_WIDTH)
      currentLeft = newX
      console.log(`[${getCurrentTime()}] 🎮 拖拽左线：新位置`, { newLeftX: currentLeft, maxLeft: currentRight - RANGE_MIN_WIDTH })
    }

    // 右竖线拖拽
    if (verticalLines.value.dragging === 'right') {
      newX = Math.min(chartRightEdge, newX)
      newX = Math.max(newX, currentLeft + RANGE_MIN_WIDTH)
      currentRight = newX
      console.log(`[${getCurrentTime()}] 🎮 拖拽右线：新位置`, { newRightX: currentRight, minRight: currentLeft + RANGE_MIN_WIDTH })
    }

    // 最终校验
    if (currentLeft > currentRight) [currentLeft, currentRight] = [currentRight - RANGE_MIN_WIDTH, currentRight]
    console.log(`[${getCurrentTime()}] 🎮 拖拽校正：`, { finalLeftX: currentLeft, finalRightX: currentRight })

    // 更新竖线位置
    verticalLines.value.left.x = currentLeft
    verticalLines.value.right.x = currentRight

    // 更新DOM
    const rangeWidth = Math.max(0, currentRight - currentLeft)
    verticalLines.value.left.element.attr('x1', currentLeft).attr('x2', currentLeft)
    verticalLines.value.left.interactiveRect.attr('x', currentLeft - INTERACTIVE_RECT_WIDTH / 2)
    verticalLines.value.right.element.attr('x1', currentRight).attr('x2', currentRight)
    verticalLines.value.right.interactiveRect.attr('x', currentRight - INTERACTIVE_RECT_WIDTH / 2)
    verticalLines.value.rangeRect
      .attr('x', currentLeft)
      .attr('width', rangeWidth)

    // 实时更新
    filterDataInRange(currentLeft, currentRight, innerWidth)
  })

  // 全局鼠标松开
  d3.select('body').on('mouseup', function() {
    if (!verticalLines.value.dragging) return

    // 恢复颜色
    verticalLines.value.left.element.attr('stroke', '#FFFF00')
    verticalLines.value.right.element.attr('stroke', '#FFFF00')

    // 保存位置
    savedLinePositions.value = {
      leftX: verticalLines.value.left.x,
      rightX: verticalLines.value.right.x,
      hasSaved: true
    }
    console.log(`[${getCurrentTime()}] 🎮 结束拖拽：保存位置`, savedLinePositions.value)

    // 重置状态
    verticalLines.value.dragging = null
    d3.select('body').style('cursor', 'default')
  })
}

// 🔥 核心日志：范围数据判断
const checkDataInRange = (leftX, rightX) => {
  console.log(`[${getCurrentTime()}] 📊 checkDataInRange：入参`, {
    leftX, rightX,
    isProcessedDataValid: isProcessedDataValid.value,
    xScaleExist: !!xScale,
    processedDataLength: processedData.value.length
  })
  if (!isProcessedDataValid.value || !xScale) {
    console.log(`[${getCurrentTime()}] 📊 checkDataInRange：无效参数，返回空`)
    return { selectedIds: [], hasDataInRange: false }
  }

  const selectedIds = []
  processedData.value.forEach(d => {
    const pointX = margin.left + xScale(d.yearMonth) + xScale.bandwidth() / 2
    const isInRange = pointX >= leftX && pointX <= rightX
    if (isInRange) {
      selectedIds.push(...d.rawIds)
      console.log(`[${getCurrentTime()}] 📊 checkDataInRange：数据点在范围内`, {
        pointId: d.id,
        yearMonth: d.yearMonth,
        pointX: pointX.toFixed(2),
        leftX, rightX,
        rawIds: d.rawIds,
        addedIdsLength: d.rawIds.length
      })
    } else {
      console.log(`[${getCurrentTime()}] 📊 checkDataInRange：数据点在范围外`, {
        pointId: d.id,
        yearMonth: d.yearMonth,
        pointX: pointX.toFixed(2),
        leftX, rightX
      })
    }
  })

  const uniqueIds = [...new Set(selectedIds)]
  const hasDataInRange = uniqueIds.length > 0
  console.log(`[${getCurrentTime()}] 📊 checkDataInRange：结果`, {
    selectedIdsLength: selectedIds.length,
    uniqueIdsLength: uniqueIds.length,
    uniqueIds,
    hasDataInRange
  })
  return { selectedIds: uniqueIds, hasDataInRange }
}

// 🔥 核心修改：优化数据筛选函数 - 实时更新，无延迟
const filterDataInRange = (leftX, rightX, innerWidth) => {
  console.log(`[${getCurrentTime()}] 🎯 filterDataInRange：入参`, { leftX, rightX, innerWidth })
  
  // 校验范围有效性
  const isRangeValid = leftX <= rightX && (rightX - leftX) >= RANGE_MIN_WIDTH
  if (!isRangeValid) {
    store.selected = []
    updatePointVisibility(leftX, rightX, false)
    console.log(`[${getCurrentTime()}] 🎯 filterDataInRange：范围无效，清空store`, {
      isRangeValid,
      rangeWidth: rightX - leftX,
      storeSelectedLength: store.selected.length,
      storeSelectedIds: store.selected.map(item => item.ID)
    })
    return
  }

  // 判断范围内是否有数据
  const { selectedIds, hasDataInRange } = checkDataInRange(leftX, rightX)
  const selectedData = hasDataInRange 
    ? props.entities.filter(item => selectedIds.includes(item.ID))
    : []

  // 立即更新store - 无论是否自动播放都实时更新
  store.selected = selectedData
  
  console.log(`[${getCurrentTime()}] 🎯 立即更新store.selected`, {
    hasDataInRange,
    selectedIdsLength: selectedIds.length,
    selectedDataLength: selectedData.length,
    storeSelectedLength: store.selected.length,
    storeSelectedIds: store.selected.map(item => item.ID),
    isAutoMoving: isAutoMoving.value
  })

  // 控制点可见性
  updatePointVisibility(leftX, rightX, hasDataInRange)
}

// 🔥 核心修改：自动播放日志 - 确保播放到最后
const startAutoMove = () => {
  console.log(`[${getCurrentTime()}] ▶️ startAutoMove：开始自动播放`, {
    isAutoMoving: isAutoMoving.value,
    isProcessedDataValid: isProcessedDataValid.value,
    currentSpacing: verticalLines.value.right.x - verticalLines.value.left.x
  })
  if (isAutoMoving.value || !isProcessedDataValid.value || !chartContainer) return
  currentMoveSpacing = Math.max(RANGE_MIN_WIDTH, verticalLines.value.right.x - verticalLines.value.left.x)
  isAutoMoving.value = true

  const { frameRate, step, updateInterval } = speedConfig.value
  const chartRightEdge = containerWidth - margin.right
  console.log(`[${getCurrentTime()}] ▶️ startAutoMove：配置`, { frameRate, step, updateInterval, chartRightEdge, currentMoveSpacing })

  // 启动数据更新定时器（每500ms更新一次）
  updateTimer = setInterval(() => {
    const leftX = verticalLines.value.left.x
    const rightX = verticalLines.value.right.x
    filterDataInRange(leftX, rightX, containerWidth - margin.left - margin.right)
    console.log(`[${getCurrentTime()}] ▶️ 定时更新数据`, { leftX, rightX })
  }, updateInterval)

  // 启动位置移动定时器
  autoMoveTimer = setInterval(() => {
    let newLeftX = verticalLines.value.left.x + step
    let newRightX = newLeftX + currentMoveSpacing
    console.log(`[${getCurrentTime()}] ▶️ 自动播放移动：`, {
      currentLeftX: verticalLines.value.left.x,
      currentRightX: verticalLines.value.right.x,
      newLeftX, newRightX,
      step
    })

    // 🔥 核心修改：确保播放到最后
    const maxRightX = chartRightEdge
    const maxLeftX = maxRightX - currentMoveSpacing

    // 检查是否已经到达或超过最终位置
    if (verticalLines.value.right.x >= maxRightX - 1) { // 留1像素的容差
      console.log(`[${getCurrentTime()}] ▶️ 自动播放：即将到达终点，设置到最终位置`)
      
      // 确保设置到确切的最终位置
      verticalLines.value.left.x = maxLeftX
      verticalLines.value.right.x = maxRightX
      
      // 更新DOM到最终位置
      const rangeWidth = Math.max(0, maxRightX - maxLeftX)
      verticalLines.value.left.element.attr('x1', maxLeftX).attr('x2', maxLeftX)
      verticalLines.value.left.interactiveRect.attr('x', maxLeftX - INTERACTIVE_RECT_WIDTH / 2)
      verticalLines.value.right.element.attr('x1', maxRightX).attr('x2', maxRightX)
      verticalLines.value.right.interactiveRect.attr('x', maxRightX - INTERACTIVE_RECT_WIDTH / 2)
      verticalLines.value.rangeRect
        .attr('x', maxLeftX)
        .attr('width', rangeWidth)
      
      // 最后一次数据更新
      filterDataInRange(maxLeftX, maxRightX, containerWidth - margin.left - margin.right)
      
      // 停止播放
      stopAutoMove()
      return
    }

    // 正常移动逻辑 - 但要确保不超过边界
    if (newRightX > maxRightX) {
      newRightX = maxRightX
      newLeftX = Math.max(margin.left, newRightX - currentMoveSpacing)
      console.log(`[${getCurrentTime()}] ▶️ 自动播放：调整到边界位置`, { newLeftX, newRightX })
    }

    // 更新位置
    verticalLines.value.left.x = newLeftX
    verticalLines.value.right.x = newRightX

    // 更新DOM
    const rangeWidth = Math.max(0, newRightX - newLeftX)
    verticalLines.value.left.element.attr('x1', newLeftX).attr('x2', newLeftX)
    verticalLines.value.left.interactiveRect.attr('x', newLeftX - INTERACTIVE_RECT_WIDTH / 2)
    verticalLines.value.right.element.attr('x1', newRightX).attr('x2', newRightX)
    verticalLines.value.right.interactiveRect.attr('x', newRightX - INTERACTIVE_RECT_WIDTH / 2)
    verticalLines.value.rangeRect
      .attr('x', newLeftX)
      .attr('width', rangeWidth)

  }, frameRate)
}

// 停止自动播放日志
const stopAutoMove = () => {
  console.log(`[${getCurrentTime()}] ⏹️ stopAutoMove：停止自动播放`)
  if (autoMoveTimer) {
    clearInterval(autoMoveTimer)
    autoMoveTimer = null
  }
  if (updateTimer) {
    clearInterval(updateTimer)
    updateTimer = null
  }
  isAutoMoving.value = false
  verticalLines.value.dragging = null

  // 保存位置
  savedLinePositions.value = {
    leftX: verticalLines.value.left.x,
    rightX: verticalLines.value.right.x,
    hasSaved: true
  }
  console.log(`[${getCurrentTime()}] ⏹️ stopAutoMove：保存位置`, savedLinePositions.value)
}

// 切换自动播放
const toggleAutoPlay = () => {
  console.log(`[${getCurrentTime()}] ⚡ toggleAutoPlay：当前状态`, { isAutoMoving: isAutoMoving.value })
  if (isAutoMoving.value) {
    stopAutoMove()
  } else {
    startAutoMove()
  }
}

// 🔥 核心日志：监听store.selected变化
watch(
  () => store.selected,
  (newSelected, oldSelected) => {
    console.log(`[${getCurrentTime()}] 🔄 store.selected变化`, {
      oldLength: oldSelected.length,
      newLength: newSelected.length,
      oldIds: oldSelected.map(item => item.ID),
      newIds: newSelected.map(item => item.ID),
      timestamp: new Date().getTime()
    })
  },
  { deep: true, immediate: true }
)

// 监听数据变化
watch(
  () => props.entities,
  (newEntities, oldEntities) => {
    console.log(`[${getCurrentTime()}] 🔄 props.entities变化`, {
      oldLength: oldEntities.length,
      newLength: newEntities.length
    })
    stopAutoMove()
    svg = null
    dataPoints = null

    if (!Array.isArray(newEntities)) {
      store.selected = []
      console.log(`[${getCurrentTime()}] 🔄 entities变化：无效数组，清空store`, { storeSelectedLength: store.selected.length })
      return
    }
    extractAllEventTypes(newEntities)
    generateYAxisOptions()
    processedData.value = processChartData()
    // 核心修改2：移除重置hasSaved，保留竖线位置
    nextTick(() => {
      setTimeout(() => initChart(), 200)
    }, 0)
    store.selected = []
    console.log(`[${getCurrentTime()}] 🔄 entities变化：重置store.selected为空`, { storeSelectedLength: store.selected.length })
  },
  { immediate: true, deep: true }
)

// 监听事件类型切换
watch(
  selectedEventType,
  async (newType, oldType) => {
    console.log(`[${getCurrentTime()}] 🔄 selectedEventType变化`, { oldType, newType })
    stopAutoMove()
    svg = null
    dataPoints = null
    // 核心修改3：移除重置hasSaved，保留竖线位置
    generateYAxisOptions()
    processedData.value = processChartData()
    await nextTick()
    setTimeout(() => initChart(), 100)
  },
  { deep: true }
)

// 监听Y轴切换
watch(
  selectedYAxis,
  async (newAxis, oldAxis) => {
    console.log(`[${getCurrentTime()}] 🔄 selectedYAxis变化`, { oldAxis, newAxis })
    stopAutoMove()
    svg = null
    dataPoints = null
    // 核心修改4：移除重置hasSaved，保留竖线位置
    processedData.value = processChartData()
    await nextTick()
    setTimeout(() => initChart(), 100)
  },
  { deep: true }
)

// 监听窗口resize
watch(
  () => [window.innerWidth, window.innerHeight],
  () => {
    console.log(`[${getCurrentTime()}] 🔄 窗口resize：重新初始化图表（适配100px高度）`)
    stopAutoMove()
    svg = null
    dataPoints = null
    nextTick(() => {
      setTimeout(() => initChart(), 200)
    }, 0)
  },
  { deep: true }
)

// 监听播放速度切换
watch(
  selectedPlaySpeed,
  (newSpeed, oldSpeed) => {
    console.log(`[${getCurrentTime()}] 🔄 selectedPlaySpeed变化`, { oldSpeed, newSpeed })
    if (isAutoMoving.value) {
      stopAutoMove()
      setTimeout(() => startAutoMove(), 50)
    }
  }
)

// 组件挂载
onMounted(() => {
  console.log(`[${getCurrentTime()}] 🛰️  组件挂载：开始初始化（适配100px高度）`, { entitiesLength: props.entities.length })
  generateYAxisOptions()
  setTimeout(() => {
    nextTick(() => initChart())
  }, 500)
  window.addEventListener('resize', () => {
    nextTick(() => {
      setTimeout(() => initChart(), 200)
    }, 0)
  })
  console.log(`[${getCurrentTime()}] 🛰️  组件挂载完成`)
})

// 组件卸载
onUnmounted(() => {
  console.log(`[${getCurrentTime()}] 🚮 组件卸载：清理资源`)
  stopAutoMove()
  window.removeEventListener('resize', initChart)
  d3.select('body').on('mousemove', null).on('mouseup', null)
  if (chartContainer) {
    d3.select(chartContainer).selectAll('*').remove()
  }
  store.selected = []
  console.log(`[${getCurrentTime()}] 🚮 组件卸载：清空store.selected`, { storeSelectedLength: store.selected.length })
})
</script>

<style scoped>
/* 外层容器：继承父容器100px高度 */
.timeline-chart-wrapper {
  width: 100%;
  height: 100% !important; /* 强制继承#time-chart的100px高度 */
  background-color: #040D21;
  padding: 5px 5px 0 5px; /* 缩小内边距，节省空间 */
  border-radius: 8px 8px 0 0; /* 底部圆角取消，贴合屏幕底部 */
  box-sizing: border-box;
}

/* 控制栏：缩小间距和尺寸，适配100px总高度 */
.chart-controls {
  display: flex;
  gap: 8px; /* 缩小控件间距 */
  margin-bottom: 5px; /* 缩小与图表的间距 */
  padding-left: 3px;
  flex-wrap: wrap;
  align-items: center;
}

.event-type-select, .y-axis-select, .speed-select {
  padding: 3px 6px; /* 缩小控件内边距 */
  border: 1px solid #409EFF;
  border-radius: 4px;
  background-color: #0a1931;
  color: #fff;
  font-size: 12px; /* 缩小字体 */
  cursor: pointer;
  min-width: 80px; /* 缩小最小宽度 */
}

.auto-play-btn {
  padding: 3px 8px; /* 缩小按钮内边距 */
  border: 1px solid #409EFF;
  border-radius: 4px;
  background-color: #409EFF;
  color: #fff;
  font-size: 12px; /* 缩小字体 */
  cursor: pointer;
  transition: background-color 0.3s;
}

.auto-play-btn:disabled, 
.event-type-select:disabled, 
.y-axis-select:disabled,
.speed-select:disabled {
  border-color: #333;
  background-color: #1a2942;
  color: #999;
  cursor: not-allowed;
}

.auto-play-btn:hover:not(:disabled) {
  background-color: #3086e0;
}

.play-controls {
  display: flex;
  gap: 5px; /* 缩小按钮与下拉框间距 */
  align-items: center;
  margin-left: auto;
  padding-right: 3px;
}

/* 图表容器：占满剩余高度（100px - 控制栏28px） */
.chart-container {
  width: 100% !important;
  height: calc(100% - 28px) !important;
  min-height: 72px;
  box-sizing: border-box;
  position: relative;
  z-index: 1;
}

/* X轴样式优化（适配小高度） */
.x-axis path, .y-axis path {
  stroke: #444;
}

.x-axis line, .y-axis line {
  stroke: #444;
}

/* 折线样式优化（缩小线宽） */
.chart-line {
  transition: stroke 0.3s;
}

/* 数据点样式优化（缩小半径） */
.data-points circle {
  transition: opacity 0.2s ease;
  r: 3px !important; /* 初始半径3px */
}

.data-points circle:hover {
  r: 5px !important; /* hover时放大到5px，保持交互反馈 */
  stroke: #fff;
  stroke-width: 1;
}

.vertical-line {
  transition: stroke 0.3s;
  pointer-events: none;
}

.interactive-rect {
  pointer-events: auto !important;
}

.range-rect {
  transition: x 0.1s, width 0.1s;
}

/* 修复：轴文本样式（替换错误的 selectAll 语法，补充 deg 单位） */
.x-axis text {
  font-size: 9px !important;
  transform: rotate(-45deg) !important; /* 补充 deg 单位 */
}

.y-axis text {
  font-size: 9px !important;
}

/* 适配小屏幕时的响应式调整 */
@media (max-width: 768px) {
  .chart-controls {
    gap: 5px;
  }
  .event-type-select, .y-axis-select, .speed-select {
    min-width: 70px;
    font-size: 11px;
  }
  .auto-play-btn {
    font-size: 11px;
    padding: 2px 6px;
  }
  /* 响应式下继续优化轴文本 */
  .x-axis text {
    font-size: 8px !important;
    transform: rotate(-45deg) !important;
  }
  .y-axis text {
    font-size: 8px !important;
  }
}
</style>