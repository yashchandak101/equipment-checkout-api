/**
 * Runs a task once at a time. Asking again while it runs means one more run after it, because
 * the current one may have already passed the part that you care about.
 */
export function oneAtATime(task: () => Promise<void>): () => Promise<void> {
  let running: Promise<void> | null = null;
  let isAskedAgain = false;
  const run = async () => {
    try {
      while (isAskedAgain) {
        isAskedAgain = false;
        await task();
      }
    } finally {
      running = null;
    }
  };
  return () => {
    isAskedAgain = true;
    running ??= run();
    return running;
  };
}
