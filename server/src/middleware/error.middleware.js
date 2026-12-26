// Global error handling: every error of every route ends here and gets the same answer format.
import { randomUUID } from "node:crypto";

import { AppError } from "../errors.js";
import { log } from "../log.js";

export function notFound(req) {
  throw new AppError(404, "not_found", `There is nothing at ${req.baseUrl}${req.path}`);
}

// eslint-disable-next-line no-unused-vars -- Express recognises an error handler by its four parameters
export function errorHandler(error, req, res, next) {
  const known = toAppError(error);
  const requestId = randomUUID();
  if (known.status >= 500) log("error", "request_failed", { requestId, method: req.method, path: req.baseUrl + req.path, stack: error?.stack ?? String(error) });
  if (res.headersSent) return res.destroy(); // half of a file is already out: end the connection
  res.status(known.status).set(known.headers).json({ error: { code: known.code, message: known.message, requestId } });
}

function toAppError(error) {
  if (error instanceof AppError) return error;
  // Errors of Express itself, such as broken JSON (400), a body that is too large (413) or a bad address (400)
  if (error?.status >= 400 && error.status < 500) return new AppError(error.status, "bad_request", "The request could not be read.");
  return new AppError(500, "server_error", "Something went wrong on our side. Please try again.");
}
