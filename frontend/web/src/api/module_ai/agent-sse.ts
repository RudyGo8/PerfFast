import { $t } from "@/locales";
/**
 * Agent SSE 解析器：从 ReadableStream 解析 `text/event-stream`。
 * 处理跨 chunk 分帧、CRLF、多行 data、[DONE] 终止与无尾随空行的末帧。
 */

export interface AgentStreamEvent {
  type: string;
  [key: string]: any;
}

export interface AgentStreamHandlers {
  /** 除 content/error/replace 外的结构化事件：intent、skills、plan、agent、step、tool、evidence、done。 */
  onEvent?: (event: AgentStreamEvent) => void;
  onContent?: (delta: string) => void;
  /** 服务端数值校验失败时整体替换已下发正文。 */
  onReplace?: (content: string) => void;
  onError?: (message: string) => void;
  /** 仅在真正收到 [DONE] 时触发：代表本轮服务端正常结束。 */
  onDone?: () => void;
  /** 未收到 [DONE] 连接就结束（断网、网关中断），不能当作成功。 */
  onIncomplete?: (reason: "eof") => void;
}

function dispatchFrame(
  dataStr: string,
  handlers: AgentStreamHandlers,
  done: { value: boolean }
): void {
  if (done.value) return;
  if (dataStr === "[DONE]") {
    done.value = true;
    handlers.onDone?.();
    return;
  }
  let data: AgentStreamEvent;
  try {
    data = JSON.parse(dataStr);
  } catch {
    throw new Error($t("aiAgent.errors.sseCorrupt"));
  }
  if (!data || typeof data.type !== "string") throw new Error($t("aiAgent.errors.sseFormat"));
  if (data.type === "content") {
    handlers.onContent?.(String(data.content ?? ""));
    return;
  }
  if (data.type === "content_replace") {
    handlers.onReplace?.(String(data.content ?? ""));
    return;
  }
  if (data.type === "error") {
    handlers.onError?.(String(data.content ?? data.error ?? $t("aiAgent.errors.unknown")));
    return;
  }
  handlers.onEvent?.(data);
}

export async function parseAgentSse(
  stream: ReadableStream<Uint8Array>,
  handlers: AgentStreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  const done = { value: false };
  let buffer = "";

  const abortHandler = () => {
    done.value = true;
    reader.cancel().catch(() => {});
  };
  if (signal) {
    if (signal.aborted) {
      done.value = true;
      reader.cancel().catch(() => {});
    } else {
      signal.addEventListener("abort", abortHandler, { once: true });
    }
  }

  try {
    while (!done.value) {
      const { done: eof, value } = await reader.read();
      if (eof || done.value) break;
      buffer += decoder.decode(value, { stream: true });

      let frameEnd: number;
      while ((frameEnd = findFrameEnd(buffer)) >= 0) {
        const frame = buffer.slice(0, frameEnd);
        buffer = buffer.slice(frameEnd + frameSeparatorLength(buffer, frameEnd));
        processFrame(frame, handlers, done);
        if (done.value) break;
      }
    }
    buffer += decoder.decode();
    if (!done.value && buffer.trim()) {
      processFrame(buffer, handlers, done);
    }
  } catch (error) {
    done.value = true;
    if (!signal?.aborted) throw error;
  } finally {
    if (signal) signal.removeEventListener("abort", abortHandler);
    await reader.cancel().catch(() => {});
    reader.releaseLock();
    if (!done.value) {
      done.value = true;
      // 用户主动取消不算异常；其余情况交给调用方显式提示。
      if (!signal?.aborted) handlers.onIncomplete?.("eof");
    }
  }
}

function findFrameEnd(buffer: string): number {
  const crlf = buffer.indexOf("\r\n\r\n");
  const lf = buffer.indexOf("\n\n");
  if (crlf >= 0 && (lf < 0 || crlf < lf)) return crlf;
  return lf;
}

function frameSeparatorLength(buffer: string, position: number): number {
  return buffer[position] === "\r" ? 4 : 2;
}

function processFrame(
  frame: string,
  handlers: AgentStreamHandlers,
  done: { value: boolean }
): void {
  const dataLines: string[] = [];
  for (const line of frame.split(/\r?\n/)) {
    if (line.startsWith("data: ")) dataLines.push(line.slice(6));
    else if (line.startsWith("data:")) dataLines.push(line.slice(5));
  }
  if (dataLines.some((line) => line.trim())) dispatchFrame(dataLines.join("\n"), handlers, done);
}
