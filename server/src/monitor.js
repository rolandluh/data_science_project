// Monitoring with healthchecks.io: we report "I am alive" every 5 minutes. If the reports stop, healthchecks.io sends
// an email. That also works when the whole server is down, which a check inside the server could never report.
import { log } from "./log.js";

const EVERY_MS = 5 * 60 * 1000;

export async function reportHealth(url, healthy, send = fetch) {
  try {
    const response = await send(healthy ? url : `${url}/fail`, { method: "POST", signal: AbortSignal.timeout(10_000) });
    if (!response.ok) log("warn", "healthcheck_ping_failed", { status: response.status });
  } catch (error) {
    log("warn", "healthcheck_ping_failed", { message: error.message }); // monitoring must never stop the server
  }
}

export function startMonitor(url, isHealthy) {
  if (!url) return;
  reportHealth(url, isHealthy());
  setInterval(() => reportHealth(url, isHealthy()), EVERY_MS).unref();
}
