// Fast path only for the constant-frame-rate AVC files produced by the studio.
// Other codecs, variable timing and constrained devices keep the video player
// path. Never treat an incomplete decode as a completed inspection.
export async function colabOneDramaDecode(
  source: URL,
  count: number,
  signal: AbortSignal,
  visit: (frame: VideoFrame, index: number) => void,
) {
  if (
    typeof VideoDecoder === "undefined" ||
    typeof EncodedVideoChunk === "undefined" ||
    count < 1 ||
    count > 24 * 600 ||
    source.origin !== location.origin ||
    !["blob:", "http:", "https:"].includes(source.protocol)
  )
    return false;
  const control = new AbortController();
  const stop = () => control.abort();
  signal.throwIfAborted();
  signal.addEventListener("abort", stop, { once: true });
  let decoder: VideoDecoder | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    const { signal: pending } = control;
    // Avoid reading arbitrary size video into memory. This source is the
    // already authorized same-origin preview or a temporary desktop Blob.
    timer = setTimeout(stop, 12000);
    const response = await fetch(source.href, {
      signal: pending,
      mode: "same-origin",
      redirect: "error",
    });
    const bytes = Number(response.headers.get("Content-Length"));
    if (!response.ok || !(bytes > 0 && bytes <= 128 * 1024 ** 2)) return false;
    const buffer = await response.arrayBuffer();
    if (buffer.byteLength !== bytes) return false;
    const { createFile, Box } = await import("mp4box");
    pending.throwIfAborted();
    const file = createFile();
    file.appendBuffer(Object.assign(buffer, { fileStart: 0 }), true);
    const tracks = file.getInfo().videoTracks;
    const track = tracks[0];
    if (
      tracks.length !== 1 ||
      !track?.codec.startsWith("avc1.") ||
      !track.video ||
      Math.max(track.video.width, track.video.height) > 1080 ||
      track.nb_samples !== count
    )
      return false;
    const samples = file.getTrackSamplesInfo(track.id);
    const entry = samples[0]?.description;
    const avc = entry && "avcC" in entry ? entry.avcC : undefined;
    if (
      !(avc instanceof Box) ||
      avc.type !== "avcC" ||
      avc.start === undefined ||
      avc.hdr_size === undefined ||
      avc.start < 0 ||
      avc.hdr_size < 8 ||
      avc.size <= avc.hdr_size ||
      avc.start + avc.size > bytes ||
      samples.length !== count ||
      !samples[0].is_sync ||
      samples.some(
        (s) =>
          s.duration * 24 !== s.timescale ||
          s.description !== entry ||
          s.offset < 0 ||
          s.size < 1 ||
          s.offset + s.size > bytes,
      )
    )
      return false;
    const config = {
      codec: track.codec,
      description: buffer.slice(avc.start + avc.hdr_size, avc.start + avc.size),
    };
    if (!(await VideoDecoder.isConfigSupported(config)).supported) return false;
    let delivered = 0;
    const first = samples[0].cts;
    let failed = false;
    decoder = new VideoDecoder({
      output(frame) {
        try {
          if (failed || pending.aborted) return;
          if (Math.abs(frame.timestamp - (delivered * 1e6) / 24) > 2) {
            failed = true;
            return;
          }
          visit(frame, delivered++);
        } catch {
          failed = true;
        } finally {
          frame.close();
        }
      },
      error: () => {
        failed = true;
        stop();
      },
    });
    const current = decoder;
    const close = () => {
      if (current.state !== "closed") current.close();
    };
    pending.throwIfAborted();
    pending.addEventListener("abort", close, { once: true });
    decoder.configure(config);
    // Bound the queue. Reset the watchdog only on forward progress.
    for (const s of samples) {
      while (decoder.decodeQueueSize >= 12 && !failed) {
        pending.throwIfAborted();
        await new Promise((resolve) => setTimeout(resolve, 4));
      }
      if (failed) return false;
      pending.throwIfAborted();
      if (s.number % 48 === 0) {
        clearTimeout(timer);
        timer = setTimeout(stop, 12000);
      }
      decoder.decode(
        new EncodedVideoChunk({
          type: s.is_sync ? "key" : "delta",
          timestamp: Math.round(((s.cts - first) * 1e6) / s.timescale),
          data: new Uint8Array(buffer, s.offset, s.size),
        }),
      );
    }
    await decoder.flush();
    return !failed && delivered === count;
  } catch {
    signal.throwIfAborted();
    return false;
  } finally {
    stop();
    if (decoder && decoder.state !== "closed") decoder.close();
    clearTimeout(timer);
    signal.removeEventListener("abort", stop);
  }
}
