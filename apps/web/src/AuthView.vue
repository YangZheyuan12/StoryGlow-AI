<script setup>
import { computed, reactive, ref } from 'vue'
import { login, register } from './api.js'

const emit = defineEmits(['authenticated', 'notify'])

const mode = ref('login')
const username = ref('')
const password = ref('')
const inviteCode = ref('')
const displayName = ref('')
const busy = ref(false)
const error = ref('')
const fieldErrors = reactive({
  username: '',
  password: '',
  displayName: '',
  inviteCode: '',
})

const isRegister = computed(() => mode.value === 'register')
const canSubmit = computed(() => !busy.value)

function clearFieldError(field) {
  fieldErrors[field] = ''
  error.value = ''
}

function validateUsername() {
  const value = username.value.trim().toLowerCase()
  if (!value) fieldErrors.username = '请输入账号名称。'
  else if (!/^[a-z0-9_]{3,30}$/.test(value)) {
    fieldErrors.username = '账号名称需为 3–30 位小写字母、数字或下划线。'
  } else fieldErrors.username = ''
  return !fieldErrors.username
}

function validatePassword() {
  const value = password.value
  if (!value) fieldErrors.password = '请输入密码。'
  else if (value.length < 8 || value.length > 128) {
    fieldErrors.password = '密码需为 8–128 位。'
  } else if (isRegister.value && (!/[A-Za-z]/.test(value) || !/[^A-Za-z]/.test(value))) {
    fieldErrors.password = '密码需同时包含字母，以及数字或符号。'
  } else fieldErrors.password = ''
  return !fieldErrors.password
}

function validateDisplayName() {
  const value = displayName.value.trim()
  fieldErrors.displayName = value.length > 60 ? '昵称不能超过 60 个字符。' : ''
  return !fieldErrors.displayName
}

function validateForm() {
  const valid = [validateUsername(), validatePassword()]
  if (isRegister.value) valid.push(validateDisplayName())
  return valid.every(Boolean)
}

function switchMode(next) {
  mode.value = next
  error.value = ''
  Object.keys(fieldErrors).forEach(field => { fieldErrors[field] = '' })
}

async function submit() {
  if (!validateForm() || busy.value) return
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
    if (failure.code === 'INVALID_INVITE_CODE') {
      fieldErrors.inviteCode = '邀请码不存在或已失效，请联系管理员确认。'
    } else if (failure.code === 'USERNAME_TAKEN') {
      fieldErrors.username = '该账号名称已被使用，请换一个。'
    } else if (failure.code === 'INVALID_CREDENTIALS') {
      error.value = '账号名称或密码不正确。'
    } else if (failure.code === 'TOO_MANY_ATTEMPTS') {
      error.value = '尝试次数太多，请 15 分钟后再试。'
    } else {
      error.value = failure.message
    }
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

  <form class="card form-panel" novalidate @submit.prevent="submit">
    <div class="card-head">
      <h2>{{ isRegister ? '注册' : '登录' }}</h2>
      <button class="btn btn-ghost btn-sm" type="button" @click="switchMode(isRegister ? 'login' : 'register')">
        {{ isRegister ? '已有账号' : '没有账号' }}
      </button>
    </div>

    <label>用户名
      <input
        v-model="username"
        :aria-describedby="fieldErrors.username ? 'username-error' : undefined"
        :aria-invalid="Boolean(fieldErrors.username)"
        autocomplete="username"
        :class="{ 'input-error': fieldErrors.username }"
        maxlength="30"
        placeholder="3–30 位小写字母、数字或下划线"
        @blur="validateUsername"
        @input="clearFieldError('username')"
      >
      <span v-if="fieldErrors.username" id="username-error" class="field-error" role="alert">{{ fieldErrors.username }}</span>
    </label>

    <label>密码
      <input
        v-model="password"
        :aria-describedby="fieldErrors.password ? 'password-error' : undefined"
        :aria-invalid="Boolean(fieldErrors.password)"
        :autocomplete="isRegister ? 'new-password' : 'current-password'"
        :class="{ 'input-error': fieldErrors.password }"
        maxlength="128"
        placeholder="8–128 位，字母 + 数字或符号"
        type="password"
        @blur="validatePassword"
        @input="clearFieldError('password')"
      >
      <span v-if="fieldErrors.password" id="password-error" class="field-error" role="alert">{{ fieldErrors.password }}</span>
    </label>

    <label v-if="isRegister">昵称（可选）
      <input
        v-model="displayName"
        :aria-describedby="fieldErrors.displayName ? 'display-name-error' : undefined"
        :aria-invalid="Boolean(fieldErrors.displayName)"
        :class="{ 'input-error': fieldErrors.displayName }"
        maxlength="60"
        placeholder="1–60 个字符，将显示在“我的”和社区"
        @blur="validateDisplayName"
        @input="clearFieldError('displayName')"
      >
      <span v-if="fieldErrors.displayName" id="display-name-error" class="field-error" role="alert">{{ fieldErrors.displayName }}</span>
    </label>

    <label v-if="isRegister">邀请码
      <input
        v-model="inviteCode"
        :aria-describedby="fieldErrors.inviteCode ? 'invite-code-error' : undefined"
        :aria-invalid="Boolean(fieldErrors.inviteCode)"
        :class="{ 'input-error': fieldErrors.inviteCode }"
        maxlength="100"
        placeholder="请输入管理员提供的邀请码"
        @input="clearFieldError('inviteCode')"
      >
      <span v-if="fieldErrors.inviteCode" id="invite-code-error" class="field-error" role="alert">{{ fieldErrors.inviteCode }}</span>
    </label>

    <button class="btn btn-primary push" type="submit" :disabled="!canSubmit">
      {{ busy ? '请稍候…' : (isRegister ? '注册并开始' : '登录') }}
    </button>
  </form>

  <p v-if="error" class="feedback" role="alert">{{ error }}</p>
  <p class="mode">账号仅用于内部测试，数据保存在本项目管理员的数据库中。</p>
</template>
