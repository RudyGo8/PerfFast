import { describe, expect, it, vi } from "vitest";

import { parseAgentSse } from "../agent-sse";

function streamFrom(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  let index = 0;
  return new ReadableStream({
    pull(controller) {
      if (index < chunks.length) controller.enqueue(encoder.encode(chunks[index++]));
      else controller.close();
    },
  });
}

describe("Agent SSE parser", () => {
  it("parses content, structured events and [DONE] across chunks", async () => {
    const events: any[] = [];
    const contents: string[] = [];
    const onDone = vi.fn();
    const onIncomplete = vi.fn();
    await parseAgentSse(
      streamFrom([
        'data: {"type":"intent","intent":{"intent":"execute"}}\n\n',
        'data: {"type":"content","content":"你',
        '好"}\n\ndata: {"type":"evidence","items":[{"metric":"m"}]}\n',
        "\n",
        "data: [DONE]\n\n",
      ]),
      {
        onEvent: (event) => events.push(event),
        onContent: (delta) => contents.push(delta),
        onDone,
        onIncomplete,
      }
    );
    expect(events.map((event) => event.type)).toEqual(["intent", "evidence"]);
    expect(contents).toEqual(["你好"]);
    expect(onDone).toHaveBeenCalledOnce();
    expect(onIncomplete).not.toHaveBeenCalled();
  });

  it("handles CRLF and multi-line data frames", async () => {
    const events: any[] = [];
    await parseAgentSse(
      streamFrom([
        'data: {"type":"tool",\r\ndata: "tool":"search"}\r\n\r\n',
        "data: [DONE]\r\n\r\n",
      ]),
      { onEvent: (event) => events.push(event) }
    );
    expect(events[0]).toMatchObject({ type: "tool", tool: "search" });
  });

  it("reports error events and EOF without [DONE]", async () => {
    const onError = vi.fn();
    const onIncomplete = vi.fn();
    await parseAgentSse(streamFrom(['data: {"type":"error","content":"失败"}\n\n']), {
      onError,
      onIncomplete,
    });
    expect(onError).toHaveBeenCalledWith("失败");
    expect(onIncomplete).toHaveBeenCalledWith("eof");
  });

  it("does not report incomplete when the caller aborts", async () => {
    const onIncomplete = vi.fn();
    const controller = new AbortController();
    const pending = parseAgentSse(streamFrom(["data: [DONE"]), { onIncomplete }, controller.signal);
    controller.abort();
    await pending;
    expect(onIncomplete).not.toHaveBeenCalled();
  });

  it("rejects corrupted frames and does not swallow handler failures", async () => {
    const onDone = vi.fn();
    await expect(
      parseAgentSse(streamFrom(["data: {bad}\n\ndata: [DONE]\n\n"]), { onDone })
    ).rejects.toThrow("损坏");
    expect(onDone).not.toHaveBeenCalled();
    await expect(
      parseAgentSse(streamFrom(['data: {"type":"plan"}\n\n']), {
        onEvent: () => {
          throw new Error("handler");
        },
      })
    ).rejects.toThrow("handler");
  });

  it("decodes split UTF-8 bytes and a final marker without a blank line", async () => {
    const onContent = vi.fn(),
      onDone = vi.fn();
    const bytes = new TextEncoder().encode(
      ': ping\r\n\r\ndata: {"type":"content","content":"核验"}\n\ndata: [DONE]'
    );
    const stream = new ReadableStream({
      start(controller) {
        for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
        controller.close();
      },
    });
    await parseAgentSse(stream, { onContent, onDone });
    expect(onContent).toHaveBeenCalledWith("核验");
    expect(onDone).toHaveBeenCalledOnce();
  });
});
