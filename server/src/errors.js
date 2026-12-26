// An expected error with a message that is safe to show to the visitor. Everything else becomes a plain "500".
export class AppError extends Error {
  constructor(status, code, message, headers = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.headers = headers;
  }
}
