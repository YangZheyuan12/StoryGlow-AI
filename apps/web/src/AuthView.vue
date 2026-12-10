<script setup>
import { computed, ref } from 'vue'
import { login, register } from './api.js'

const emit = defineEmits(['authenticated', 'notify'])

const mode = ref('login')
const username = ref('')
const password = ref('')
const inviteCode = ref('')
const displayName = ref('')
const busy = ref(false)
const error = ref('')

const isRegister = computed(() => mode.value === 'register')
const canSubmit = computed(
  () => username.value.trim().length >= 3
    && password.value.length >= 8
    && !busy.value,
)

function switchMode(next) {
  mode.value = next
  error.value = ''
}

async function submit() {
  if (!canSubmit.value) return
  busy.value = true
  error.value = ''
  try {
    const session = isRegister.value
      ? await register({
          username: username.value.trim().toLowerCase(),
          password: password.value,
          display_name: displayName.value.trim() || null,
          invite_code: inviteCode.value.trim() || null,
        })
      : await login({ username: username.value.trim(), password: password.value })
    password.value = ''
    emit('notify', isRegister.value ? '注册成功，开始讲第一个故事吧' : '欢迎回来')
    emit('authenticated', session)
  } catch (failure) {
    error.value = failure.message
    if (failure.code === 'TOO_MANY_ATTEMPTS') error.value = '尝试次数太多，请 15 分钟后再试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="page-head">
    <div>
      <h1>{{ isRegister ? '创建账号' : '登录拾光故事' }}</h1>
      <p>{{ isRegister ? '仅限内部测试使用，请用虚构或脱敏的故事。' : '登录后，您的故事会永久保存在故事集里。' }}</p>
    </div>
  </div>

  <form class="card form-panel" @submit.prevent="submit">
    <div class="card-head">
      <h2>{{ isRegister ? '注册' : '登录' }}</h2>
      <button class="btn btn-ghost btn-sm" type="button" @click="switchMode(isRegister ? 'login' : 'register')">
        {{ isRegister ? '已有账号' : '没有账号' }}
      </button>
    </div>

    <label>用户名
      <input
        v-model="username"
        autocomplete="username"
        maxlength="30"
        placeholder="3-30 位字母、数字或下划线"
        required
      >
    </label>

    <label>密码
      <input
        v-model="password"
        :autocomplete="isRegister ? 'new-password' : 'current-password'"
        maxlength="128"
        minlength="8"
        placeholder="至少 8 位，需包含字母和数字"
        required
        type="password"
      >
    </label>

    <label v-if="isRegister">昵称（可选）
      <input v-model="displayName" maxlength="60" placeholder="社区里显示的名字">
    </label>

    <label v-if="isRegister">邀请码
      <input v-model="inviteCode" maxlength="100" placeholder="内部测试邀请码">
    </label>

    <button class="btn btn-primary push" type="submit" :disabled="!canSubmit">
      {{ busy ? '请稍候…' : (isRegister ? '注册并开始' : '登录') }}
    </button>
  </form>

  <p v-if="error" class="feedback" role="alert">{{ error }}</p>
  <p class="mode">账号仅用于内部测试，数据保存在本项目管理员的数据库中。</p>
</template>
