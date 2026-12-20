import manifest from "./radio_player/media_manifest.json";

const assets = new Set(
  Object.entries(manifest).flatMap(([channel, tracks]) => [
    `${channel}.png`,
    `${channel}-equalizer.png`,
    ...tracks.map((track) => track.path),
  ]),
);

function notFound() {
  return new Response("Not Found", { status: 404 });
}

const audioCors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
  "Access-Control-Allow-Headers": "Range, If-Range",
  "Access-Control-Expose-Headers": "Accept-Ranges, Content-Range",
};

export default {
  async fetch(request, env) {
    let key;
    try {
      key = decodeURIComponent(new URL(request.url).pathname.slice(1));
    } catch {
      return notFound();
    }
    if (!assets.has(key)) return notFound();

    const isAudio = key.endsWith(".mp3");
    if (isAudio && request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: audioCors });
    }
    if (request.method !== "GET" && request.method !== "HEAD") {
      const allow = isAudio ? "GET, HEAD, OPTIONS" : "GET, HEAD";
      return new Response("Method Not Allowed", { status: 405, headers: { Allow: allow } });
    }

    const head = request.method === "HEAD";
    let object;
    try {
      object = head
        ? await env.RADIO_MEDIA.head(key)
        : await env.RADIO_MEDIA.get(key, { range: request.headers.has("If-Range") ? undefined : request.headers });
    } catch (error) {
      if (!String(error.message).endsWith("(10039)")) throw error;
      const metadata = await env.RADIO_MEDIA.head(key);
      if (!metadata) return notFound();
      return new Response(null, {
        status: 416,
        headers: {
          ...(isAudio ? audioCors : {}),
          "Content-Range": `bytes */${metadata.size}`,
          "Accept-Ranges": "bytes",
        },
      });
    }
    if (!object) return notFound();

    const headers = new Headers();
    object.writeHttpMetadata(headers);
    if (isAudio) {
      for (const [name, value] of Object.entries(audioCors)) headers.set(name, value);
    }
    headers.set("Content-Type", isAudio ? "audio/mpeg" : "image/png");
    headers.set("Cache-Control", "public, max-age=300");
    headers.set("ETag", object.httpEtag);
    headers.set("Accept-Ranges", "bytes");
    headers.set("X-Content-Type-Options", "nosniff");
    const range = object.range;
    if (!head && range && range.length > 0 && range.length < object.size) {
      headers.set("Content-Range", `bytes ${range.offset}-${range.offset + range.length - 1}/${object.size}`);
      headers.set("Content-Length", String(range.length));
      return new Response(object.body, { status: 206, headers });
    }
    headers.set("Content-Length", String(object.size));
    return new Response(head ? null : object.body, { headers });
  },
};
