/** Is this server running? It doesn't ask the API, which has checks of its own. */
export function GET(): Response {
  return new Response("ok");
}
