const russian = new Intl.PluralRules("ru");

export function taskCount(n, locale, tests = false) {
  if (locale === "en") return `${n} ${tests ? "test" : "task"}${n === 1 ? "" : "s"}`;
  const forms = tests ? { one: "тест", few: "теста", many: "тестов" } : { one: "задание", few: "задания", many: "заданий" };
  return `${n} ${forms[russian.select(n)] || forms.many}`;
}

export function pieceCount(restored, total, locale) {
  if (locale === "en") return `${restored} of ${total} ${total === 1 ? "piece" : "pieces"}`;
  return `${restored} из ${total} ${russian.select(total) === "one" ? "детали" : "деталей"}`;
}

export function passStatus(score, threshold, phase, locale) {
  const en = locale === "en";
  if (phase === "closed") return score >= threshold ? (en ? "Course passed" : "Дисциплина сдана") : (en ? "Course not passed" : "Дисциплина не сдана");
  return score >= threshold ? (en ? "Pass mark met" : "Минимум для зачёта выполнен") : (en ? "To pass: " : "До зачёта: ") + taskCount(threshold - score, locale);
}
