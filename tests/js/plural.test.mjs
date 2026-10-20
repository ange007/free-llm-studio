// node --test tests/js/plural.test.mjs
//
// panel.js `t()`: the Ukrainian plural mark `{n|one|few|many}` (live review 3 leftovers: "1 живих", "2 знахідок", "ще 4 файлів").
import test from "node:test";
import assert from "node:assert/strict";
import { loadPanel } from "./load_panel.mjs";

const { DICT, t } = loadPanel();

test("the form follows the number: 1, 2-4, and the rest, with 11-14 and 21 right", () => {
  DICT.uk.x_files = "{n} {n|файл|файли|файлів}";
  const said = n => t("x_files", {n});
  assert.equal(said(0), "0 файлів");
  assert.equal(said(1), "1 файл");
  assert.equal(said(2), "2 файли");
  assert.equal(said(4), "4 файли");
  assert.equal(said(5), "5 файлів");
  assert.equal(said(11), "11 файлів");
  assert.equal(said(12), "12 файлів");
  assert.equal(said(14), "14 файлів");
  assert.equal(said(21), "21 файл");
  assert.equal(said(22), "22 файли");
  assert.equal(said(25), "25 файлів");
  assert.equal(said(111), "111 файлів");
});

test("a text with no mark, or no vars, is left alone", () => {
  DICT.uk.x_plain = "ще {n} файлів";
  assert.equal(t("x_plain", {n: 3}), "ще 3 файлів");
  DICT.uk.x_marked = "{n|а|б|в}";
  assert.equal(t("x_marked"), "{n|а|б|в}");
});

test("the panel's own words use the mark where a count has a noun", () => {
  assert.equal(t("st_deciding"), "виконую рішення");
  assert.equal(t("uSec"), " с");
});
