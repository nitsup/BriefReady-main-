import { describe, expect, it } from "vitest";
import { readServerSentEvents } from "./sse";

function responseFromChunks(chunks: string[]): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk));
      }
      controller.close();
    },
  });

  return new Response(body, {
    headers: { "Content-Type": "text/event-stream" },
  });
}

describe("readServerSentEvents", () => {
  it("parses events split across chunks, CRLF boundaries, multiline data, and comments", async () => {
    const response = responseFromChunks([
      "event: status\r\ndata: {\"status\":\"started\"}\r",
      "\n\r\nevent: result\ndata: first\ndata: second\n\n",
      ": heartbeat\n\nevent: done\ndata: {\"status\":\"complete\"}\n\n",
    ]);

    const events = [];
    for await (const event of readServerSentEvents(response)) {
      events.push(event);
    }

    expect(events).toEqual([
      { event: "status", data: '{"status":"started"}' },
      { event: "result", data: "first\nsecond" },
      { event: "done", data: '{"status":"complete"}' },
    ]);
  });

  it("parses a final event even when the stream has no trailing blank line", async () => {
    const events = [];
    for await (const event of readServerSentEvents(
      responseFromChunks(["event: error\ndata: unavailable"]),
    )) {
      events.push(event);
    }

    expect(events).toEqual([{ event: "error", data: "unavailable" }]);
  });

  it("reports a missing response body", async () => {
    const readEvents = async () => {
      for await (const _event of readServerSentEvents(new Response(null))) {
        // Consume the generator to trigger its body validation.
      }
    };

    await expect(readEvents()).rejects.toThrow(
      "The server returned an empty event stream.",
    );
  });

  it("cancels the underlying stream when iteration ends early", async () => {
    let cancelled = false;
    const encoder = new TextEncoder();
    const response = new Response(
      new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(
            encoder.encode("event: status\ndata: {\"status\":\"started\"}\n\n"),
          );
        },
        cancel() {
          cancelled = true;
        },
      }),
      { headers: { "Content-Type": "text/event-stream" } },
    );
    const events = readServerSentEvents(response);

    await expect(events.next()).resolves.toEqual({
      done: false,
      value: { event: "status", data: '{"status":"started"}' },
    });
    await events.return(undefined);

    expect(cancelled).toBe(true);
  });
});
