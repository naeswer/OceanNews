import { defineStore } from 'pinia'
import axios from 'axios'

export const useStore = defineStore('entity', {
    state: () => ({
        entities: [], // 存储真实实体数据
        news: [], // 存储与实体数据一致的真实新闻数据
        answer: '', // RAG回答（保留原有字段）
        selected: [], // 被选中的实体
        highlighted: [],// 被高亮的点
    }),
    actions: {
        async fetchOut() {
            try {
                const response2 = await axios.get(`/news`)
                this.news = response2.data // 仅接收真实数据
                const response3 = await axios.get(`/entities`)
                this.entities = response3.data // 仅接收真实数据
            } catch (err) {
                console.error('请求真实数据失败：', err)
                throw err
            }
        },
        // 新增：清空所有状态
        clearAllData() {
            this.entities = []
            this.news = []
            this.answer = ''
            this.selected = []
            this.highlighted = []
        }
    }
})