import * as BackgroundTask from "expo-background-task";
import * as TaskManager from "expo-task-manager";
import { accounts } from "./account";

const SEND_CHANGES = "send-changes";

/**
 * Someone takes a camera in a basement without internet and puts the phone away. This sends it
 * later, without them opening the app again. The phone decides when, at most every 15 minutes.
 */
TaskManager.defineTask(SEND_CHANGES, async () => {
  await accounts.restore();
  await accounts.current().kitroom?.sync();
  return BackgroundTask.BackgroundTaskResult.Success;
});

export async function sendInBackground(): Promise<void> {
  if ((await BackgroundTask.getStatusAsync()) === BackgroundTask.BackgroundTaskStatus.Available) {
    await BackgroundTask.registerTaskAsync(SEND_CHANGES, { minimumInterval: 15 });
  }
}
