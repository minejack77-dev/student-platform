import test from "node:test";
import assert from "node:assert/strict";
import { taskCount, pieceCount, passStatus } from "../src/utils/winterCopy.js";
import { chapters, noDebtChapter } from "../src/utils/winterStory.js";

test("winter text handles single, few and many tasks", () => {
  assert.equal(taskCount(1, "ru"), "1 задание");
  assert.equal(taskCount(2, "ru"), "2 задания");
  assert.equal(taskCount(5, "ru"), "5 заданий");
  assert.equal(taskCount(11, "ru", true), "11 тестов");
  assert.equal(taskCount(21, "ru", true), "21 тест");
  assert.equal(taskCount(1, "en", true), "1 test");
  assert.equal(taskCount(20, "en", true), "20 tests");
  assert.equal(pieceCount(0,1,"ru"), "0 из 1 детали");
  assert.equal(pieceCount(5,8,"ru"), "5 из 8 деталей");
  assert.equal(pieceCount(1,1,"en"), "1 of 1 piece");
});

test("completion and preliminary result are distinct", () => {
  assert.equal(passStatus(14,16,"active","ru"),"До зачёта: 2 задания");
  assert.equal(passStatus(17,16,"active","ru"),"Минимум для зачёта выполнен");
  assert.equal(passStatus(17,16,"closed","ru"),"Дисциплина сдана");
  assert.equal(passStatus(14,16,"closed","en"),"Course not passed");
});

test("all story chapters are bilingual and no-debt gift is distinct", () => {
  assert.equal(chapters.length, 5);
  for (const chapter of [...chapters,noDebtChapter]) {
    for (const lang of ["ru","en"]) {
      assert.ok(chapter.title[lang].length>0);
      assert.ok(chapter.body[lang].includes("\n"));
    }
  }
  assert.match(chapters[0].body.ru,/Мо́рок/);
  assert.match(chapters[0].body.en,/Morok, the Gloom/);
  assert.match(noDebtChapter.body.ru,/за работу в течение семестра/);
});
