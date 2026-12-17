<script setup>
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import QuestionImageGallery from "@/components/QuestionImageGallery.vue";

const props = defineProps({
  form: {
    type: Object,
    required: true,
  },
  questionTypes: {
    type: Array,
    required: true,
  },
  isMatching: {
    type: Boolean,
    required: true,
  },
  isSingleChoice: {
    type: Boolean,
    required: true,
  },
  isSaving: {
    type: Boolean,
    default: false,
  },
  canSave: {
    type: Boolean,
    default: true,
  },
  error: {
    type: String,
    default: "",
  },
  success: {
    type: String,
    default: "",
  },
  saveLabel: {
    type: String,
    required: true,
  },
});

const emit = defineEmits([
  "question-type-change",
  "add-choice",
  "remove-choice",
  "set-choice-correct",
  "add-matching-pair",
  "remove-matching-pair",
  "add-images",
  "remove-pending-image",
  "remove-saved-image",
  "save",
  "cancel",
]);

const { t } = useI18n();
const imageInputRef = ref(null);
const editorImages = computed(() => [
  ...props.form.images.map((image) => ({ ...image, source: "saved" })),
  ...props.form.pending_images.map((image, index) => ({
    id: `pending-${index}-${image.preview_url}`,
    image: image.preview_url,
    original_name: image.file.name,
    source: "pending",
    pending_index: index,
  })),
]);

const openImagePicker = () => {
  if (imageInputRef.value) {
    imageInputRef.value.value = "";
    imageInputRef.value.click();
  }
};

const onImageFilesSelected = (event) => {
  emit("add-images", Array.from(event.target.files ?? []));
  event.target.value = "";
};

const removeImage = (image) => {
  if (image.source === "pending") {
    emit("remove-pending-image", image.pending_index);
  } else {
    emit("remove-saved-image", image.id);
  }
};
</script>

<template>
  <fieldset class="question-editor" :disabled="isSaving" :aria-busy="isSaving">
    <legend class="visually-hidden">{{ t('common.question') }}</legend>
    <div class="editor-grid">
      <label>
        <span class="form-label">{{ t("topicDetail.questionType") }}</span>
        <select
          v-model="form.question_type"
          class="form-select"
          :disabled="isSaving"
          @change="emit('question-type-change')"
        >
          <option v-for="type in questionTypes" :key="type.value" :value="type.value">
            {{ type.label }}
          </option>
        </select>
      </label>
    </div>

    <div>
      <label class="form-label" :for="`question-text-${form.id || 'new'}`">{{ t("common.question") }}</label>
      <textarea
        v-model="form.text"
        :id="`question-text-${form.id || 'new'}`"
        :aria-describedby="error ? `question-error-${form.id || 'new'}` : undefined"
        class="form-control"
        rows="3"
        :placeholder="t('topicDetail.questionTextPlaceholder')"
      />
    </div>

    <div>
      <label class="form-label" :for="`question-instruction-${form.id || 'new'}`">{{ t("topicDetail.instruction") }}</label>
      <textarea
        v-model="form.instruction"
        :id="`question-instruction-${form.id || 'new'}`"
        class="form-control"
        rows="2"
        :placeholder="t('common.optional')"
      />
    </div>

    <div class="question-image-editor">
      <div class="question-image-editor-head">
        <h3 class="task-subsection-title">{{ t("topicDetail.questionImages") }}</h3>
        <button
          class="btn btn-outline-primary btn-sm"
          type="button"
          :disabled="isSaving"
          @click="openImagePicker"
        >
          {{ t("topicDetail.addImages") }}
        </button>
        <input
          ref="imageInputRef"
          class="question-image-input"
          type="file"
          accept="image/jpeg,image/png,image/webp,image/gif"
          multiple
          @change="onImageFilesSelected"
        />
      </div>

      <QuestionImageGallery
        v-if="editorImages.length"
        :images="editorImages"
        :disabled="isSaving"
        compact
        removable
        @remove="removeImage"
      />
    </div>

    <div v-if="!isMatching" class="answer-editor">
      <div class="answer-editor-head">
        <h3 class="task-subsection-title">{{ t("topicDetail.answerOptions") }}</h3>
        <button class="btn btn-outline-primary btn-sm" type="button" @click="emit('add-choice')">
          {{ t("topicDetail.addOption") }}
        </button>
      </div>

      <p v-if="isSingleChoice">{{ t("ux.chooseCorrectSingle") }}</p><p v-else>{{ t("ux.chooseCorrect") }}</p>
      <div class="choice-editor-list">
        <div
          v-for="(choice, index) in form.choices"
          :key="index"
          class="choice-editor-row"
        >
          <label class="correct-choice-label"><input
            :type="isSingleChoice ? 'radio' : 'checkbox'"
            :name="`correct-choice-${form.id || 'new'}`"
            :aria-label="t('ux.correctOption', { number: index + 1 })"
            :checked="choice.is_correct"
            class="form-check-input"
            @change="emit('set-choice-correct', index, $event.target.checked)"
          /><span>{{ t("ux.correctShort") }}</span></label>
          <label class="choice-field"><span>{{ t('ux.option', {number: index + 1}) }}</span><textarea
            v-model="choice.text"
            :aria-label="t('ux.option', {number: index + 1})"
            class="form-control"
            rows="1"
            :placeholder="t('topicDetail.optionPlaceholder', { number: index + 1 })"
          /></label>
          <button
            class="ghost-danger-btn"
            type="button"
            :disabled="form.choices.length <= 2"
            @click="emit('remove-choice', index)"
          >
            {{ t("common.remove") }}
          </button>
        </div>
      </div>
    </div>

    <div v-else class="answer-editor">
      <div class="answer-editor-head">
        <h3 class="task-subsection-title">{{ t("topicDetail.matchingPairs") }}</h3>
        <button class="btn btn-outline-primary btn-sm" type="button" @click="emit('add-matching-pair')">
          {{ t("topicDetail.addPair") }}
        </button>
      </div>

      <div class="matching-editor-head">
        <span>{{ t("topicDetail.leftColumn") }}</span>
        <span>{{ t("topicDetail.rightColumn") }}</span>
      </div>
      <div class="matching-editor-list">
        <div
          v-for="(pair, index) in form.matching_pairs"
          :key="index"
          class="matching-editor-row"
        >
          <label class="matching-field"><span>{{ t('ux.left', {number: index + 1}) }}</span><textarea
            v-model="pair.left_content"
            :aria-label="t('ux.left', {number: index + 1})"
            class="form-control"
            rows="2"
            :placeholder="t('topicDetail.leftPlaceholder', { number: index + 1 })"
          /></label>
          <label class="matching-field"><span>{{ t('ux.right', {number: index + 1}) }}</span><textarea
            v-model="pair.right_content"
            :aria-label="t('ux.right', {number: index + 1})"
            class="form-control"
            rows="2"
            :placeholder="t('topicDetail.rightPlaceholder', { number: index + 1 })"
          /></label>
          <button
            class="ghost-danger-btn"
            type="button"
            :disabled="form.matching_pairs.length <= 2"
            @click="emit('remove-matching-pair', index)"
          >
            {{ t("common.remove") }}
          </button>
        </div>
      </div>
    </div>

    <div v-if="error" :id="`question-error-${form.id || 'new'}`" class="alert alert-danger" role="alert">{{ error }}</div>
    <div v-if="success" class="alert alert-success" role="status">{{ success }}</div>

    <div class="editor-actions">
      <button
        class="btn btn-primary"
        type="button"
        :disabled="isSaving || !canSave"
        @click="emit('save')"
      >
        {{ saveLabel }}
      </button>
      <button class="btn btn-outline-secondary" type="button" @click="emit('cancel')">
        {{ t("common.cancel") }}
      </button>
    </div>
  </fieldset>
</template>

<style scoped src="./QuestionEditorForm.css"></style>
