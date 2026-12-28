// The bookmarked sites. With an account they are kept on the login server (server/src/routes/saved.routes.js), otherwise in
// this browser. Sites saved before the login move into the account.
// A site is saved by its place and type, not only by its number: a data refresh numbers the candidates again.
import { toast } from "./status.js";
import { storage } from "./util.js";

const URL_SAVED = "/auth/saved";
const KEY = "savedSites";
export const MAX_SAVED = 100; // the same number as in server/src/validate.js
const SAVE_DELAY_MS = 400; // several quick changes are sent together

export const keyOf = (site) => `${site.type}|${site.lat}|${site.lon}`;

// Both lists together; for a site in both, the first list wins
export function mergeSites(first, second) {
  const merged = new Map();
  for (const site of [...first, ...second]) if (!merged.has(keyOf(site))) merged.set(keyOf(site), site);
  return [...merged.values()].slice(0, MAX_SAVED);
}

let sites = []; // { id, lat, lon, type, points: number set by hand or null, on: part of the combination }
let account = false;
let timer = null;
let unsaved = false; // a change has not reached the server yet
let listener = () => {};

export const savedSites = () => sites;
export const inAccount = () => account;
export const findSaved = (site) => sites.find((x) => keyOf(x) === keyOf(site));

function fromBrowser() {
  try {
    const list = JSON.parse(storage.get(KEY, "[]"));
    return list.filter((x) => Number.isInteger(x.id) && Number.isFinite(x.lat) && Number.isFinite(x.lon) && ["AC", "DC"].includes(x.type))
      .map(({ id, lat, lon, type, points, on }) => ({ id, lat, lon, type, points: Number.isInteger(points) ? points : null, on: on !== false }));
  } catch {
    return [];
  }
}

async function request(options) {
  const response = await fetch(URL_SAVED, options);
  if (response.ok) return response;
  throw new Error(response.status === 401 ? "You are logged out, please log in again." : `HTTP ${response.status}`);
}

async function send(keepalive = false) {
  clearTimeout(timer);
  timer = null;
  const list = sites;
  try {
    await request({ method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ sites: list }), keepalive });
    if (list === sites) unsaved = false;
    return true;
  } catch (error) {
    console.error("Saving the sites failed", error);
    toast(`This change to your sites was not saved in your account. ${error.message}`);
    return false;
  }
}

function change(next) {
  sites = next;
  if (account) {
    unsaved = true;
    clearTimeout(timer);
    timer = setTimeout(send, SAVE_DELAY_MS);
  } else {
    storage.set(KEY, JSON.stringify(sites));
  }
  listener();
}

/** Saves the site or removes it. Returns true if it is saved now. */
export function toggleSaved(site) {
  if (findSaved(site)) {
    change(sites.filter((x) => keyOf(x) !== keyOf(site)));
    return false;
  }
  if (sites.length >= MAX_SAVED) {
    toast(`You can save at most ${MAX_SAVED} sites. Remove one first.`);
    return false;
  }
  change([...sites, site]);
  return true;
}

export function updateSaved(site, values) {
  if (findSaved(site)) change(sites.map((x) => (keyOf(x) === keyOf(site) ? { ...x, ...values } : x)));
}

/** Points the saved sites to the current data; nothing is written until the next change. */
export function relinkSaved(find) {
  sites = mergeSites(sites.map((site) => ({ ...site, ...find(site) })), []);
}

async function fromAccount() {
  return (await (await request()).json()).sites;
}

/** user: answer of /auth/me, or null without login server. onChange runs after every change of the list. */
export async function initSaved(user, onChange) {
  listener = onChange;
  sites = fromBrowser();
  if (user && !user.guest) {
    try {
      const kept = await fromAccount();
      const added = sites;
      sites = mergeSites(kept, added);
      account = true;
      if (added.length && (await send())) storage.remove(KEY); // from now on only in the account
    } catch (error) {
      console.error("Loading the saved sites failed", error);
      toast("The saved sites of your account could not be loaded. Sites you save now stay in this browser until the next login.");
    }
  }
  listener();
  // Another tab or device may have changed the list
  document.addEventListener("visibilitychange", async () => {
    if (document.visibilityState === "hidden") {
      if (timer) send(true);
      return;
    }
    if (unsaved) return;
    try {
      const before = sites;
      const latest = account ? await fromAccount() : fromBrowser();
      if (sites !== before) return; // changed here in the meantime
      sites = latest;
      listener();
    } catch (error) {
      console.error("Reading the saved sites again failed", error); // the list on the page stays as it is
    }
  });
}
