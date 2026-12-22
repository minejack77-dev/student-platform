import axios from "axios";
import { ref } from "vue";

const files = import.meta.glob("../assets/winter/*.webp", { eager: true, query: "?url", import: "default" });
export const treeArt = files["../assets/winter/tree.webp"];
export const storyArt = files["../assets/winter/story.webp"];
export const ornamentArt = (index) => files[`../assets/winter/ornament-${Number(index) % 9}.webp`];
export const ornamentStyle = (index) => {
  const variant = Math.floor(Number(index) / 9);
  return { filter: `hue-rotate(${variant * 29 % 360}deg) saturate(${1 + (variant % 3) * .1}) brightness(${1 - (variant % 4) * .035})` };
};
export const lastWinterSuccess = ref(null);
const base = "/api/winter/";
export const winterApi = {
  async get(path) { return (await axios.get(base + path)).data; },
  async post(path, payload) { return (await axios.post(base + path, payload)).data; },
  async patch(path, payload) { return (await axios.patch(base + path, payload)).data; },
};
export const statusLabel = (phase, tr) => ({
  scheduled: tr("Запланировано", "Scheduled"), pending: tr("Ожидает запуска", "Waiting to open"),
  active: tr("Идёт событие", "Active"), closed: tr("Завершено", "Closed"),
}[phase] || phase);
export function winterError(error, tr) {
  const code = error.response?.data?.code;
  const codes = {
    event_closed: ["Событие завершилось или ещё не началось.", "The event is closed or has not opened yet."],
    attempt_limit: ["Попытки закончились.", "No attempts remaining."],
    unlimited_attempts: ["В этом событии число попыток не ограничено.", "Attempts are unlimited in this event."],
    no_outstanding_tasks: ["У студента нет несданных заданий.", "This student has no outstanding tasks."],
    invalid_extra_attempts: ["Укажите от 1 до 100 дополнительных попыток.", "Enter between 1 and 100 extra attempts."],
    already_restored: ["Это задание уже сдано.", "You have already passed this task."],
    slot_taken: ["Место уже заняли. Выбери другое.", "That place has just been taken. Choose another one."],
    ornament_incomplete: ["Сначала собери игрушку.", "Complete your ornament first."],
    already_mounted: ["Игрушка уже на ёлке.", "Your ornament is already on the tree."],
    overlapping_event: ["В выбранной группе уже есть событие с пересекающимися датами.", "An event already overlaps these dates for this group."],
    preview_has_issues: ["Проверьте задания и условия зачёта.", "Check the tasks and pass requirements."],
    insufficient_questions: ["В задании недостаточно вопросов.", "There are not enough questions in the task."],
    invalid_history: ["Проверьте даты назначенных заданий.", "Check the assignment dates."],
    history_must_precede_event: ["Последнее задание должно быть назначено до дня начала события.", "The last assignment must be scheduled before the event opens."],
    invalid_event_deadline: ["Окончание должно быть позже начала события и текущего времени.", "The deadline must be after the event start and the current time."],
    invalid_event_dates: ["Проверьте даты открытия и окончания.", "Check the opening and closing dates."],
    event_too_long: ["Событие может длиться не более 90 дней.", "Events may last up to 90 days."],
    confirm_unanswered: ["Остались вопросы без ответа.", "Some questions have not been answered."],
    invalid_answers: ["Проверь ответы и попробуй снова.", "Check your answers and try again."],
  };
  return codes[code] ? tr(...codes[code]) : tr("Не удалось выполнить действие. Попробуйте ещё раз.", "Unable to complete the action. Try again.");
}
export function slotCoordinates(count) {
  if (count <= 0) return [];
  // For small groups, spread positions across the entire fir. Larger groups
  // receive more rows rather than a fixed set of 22 hard-coded slots.
  const rowCount = count <= 4 ? count : Math.max(3, Math.ceil(Math.sqrt(count * 1.75)));
  const weights = Array.from({ length: rowCount }, (_, r) => 1 + r * .72);
  const slots = weights.map(() => 1);
  let left = count - rowCount;
  while (left > 0) {
    let best = 0;
    for (let i = 1; i < rowCount; i++) if (weights[i] / slots[i] > weights[best] / slots[best]) best = i;
    slots[best]++; left--;
  }
  const result = [];
  slots.forEach((n, r) => {
    const y = rowCount === 1 ? 48 : 17 + r * 60 / (rowCount - 1);
    const span = Math.min(72, 8 + (y - 17) * 1.05);
    for (let i = 0; i < n; i++) result.push({ x: n === 1 ? 50 + (r % 2 ? -4 : 0) : 50 - span/2 + i * span/(n - 1), y });
  });
  return result.slice(0, count);
}
