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
});
