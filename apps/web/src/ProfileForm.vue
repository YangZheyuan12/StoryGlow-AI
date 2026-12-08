<script setup>
import { ref } from 'vue'

const props = defineProps({
  profile: Object,
  remembered: Boolean,
})
const emit = defineEmits(['save', 'cancel'])
const ages = ['49 岁及以下', '50–59 岁', '60–69 岁', '70–79 岁', '80 岁及以上']
const genders = ['女', '男', '其他', '不愿透露']
const interests = ['种花', '做饭', '跳舞', '散步', '读书', '旅行', '摄影', '钓鱼']
const ageRange = ref(props.profile?.ageRange ?? '')
const gender = ref(props.profile?.gender ?? '')
const hobbies = ref([...(props.profile?.hobbies ?? [])])
const remember = ref(props.remembered)

function save() {
  if (!ageRange.value || !gender.value) return
  emit('save', { ageRange: ageRange.value, gender: gender.value, hobbies: [...hobbies.value] }, remember.value)
}
</script>

<template>
  <div class="heading">
    <h1>基本信息</h1>
    <p>拾光故事帮您把自己的经历整理成一篇短文。请提供您的基本信息便于我们更准确地梳理</p>
  </div>
  <form class="panel form-panel profile-form" @submit.prevent="save">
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
      <legend>您的爱好 <span class="muted">（可不选或多选）</span></legend>
      <div class="profile-options">
        <label v-for="hobby in interests" :key="hobby">
          <input v-model="hobbies" type="checkbox" :value="hobby">
          {{ hobby }}
        </label>
      </div>
    </fieldset>
    <label class="remember-profile">
      <input v-model="remember" type="checkbox">
      在这台设备上记住
    </label>
    <div class="buttons">
      <button v-if="profile" class="outline" type="button" @click="emit('cancel')">取消</button>
      <button class="primary push" type="submit">{{ profile ? '保存修改' : '开始讲故事' }}</button>
    </div>
  </form>
</template>
