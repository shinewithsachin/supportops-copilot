import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { API } from "../lib/api";
import { TOOL_NAMES } from "../lib/format";
import { streamSse } from "../lib/sse";
import { readStore, writeStore } from "../lib/storage";
import type { Message, Source, WidgetConfig } from "../lib/types";
import { Send, ThumbDown, ThumbUp } from "./Icons";

interface ChatMessage {
  id: string;
  role: Message["role"];
  content: string;
  tools_used: string[];
  sources: Source[];
  feedback_score: number | null;
  temp?: boolean;
}

interface Props {
  widgetKey: string;
  channel: "widget" | "playground";
  debug?: boolean;
  suggestions?: string[];
  onActivity?: () => void;
}

interface StoredConversation {
  id: string;
  token: string;
}

const tempId = () => `temp-${Math.random().toString(36).slice(2)}`;

export function ChatPanel({ widgetKey, channel, debug = false, suggestions = [], onActivity }: Props) {
  const storeKey = `supportops.chat.${channel}.${widgetKey}`;
  const [config, setConfig] = useState<WidgetConfig | null>(null);
  const [conversation, setConversation] = useState<StoredConversation | null>(() => {
    const raw = readStore(storeKey, "session");
    try {
      return raw ? (JSON.parse(raw) as StoredConversation) : null;
    } catch {
      return null;
    }
  });
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const busyRef = useRef(false);

  const headers = useCallback(
    (conv: StoredConversation | null): Record<string, string> => ({
      "X-Widget-Key": widgetKey,
      ...(conv ? { "X-Conversation-Token": conv.token } : {}),
    }),
    [widgetKey],
  );

  const loadMessages = useCallback(
    async (conv: StoredConversation) => {
      const res = await fetch(`${API}/widget/conversations/${conv.id}/messages`, {
        headers: headers(conv),
      });
      if (res.status === 404) {
        writeStore(storeKey, null, "session");
        setConversation(null);
        setMessages([]);
        return;
      }
      if (!res.ok || busyRef.current) return;
      const data = (await res.json()) as Message[];
      setMessages((current) => {
        const persisted = current.filter((m) => !m.temp).length;
        return data.length !== persisted || current.some((m) => m.temp) ? data : current;
      });
    },
    [headers, storeKey],
  );

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(`${API}/widget/config`, { headers: { "X-Widget-Key": widgetKey } });
        if (!res.ok) throw new Error("This chat is not available.");
        const cfg = (await res.json()) as WidgetConfig;
        if (!cancelled) setConfig(cfg);
      } catch (err) {
        if (!cancelled) setError((err as Error).message);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [widgetKey]);

  // Poll for messages that arrive asynchronously: refund decisions and team replies.
  useEffect(() => {
    if (!conversation) return;
    const tick = () => {
      if (!busyRef.current) loadMessages(conversation).catch(() => undefined);
    };
    tick();
    const timer = window.setInterval(tick, 5000);
    return () => window.clearInterval(timer);
  }, [conversation, loadMessages]);

  useEffect(() => {
    bodyRef.current?.scrollTo({ top: bodyRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, status]);

  async function ensureConversation(): Promise<StoredConversation> {
    if (conversation) return conversation;
    const res = await fetch(`${API}/widget/conversations`, {
      method: "POST",
      headers: { ...headers(null), "Content-Type": "application/json" },
      body: JSON.stringify({ channel }),
    });
    if (!res.ok) throw new Error("Could not start the chat. Please try again.");
    const body = await res.json();
    const conv = { id: body.conversation_id as string, token: body.conversation_token as string };
    writeStore(storeKey, JSON.stringify(conv), "session");
    setConversation(conv);
    return conv;
  }

  async function send(text: string) {
    const content = text.trim();
    if (!content || busyRef.current) return;
    setError(null);
    setInput("");
    busyRef.current = true;
    setBusy(true);
    const customerTemp = tempId();
    const botTemp = tempId();
    setMessages((m) => [
      ...m,
      { id: customerTemp, role: "customer", content, tools_used: [], sources: [], feedback_score: null, temp: true },
      { id: botTemp, role: "assistant", content: "", tools_used: [], sources: [], feedback_score: null, temp: true },
    ]);
    const patchBot = (patch: Partial<ChatMessage>) =>
      setMessages((m) => m.map((msg) => (msg.id === botTemp ? { ...msg, ...patch } : msg)));
    try {
      const conv = await ensureConversation();
      let text = "";
      await streamSse(
        `${API}/widget/conversations/${conv.id}/messages/stream`,
        {
          method: "POST",
          headers: { ...headers(conv), "Content-Type": "application/json" },
          body: JSON.stringify({ content }),
        },
        ({ event, data }) => {
          const payload = data as Record<string, unknown>;
          if (event === "message") {
            setMessages((m) =>
              m.map((msg) => (msg.id === customerTemp ? { ...msg, id: String(payload.id), temp: false } : msg)),
            );
          } else if (event === "tool") {
            setStatus(String(payload.label ?? "Working on it"));
          } else if (event === "token") {
            text += String(payload.text ?? "");
            setStatus(null);
            patchBot({ content: text });
          } else if (event === "done") {
            setStatus(null);
            patchBot({
              id: String(payload.id),
              content: String(payload.content ?? text),
              tools_used: (payload.tools_used as string[]) ?? [],
              sources: (payload.sources as Source[]) ?? [],
              temp: false,
            });
          }
        },
      );
    } catch (err) {
      patchBot({ content: "Sorry, something went wrong. Please try again.", temp: false });
      setError((err as Error).message);
    } finally {
      busyRef.current = false;
      setBusy(false);
      setStatus(null);
      onActivity?.();
    }
  }

  async function feedback(message: ChatMessage, score: 0 | 1) {
    if (!conversation || message.temp) return;
    setMessages((m) => m.map((x) => (x.id === message.id ? { ...x, feedback_score: score } : x)));
    await fetch(`${API}/widget/conversations/${conversation.id}/messages/${message.id}/feedback`, {
      method: "POST",
      headers: { ...headers(conversation), "Content-Type": "application/json" },
      body: JSON.stringify({ score }),
    }).catch(() => undefined);
    onActivity?.();
  }

  function newChat() {
    writeStore(storeKey, null, "session");
    setConversation(null);
    setMessages([]);
    setError(null);
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void send(input);
  }

  const brand = config?.brand_color ?? "#2f6f5e";
  return (
    <div className="chat">
      <div className="chat-head" style={{ background: brand }}>
        <div style={{ flex: 1 }}>
          <strong>{config?.business_name ?? "Support"}</strong>
          <small>Typically replies instantly</small>
        </div>
        <button className="btn btn-sm" onClick={newChat} style={{ background: "rgba(255,255,255,0.15)", color: "#fff", borderColor: "rgba(255,255,255,0.35)" }}>
          New chat
        </button>
      </div>
      <div className="chat-body" ref={bodyRef} aria-live="polite">
        <div className="msg assistant">
          <div className="bubble">{config?.welcome_message ?? "Hi! How can we help?"}</div>
        </div>
        {messages.map((m) => (
          <div key={m.id} className={`msg ${m.role}`}>
            {m.role === "human_agent" && <div className="msg-meta">Team member</div>}
            {(m.content || !m.temp) && <div className="bubble">{m.content}</div>}
            {m.role !== "customer" && !m.temp && (
              <div className="msg-meta">
                {m.sources.map((s) => (
                  <span className="chip" key={s.title}>
                    {s.title}
                  </span>
                ))}
                {debug &&
                  m.tools_used.map((t, i) => (
                    <span className="chip" key={`${t}-${i}`}>
                      {TOOL_NAMES[t] ?? t}
                    </span>
                  ))}
                {m.role === "assistant" && (
                  <>
                    <button
                      className={`icon-btn ${m.feedback_score === 1 ? "on" : ""}`}
                      aria-label="Helpful"
                      title="Helpful"
                      onClick={() => feedback(m, 1)}
                    >
                      <ThumbUp size={14} />
                    </button>
                    <button
                      className={`icon-btn ${m.feedback_score === 0 ? "on" : ""}`}
                      aria-label="Not helpful"
                      title="Not helpful"
                      onClick={() => feedback(m, 0)}
                    >
                      <ThumbDown size={14} />
                    </button>
                  </>
                )}
              </div>
            )}
          </div>
        ))}
        {busy && (
          <div className="typing">{status ? `${status}...` : messages.at(-1)?.content ? "" : "Typing..."}</div>
        )}
        {error && <div className="error small">{error}</div>}
      </div>
      {suggestions.length > 0 && messages.length === 0 && (
        <div className="suggestions">
          {suggestions.map((s) => (
            <button key={s} className="suggestion" onClick={() => send(s)} disabled={busy}>
              {s}
            </button>
          ))}
        </div>
      )}
      <form className="chat-form" onSubmit={onSubmit}>
        <input
          className="input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type your message..."
          maxLength={2000}
          aria-label="Message"
        />
        <button className="btn btn-primary" type="submit" disabled={busy || !input.trim()} aria-label="Send">
          <Send />
        </button>
      </form>
    </div>
  );
}
