<script setup>
import { computed, reactive, ref, watch } from 'vue'

const props = defineProps({
  models: { type: Array, default: () => [] },
  usage: { type: Object, default: null },
  loading: Boolean,
  saving: Boolean,
  feedback: { type: String, default: '' },
})
const emit = defineEmits(['save', 'remove', 'set-default', 'test', 'refresh'])

const editingId = ref(null)
const formOpen = ref(false)
const form = reactive({
  display_name: '',
  base_url: 'https://api.openai.com/v1',
  api_key: '',
  model_name: '',
  json_mode: true,
  timeout_seconds: 60,
  is_default: false,
  enabled: true,
})

const editing = computed(() => props.models.find(item => item.model_config_id === editingId.value))
const title = computed(() => editing.value ? `编辑 ${editing.value.display_name}` : '添加大模型')

function reset() {
  editingId.value = null
  Object.assign(form, {
    display_name: '',
    base_url: 'https://api.openai.com/v1',
    api_key: '',
    model_name: '',
    json_mode: true,
    timeout_seconds: 60,
    is_default: props.models.length === 0,
    enabled: true,
  })
}

function add() {
  reset()
  formOpen.value = true
}

function edit(model) {
  editingId.value = model.model_config_id
  Object.assign(form, {
    display_name: model.display_name,
    base_url: model.base_url,
    api_key: '',
    model_name: model.model_name,
    json_mode: model.json_mode,
    timeout_seconds: model.timeout_seconds,
    is_default: model.is_default,
    enabled: model.enabled,
  })
  formOpen.value = true
}

function cancel() {
  formOpen.value = false
  reset()
}

function submit() {
  const payload = {
    display_name: form.display_name.trim(),
    base_url: form.base_url.trim(),
    model_name: form.model_name.trim(),
    json_mode: form.json_mode,
    timeout_seconds: Number(form.timeout_seconds),
    is_default: form.is_default,
    enabled: form.enabled,
  }
  if (form.api_key.trim()) payload.api_key = form.api_key.trim()
  emit('save', { modelConfigId: editingId.value, payload })
}

function remove(model) {
  if (window.confirm(`确定删除“${model.display_name}”吗？已保存的故事不会删除。`)) {
    emit('remove', model.model_config_id)
  }
}

const taskNames = {
  analyze_turn: '梳理回答',
  compose_question: '生成追问',
  write_draft: '撰写短文',
  verify_draft: '核对短文',
}

function tokens(value) {
  return Number(value || 0).toLocaleString('zh-CN')
}

function time(value) {
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  }).format(new Date(value))
}

watch(() => props.saving, (saving, previous) => {
  if (previous && !saving && !props.feedback.includes('失败')) cancel()
})
</script>

<template>
  <section class="card model-settings" data-testid="model-settings">
    <div class="card-head">
      <div><h2>大模型设置</h2><p class="hint-text">支持 OpenAI Chat Completions 兼容接口，可同时保存多个模型。</p></div>
      <button class="btn btn-primary btn-sm" type="button" :disabled="loading || saving" @click="add">添加模型</button>
    </div>

    <p v-if="feedback" class="status" role="status">{{ feedback }}</p>
    <p v-if="loading" class="hint-text">正在读取模型配置…</p>
    <div v-else-if="!models.length && !formOpen" class="model-empty">
      <b>还没有自定义模型</b>
      <small>故事会继续使用系统的 Dify 模型。添加后可在写故事时切换。</small>
    </div>

    <div v-for="model in models" :key="model.model_config_id" class="model-row" :data-testid="`model-${model.model_config_id}`">
      <div class="model-main">
        <div class="model-name">
          <b>{{ model.display_name }}</b>
          <span v-if="model.is_default" class="badge badge-mint">默认</span>
          <span v-if="!model.enabled" class="badge badge-soft">已停用</span>
        </div>
        <small>{{ model.model_name }} · {{ model.api_key_hint }}</small>
        <small class="model-url">{{ model.base_url }}</small>
      </div>
      <div class="action-row compact">
        <button class="btn btn-ghost btn-sm" type="button" :disabled="saving || !model.enabled" @click="emit('test', model.model_config_id)">测试连接</button>
        <button v-if="!model.is_default" class="btn btn-ghost btn-sm" type="button" :disabled="saving || !model.enabled" @click="emit('set-default', model.model_config_id)">设为默认</button>
        <button class="btn btn-ghost btn-sm" type="button" :disabled="saving" @click="edit(model)">编辑</button>
        <button class="btn btn-ghost btn-sm danger" type="button" :disabled="saving" @click="remove(model)">删除</button>
      </div>
    </div>

    <form v-if="formOpen" class="form-panel model-form" data-testid="model-form" @submit.prevent="submit">
      <div class="card-head"><h3>{{ title }}</h3><button class="btn btn-ghost btn-sm" type="button" :disabled="saving" @click="cancel">取消</button></div>
      <label>配置名称
        <input v-model="form.display_name" maxlength="80" placeholder="例如：写作主模型" required>
      </label>
      <label>接口地址
        <input v-model="form.base_url" type="url" maxlength="500" placeholder="https://example.com/v1" required>
      </label>
      <label>模型名称
        <input v-model="form.model_name" maxlength="120" placeholder="例如：gpt-4.1-mini" required>
      </label>
      <label>API Key
        <input v-model="form.api_key" type="password" maxlength="1000" autocomplete="new-password" :placeholder="editing ? `不修改请留空（当前 ${editing.api_key_hint}）` : '只会加密保存到服务器'" :required="!editing">
      </label>
      <label>超时秒数
        <input v-model.number="form.timeout_seconds" type="number" min="10" max="180" required>
      </label>
      <label class="check-row"><input v-model="form.json_mode" type="checkbox"><span><b>要求模型返回 JSON</b><small>四个故事流程需要保持开启，除非供应商不支持。</small></span></label>
      <label class="check-row"><input v-model="form.enabled" type="checkbox"><span><b>启用此配置</b></span></label>
      <label class="check-row"><input v-model="form.is_default" type="checkbox"><span><b>新故事默认使用</b></span></label>
      <button class="btn btn-primary" type="submit" :disabled="saving">{{ saving ? '正在保存…' : '保存模型' }}</button>
    </form>

    <div class="usage-head">
      <div><h3>Token 用量</h3><p class="hint-text">由模型供应商返回并保存在云端；未返回用量时按 0 显示。</p></div>
      <button class="btn btn-ghost btn-sm" type="button" :disabled="loading" @click="emit('refresh')">刷新</button>
    </div>
    <div class="usage-grid">
      <div><b>{{ tokens(usage?.items?.[0]?.total_tokens) }}</b><span>最近一次调用</span></div>
      <div><b>{{ tokens(usage?.conversation?.total_tokens) }}</b><span>当前故事</span></div>
      <div><b>{{ tokens(usage?.account?.total_tokens) }}</b><span>账号累计</span></div>
    </div>

    <div class="call-list">
      <h3>最近模型调用</h3>
      <p v-if="!usage?.items?.length" class="hint-text">还没有自定义模型调用记录。</p>
      <details v-for="run in usage?.items || []" :key="run.model_run_id" class="call-row">
        <summary>
          <span><b>{{ taskNames[run.task] || run.task }}</b><small>{{ run.model_name }} · {{ time(run.created_at) }}</small></span>
          <span class="call-meta"><b>{{ tokens(run.total_tokens) }} tokens</b><small :class="{ 'text-danger': run.status === 'failed' }">{{ run.status === 'succeeded' ? '成功' : '失败' }}</small></span>
        </summary>
        <div class="call-detail">
          <p>输入 {{ tokens(run.prompt_tokens) }} · 输出 {{ tokens(run.completion_tokens) }} · {{ run.duration_ms ?? 0 }} ms</p>
          <p v-if="run.error_code" class="feedback">错误：{{ run.error_code }}</p>
          <div v-for="(message, index) in run.request_messages" :key="index"><b>{{ message.role }}</b><pre>{{ message.content }}</pre></div>
          <div v-if="run.response_content"><b>assistant</b><pre>{{ run.response_content }}</pre></div>
        </div>
      </details>
    </div>
  </section>
</template>
