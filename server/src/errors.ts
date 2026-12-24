/** A problem that the agent should read as it is. Anything else is a bug or a system error. */
export class UseAppError extends Error {
  /** A path in the project that the message is about. A stranger chose it, so it is not part of the message. */
  readonly path: string | undefined;

  constructor(message: string, path?: string) {
    super(message);
    this.path = path;
  }
}
