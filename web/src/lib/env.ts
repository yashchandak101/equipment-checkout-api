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
  /** Where other AI programs connect. It's the same server as the live one. */
  get mcpUrl() {
    return new URL("/mcp", this.liveUrl.replace(/^ws/, "http")).href;
  },
  /** Where browsers upload and load photos. */
  get photosUrl() {
    return process.env.PHOTOS_URL ?? "http://localhost:8333";
  },
  /**
   * Pictures of streets for the map, such as https://tiles.example.com/{z}/{x}/{y}.png, and who
   * made them. Without this, the map is a plain wall.
   */
  get streets() {
    const url = process.env.MAP_TILES_URL;
    return url ? { url, credit: process.env.MAP_TILES_CREDIT ?? "" } : null;
  },
  /** This app's own address, for links on printed labels. */
  get webUrl() {
    return (process.env.WEB_URL ?? "http://localhost:3000").replace(/\/$/, "");
  },
};
