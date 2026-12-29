import { test } from "node:test";
import assert from "node:assert/strict";
import { reusable, shareAlikeOk } from "../../docs/js/portraits.js";

test("only licences a CC BY-NC-SA card can carry are reusable", () => {
  for (const ok of ["cc0", "pd", "pd-old", "pd-usgov", "cc-by-2.0", "cc-by-4.0", "CC-BY-3.0"]) {
    assert.equal(reusable(ok), true, ok);
  }
  for (const no of ["cc-by-sa-4.0", "cc-by-sa-3.0-de", "cc-by-nc-2.0", "cc-by-nd-2.0",
    "gfdl", "", null, undefined, "fal"]) {
    assert.equal(reusable(no), false, String(no));
  }
});

test("share-alike is a separate, opt-in licence check", () => {
  assert.equal(shareAlikeOk("cc-by-sa-4.0"), true);
  assert.equal(shareAlikeOk("CC-BY-SA-3.0-de"), true);
  for (const no of ["cc-by-4.0", "cc0", "cc-by-nc-sa-4.0", "", null]) {
    assert.equal(shareAlikeOk(no), false, String(no));
  }
});
