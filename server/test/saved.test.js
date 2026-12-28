// The bookmarked sites: every account sees only its own list, and nothing else can be stored
import assert from "node:assert/strict";
import { test } from "node:test";

import { cookieOf, PERSON, start } from "./helpers.js";

const SITE = { id: 7, lat: 48.53521, lon: 9.28412, type: "DC", points: null, on: true };

async function open() {
  const { call, post, db } = await start();
  const save = (cookie, body, headers) =>
    call("/auth/saved", { cookie, method: "PUT", body: JSON.stringify(body), headers: { "Content-Type": "application/json", ...headers } });
  const read = async (cookie) => (await (await call("/auth/saved", { cookie })).json()).sites;
  return { call, post, db, save, read };
}

test("an account keeps its own list, also after a new login", async () => {
  const { post, save, read } = await open();
  const ada = cookieOf(await post("/auth/register", PERSON));
  const bob = cookieOf(await post("/auth/register", { ...PERSON, name: "Bob", email: "bob@example.org" }));
  assert.deepEqual(await read(ada), []);
  assert.equal((await save(ada, { sites: [SITE, { ...SITE, type: "AC", points: 4, on: false }] })).status, 204);
  assert.deepEqual(await read(cookieOf(await post("/auth/login", PERSON))), [SITE, { ...SITE, type: "AC", points: 4, on: false }]);
  assert.deepEqual(await read(bob), []);
  await save(ada, { sites: [] });
  assert.deepEqual(await read(ada), []);
});

test("guests, visitors without login and other websites cannot use it", async () => {
  const { call, post, save } = await open();
  assert.equal((await call("/auth/saved")).status, 401);
  const guest = cookieOf(await post("/auth/guest"));
  assert.equal((await call("/auth/saved", { cookie: guest })).status, 403);
  assert.equal((await save(guest, { sites: [SITE] })).status, 403);
  const ada = cookieOf(await post("/auth/register", PERSON));
  assert.equal((await save(ada, { sites: [SITE] }, { "Sec-Fetch-Site": "cross-site" })).status, 403);
});

test("wrong lists are refused and unknown fields are dropped", async () => {
  const { post, save, read } = await open();
  const ada = cookieOf(await post("/auth/register", PERSON));
  const wrong = [undefined, "x", Array(101).fill(SITE), [null], [{}], [{ ...SITE, id: "7" }], [{ ...SITE, lat: 12 }], [{ ...SITE, lon: "9" }],
    [{ ...SITE, type: "XX" }], [{ ...SITE, points: 0 }], [{ ...SITE, points: 2.5 }], [{ ...SITE, on: 1 }]];
  for (const sites of wrong) assert.equal((await save(ada, { sites })).status, 400, JSON.stringify(sites)?.slice(0, 60));
  assert.deepEqual(await read(ada), []);
  await save(ada, { sites: [{ ...SITE, note: "<script>" }] });
  assert.deepEqual(await read(ada), [SITE]);
  assert.equal((await save(ada, { sites: Array(100).fill(SITE) })).status, 204, "a full list fits the size limit");
});

test("deleting the account deletes the list, so the next account with that number starts empty", async () => {
  const { post, save, read, db } = await open();
  const ada = cookieOf(await post("/auth/register", PERSON));
  await save(ada, { sites: [SITE] });
  const { id } = db.userByEmail(PERSON.email);
  assert.equal((await post("/auth/delete", { password: PERSON.password }, { cookie: ada })).status, 200);
  const next = cookieOf(await post("/auth/register", PERSON));
  assert.equal(db.userByEmail(PERSON.email).id, id);
  assert.deepEqual(await read(next), []);
});
