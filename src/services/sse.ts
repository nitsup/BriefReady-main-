export interface ServerSentEvent {
  event: string;
  data: string;
}

export async function* readServerSentEvents(
  response: Response,
): AsyncGenerator<ServerSentEvent> {
  if (!response.body) {
    throw new Error("The server returned an empty event stream.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let streamEnded = false;
  let readFailed = false;

  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });

      let boundary = findEventBoundary(buffer);
      while (boundary) {
        const block = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary.length);
        const event = parseEventBlock(block);
        if (event) {
          yield event;
        }
        boundary = findEventBoundary(buffer);
      }

      if (done) {
        streamEnded = true;
        const event = parseEventBlock(buffer);
        if (event) {
          yield event;
        }
        return;
      }
    }
  } catch (error) {
    readFailed = true;
    throw error;
  } finally {
    try {
      if (!streamEnded && !readFailed) {
        await reader.cancel();
      }
    } finally {
      reader.releaseLock();
    }
  }
}

function findEventBoundary(
  value: string,
): { index: number; length: number } | null {
  const match = /\r?\n\r?\n/.exec(value);
  return match && match.index !== undefined
    ? { index: match.index, length: match[0].length }
    : null;
}

function parseEventBlock(block: string): ServerSentEvent | null {
  let event = "message";
  const data: string[] = [];

  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith(":")) {
      continue;
    }
    if (line.startsWith("event:")) {
      event = line.slice(6).trimStart();
    } else if (line.startsWith("data:")) {
      data.push(line.slice(5).trimStart());
    }
  }

  return data.length > 0 ? { event, data: data.join("\n") } : null;
}
