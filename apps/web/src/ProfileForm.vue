<script setup>
import { ref } from 'vue'

const props = defineProps({
  profile: Object,
  remembered: Boolean,
  displayName: String,
  saving: Boolean,
})
const emit = defineEmits(['save', 'cancel'])
const ages = ['49 岁及以下', '50–59 岁', '60–69 岁', '70–79 岁', '80 岁及以上']
const genders = ['女', '男', '其他', '不愿透露']
const interests = ['种花', '做饭', '跳舞', '散步', '读书', '旅行', '摄影', '钓鱼']
const ageRange = ref(props.profile?.ageRange ?? '')
const gender = ref(props.profile?.gender ?? '')
const hobbies = ref([...(props.profile?.hobbies ?? [])])
const occupation = ref(props.profile?.occupation ?? '')
const city = ref(props.profile?.city ?? '')
const nickname = ref(props.displayName ?? '')
const remember = ref(props.remembered)

function save() {
  if (!ageRange.value || !gender.value) return
  emit('save', {
    ageRange: ageRange.value,
    gender: gender.value,
    hobbies: [...hobbies.value],
    occupation: occupation.value.trim() || null,
    city: city.value.trim() || null,
  }, remember.value, nickname.value.trim())
}
</script>

<template>
  <form class="card form-panel profile-form" @submit.prevent="save">
    <label>昵称
      <input v-model="nickname" maxlength="60" placeholder="1–60 个字符，将显示在“我的”和社区" required>
    </label>
    <div class="profile-text-grid">
      <label>职业（可选）
        <input v-model="occupation" maxlength="40" placeholder="例如：退休教师、社区志愿者">
      </label>
      <label>居住城市（可选）
        <input v-model="city" maxlength="40" placeholder="例如：杭州">
      </label>
    </div>
    <fieldset>
      <legend>您的年龄段</legend>
      <div class="profile-options">
        <label v-for="age in ages" :key="age">
          <input v-model="ageRange" type="radio" name="age" :value="age" required>
          {{ age }}
        </label>
      </div>
    </fieldset>
    <fieldset>
      <legend>您的性别</legend>
      <div class="profile-options">
        <label v-for="item in genders" :key="item">
          <input v-model="gender" type="radio" name="gender" :value="item" required>
          {{ item }}
        </label>
      </div>
    </fieldset>
    <fieldset>
      <legend>您的爱好 <span class="hint-text">（可不选或多选）</span></legend>
      <div class="profile-options">
        <label v-for="hobby in interests" :key="hobby">
          <input v-model="hobbies" type="checkbox" :value="hobby">
          {{ hobby }}
        </label>
      </div>
    </fieldset>
    <label class="remember-profile">
      <input v-model="remember" type="checkbox">
      在这台设备上记住我的资料
    </label>
    <div class="action-row">
      <button v-if="profile" class="btn btn-ghost" type="button" :disabled="saving" @click="emit('cancel')">取消修改</button>
      <button class="btn btn-primary push" type="submit" :disabled="saving">{{ saving ? '正在保存…' : (profile ? '保存资料' : '开始讲故事') }}</button>
    </div>
  </form>
</template>
