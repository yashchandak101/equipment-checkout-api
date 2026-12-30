/** Read while the server runs, not while it's built, so one image works everywhere. */
export const env = {
  /** Where this server finds the API. */
  get apiUrl() {
    return process.env.API_URL ?? "http://localhost:8000";
  },
  /** Where phones find the API. */
  get publicApiUrl() {
    return process.env.PUBLIC_API_URL ?? "http://localhost:8000";
  },
  /** Where browsers open their live connection. */
  get liveUrl() {
    return process.env.LIVE_URL ?? "ws://localhost:8001/ws/live/";
  },
  /** Where browsers upload and load photos. */
  get photosUrl() {
    return process.env.PHOTOS_URL ?? "http://localhost:9000";
  },
  /** This app's own address, for links on printed labels. */
  get webUrl() {
    return (process.env.WEB_URL ?? "http://localhost:3000").replace(/\/$/, "");
  },
};
