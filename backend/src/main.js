// 从Vue中导入创建应用的函数
import { createApp } from 'vue'
import { createPinia } from 'pinia'
// 导入根组件（整个应用的“根”）
import App from './App.vue'
// 1. 创建Vue应用实例
const pinia = createPinia()
const app = createApp(App)
// 2. 把应用挂载到HTML中id为“app”的div上（对应index.html里的<div id="app"></div>）
app.use(pinia)
app.mount('#app')
