const test = require("node:test");
const assert = require("node:assert");
const { add } = require("../add.js");

test("fixture red: adds wrongly", () => {
  assert.strictEqual(add(2, 2), 5);
});

test("fixture red: adds rightly", () => {
  assert.strictEqual(add(2, 3), 5);
});
