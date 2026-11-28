import { describe, expect, it } from "vitest";
import { parseSseChunk } from "../lib/sse";

describe("parseSseChunk", () => {
  it("parses complete events and keeps the partial tail", () => {
    const buffer =
      'event: token\ndata: {"text":"Hel"}\n\nevent: token\ndata: {"text":"lo"}\n\nevent: do';
    const { events, rest } = parseSseChunk(buffer);
    expect(events).toEqual([
      { event: "token", data: { text: "Hel" } },
      { event: "token", data: { text: "lo" } },
    ]);
    expect(rest).toBe("event: do");
  });

  it("ignores keep-alive comments and handles CRLF", () => {
    const { events } = parseSseChunk(': ping\r\n\r\nevent: done\r\ndata: {"id":"1"}\r\n\r\n');
    expect(events).toEqual([{ event: "done", data: { id: "1" } }]);
  });

  it("falls back to plain text data", () => {
    const { events } = parseSseChunk("data: hello\n\n");
    expect(events).toEqual([{ event: "message", data: "hello" }]);
  });
});
