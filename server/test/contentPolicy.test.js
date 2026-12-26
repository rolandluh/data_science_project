import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { PAGE_POLICY } from "../src/contentPolicy.js";

const project = fileURLToPath(new URL("../../", import.meta.url));

test("the hosted web server sends the same browser rules", () => {
  const caddyfile = readFileSync(path.join(project, "deploy", "Caddyfile"), "utf8");
  assert.ok(caddyfile.includes(`header Content-Security-Policy "${PAGE_POLICY}"`));
});

test("everything the pages load from outside is allowed, and no script is written into a page", () => {
  let checked = 0;
  for (const folder of ["app", "explorer", "mockup"]) {
    for (const name of readdirSync(path.join(project, folder), { recursive: true })) {
      if (!/\.(html|js|css)$/.test(name)) continue;
      const file = `${folder}/${name}`;
      const text = readFileSync(path.join(project, file), "utf8");
      for (const [, library] of text.matchAll(/(https:\/\/unpkg\.com\/[^/"']+\/)/g)) {
        assert.ok(PAGE_POLICY.includes(library), `${file} loads ${library}`);
        checked++;
      }
      if (name.endsWith(".html")) {
        assert.doesNotMatch(text, /<script(?![^>]*\ssrc=)[^>]*>/, `${file} has a script inside the page`);
        assert.doesNotMatch(text, /<[^>]+\son\w+=/, `${file} has an on...= attribute`);
      }
    }
  }
  assert.ok(checked > 5);
});
