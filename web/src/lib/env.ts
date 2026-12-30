/** Read while the server runs, not while it's built, so one image works everywhere. */
export const env = {
  /** Where this server finds the API. */
  get apiUrl() {
    return process.env.API_URL ?? "http://localhost:8000";
  },
  /** Where browsers open their live connection. */
  get liveUrl() {
    return process.env.LIVE_URL ?? "ws://localhost:8001/ws/live/";
  },
};
